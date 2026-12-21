---
title: "Enrichissement asynchrone"
sidebar_position: 62
---

# Enrichissement asynchrone

> **Module :** `whoosh_modern.enrichment`

> **AperÃ§u : magasins de base uniquement, pipeline dans les sprints suivants.**
> Cette page couvre le modÃ¨le de jobs, l'outbox SQLite, le magasin de vecteurs
> annexe et les dispatchers. Il n'existe pas encore de worker ni de broker.

L'enrichissement (embeddings denses ou creux, classification...) est lent. Un
document doit Ãªtre cherchable dÃ¨s son indexation, puis enrichi plus tard par
des workers. Tout est en bibliothÃ¨que standard (`sqlite3`).

## Un seul fichier : `enrichment.sqlite`

`SqliteEnrichmentStore` (outbox) et `SqliteVectorStore` (vecteurs) partagent
un fichier SQLite, donc une seule sauvegarde capture les deux. Utilisez
`whoosh_modern.backup.SQLiteStore("enrichment", store.path)` pour le
sauvegarder dans le mÃªme snapshot que l'index.

```python
from whoosh_modern.enrichment import (
    JobIdempotencyKey, SqliteEnrichmentStore, SqliteVectorStore,
)

outbox = SqliteEnrichmentStore("enrichment.sqlite")
vectors = SqliteVectorStore("enrichment.sqlite")

key = JobIdempotencyKey("products", "doc-1", generation=1, kind="dense")
outbox.enqueue(key, content_hash="abc")        # avant le commit de l'index
outbox.reconcile(lambda index, doc: lookup_hash(index, doc))  # aprÃ¨s crash ou commit

(task,) = outbox.claim("worker-1", lease_seconds=60)
vectors.put("products", "doc-1", "dense", 1, "bge-base", [0.1, 0.2])
outbox.complete(task.job_id, "worker-1")
```

## Ã‰tats d'un job

`pending_commit -> ready -> leased -> done`, avec `failed` (`retry()` explicite
vers `ready`), `discarded` et `cancelled`. Toute autre transition lÃ¨ve
`IllegalTransitionError`. Un bail expirÃ© remet le job en `ready` (au prochain
`claim`), et le `complete()` du worker pÃ©rimÃ© renvoie `False`.

## RÃ©conciliation

Une entrÃ©e `pending_commit` est confrontÃ©e Ã  l'index grÃ¢ce au `content_hash`
du contenu rÃ©ellement indexÃ© : document absent, l'entrÃ©e est supprimÃ©e ; hash
Ã©gal, `ready` ; hash diffÃ©rent (mise Ã  jour enregistrÃ©e, crash avant commit),
`discarded`. Le hash doit Ãªtre stockÃ© dans l'index (champ stockÃ©) ou
recalculable depuis les champs stockÃ©s. Une suppression Ã©crit une tombstone et
incrÃ©mente une gÃ©nÃ©ration de suppression ; les jobs ouverts du document sont
annulÃ©s et un worker qui termine plus tard ne peut pas conclure.

## Magasin de vecteurs et rafraÃ®chissement incrÃ©mental

Chaque put et chaque delete reÃ§oit un `seq` monotone. Les suppressions restent
sous forme de tombstones : un lecteur avec un watermark appelle
`iter_changes(since_seq)` et reÃ§oit modifications et suppressions. Un put de
gÃ©nÃ©ration plus ancienne, ou non supÃ©rieure Ã  celle d'une tombstone, est
refusÃ©. Les dimensions sont validÃ©es par index, type et modÃ¨le.

AprÃ¨s une restauration, `find_orphans(generation_exists)` liste les vecteurs
qui renvoient Ã  une gÃ©nÃ©ration absente de l'index (Ã  utiliser dans le hook
`check` de `SQLiteStore`).

## Dispatchers

`NoOpDispatcher` n'accepte rien. `LocalDispatcher(handler)` exÃ©cute le handler
dans la tÃ¢che appelante (dÃ©terministe, pour les tests). Les deux respectent le
protocole `EnrichmentDispatcher`.

## Embedding par lots

`EmbeddingProvider.embed_batch(texts)` est additif ; le dÃ©faut boucle sur
`embed`. Pour les providers qui ne dÃ©finissent que `embed`, utilisez
`whoosh_modern.embeddings.protocol.embed_batch(provider, texts)`.

## Writer d'indexation enrichi

`EnrichingBatchWriter` enveloppe `BatchIndexWriter` (même comportement, la
recherche lexicale est disponible dès le commit) et enregistre les intentions
de l'outbox. Aucun embedding n'est calculé dans le chemin d'écriture.

```python
from whoosh_modern.enrichment import EnrichingBatchWriter, SqliteEnrichmentStore

outbox = SqliteEnrichmentStore("enrichment.sqlite")
with EnrichingBatchWriter(index, outbox, index_id="products", fields=["body"]) as w:
    w.add_batch(docs)          # intentions pending_commit, puis documents
# commit -> reconcile -> jobs ready -> dispatcher (optionnel) notifié
```

Le schéma doit déclarer un champ stocké `enr_hash` (`fields.STORED()`, nom
réglable avec `hash_field`) : il contient le SHA-256 des champs à enrichir
(`content_hash`) du texte réellement indexé, que `reconcile` compare. Les
intentions sont écrites en une transaction par lot, avant les documents ;
`apply_changes` n'enregistre que l'état final de chaque identifiant.

- **Commit** (`commit()`/`close()`) : réconciliation, puis notification du
  dispatcher pour les documents `ready`. Une erreur du dispatcher est
  journalisée, jamais levée.
- **Suppressions** : tombstone et génération de suppression écrits après le
  commit. `delete_by_term`/`delete_by_query` ne sont pas proposés (ils ne
  nomment pas d'identifiants).
- **Échec / `cancel()`** : rien n'est tombstoné ; les intentions restent
  `pending_commit` et la prochaine réconciliation les supprime (document absent)
  ou les écarte (hash différent). Rien ne devient `ready` sans commit.
  `reconcile` traite toute l'outbox : une outbox par index.

`SyncManager(..., writer_factory=lambda index, id_field: EnrichingBatchWriter(...))`
permet aux synchronisations de datasets de l'utiliser ; le défaut est inchangé.

`benchmark/enrichment_bench.py` compare lexical seul (A), embedding synchrone
avec un faux fournisseur (B) et outbox sans worker (C) ; le scénario D (workers
saturés) attend les workers d'ENR-2. Au moins 3 passages, médiane et
dispersion, sortie JSON.
