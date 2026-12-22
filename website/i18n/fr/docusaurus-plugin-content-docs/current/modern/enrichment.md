---
title: "Enrichissement asynchrone"
sidebar_position: 62
---

# Enrichissement asynchrone

> **Module :** `whoosh_modern.enrichment`

> **Aperçu : magasins de base uniquement, pipeline dans les sprints suivants.**
> Cette page couvre le modèle de jobs, l'outbox SQLite, le magasin de vecteurs
> annexe et les dispatchers. Il n'existe pas encore de worker ni de broker.

L'enrichissement (embeddings denses ou creux, classification...) est lent. Un
document doit être cherchable dès son indexation, puis enrichi plus tard par
des workers. Tout est en bibliothèque standard (`sqlite3`).

## Un seul fichier : `enrichment.sqlite`

`SqliteEnrichmentStore` (outbox) et `SqliteVectorStore` (vecteurs) partagent
un fichier SQLite, donc une seule sauvegarde capture les deux. Utilisez
`whoosh_modern.backup.SQLiteStore("enrichment", store.path)` pour le
sauvegarder dans le même snapshot que l'index.

```python
from whoosh_modern.enrichment import (
    JobIdempotencyKey, SqliteEnrichmentStore, SqliteVectorStore,
)

outbox = SqliteEnrichmentStore("enrichment.sqlite")
vectors = SqliteVectorStore("enrichment.sqlite")

key = JobIdempotencyKey("products", "doc-1", generation=1, kind="dense")
outbox.enqueue(key, content_hash="abc")        # avant le commit de l'index
outbox.reconcile(lambda index, doc: lookup_hash(index, doc))  # après crash ou commit

(task,) = outbox.claim("worker-1", lease_seconds=60)
vectors.put("products", "doc-1", "dense", 1, "bge-base", [0.1, 0.2])
outbox.complete(task.job_id, "worker-1")
```

## États d'un job

`pending_commit -> ready -> leased -> done`, avec `failed` (`retry()` explicite
vers `ready`), `discarded` et `cancelled`. Toute autre transition lève
`IllegalTransitionError`. Un bail expiré remet le job en `ready` (au prochain
`claim`), et le `complete()` du worker périmé renvoie `False`.

## Réconciliation

Une entrée `pending_commit` est confrontée à l'index grâce au `content_hash`
du contenu réellement indexé : document absent, l'entrée est supprimée ; hash
égal, `ready` ; hash différent (mise à jour enregistrée, crash avant commit),
`discarded`. Le hash doit être stocké dans l'index (champ stocké) ou
recalculable depuis les champs stockés. Une suppression écrit une tombstone et
incrémente une génération de suppression ; les jobs ouverts du document sont
annulés et un worker qui termine plus tard ne peut pas conclure.

## Magasin de vecteurs et rafraîchissement incrémental

Chaque put et chaque delete reçoit un `seq` monotone. Les suppressions restent
sous forme de tombstones : un lecteur avec un watermark appelle
`iter_changes(since_seq)` et reçoit modifications et suppressions. Un put de
génération plus ancienne, ou non supérieure à celle d'une tombstone, est
refusé. Les dimensions sont validées par index, type et modèle.

Après une restauration, `find_orphans(generation_exists)` liste les vecteurs
qui renvoient à une génération absente de l'index ; `generation_exists(index_id, doc_id, kind, generation)`
indique si elle existe (à utiliser dans le hook
`check` de `SQLiteStore`).

## Dispatchers

`NoOpDispatcher` n'accepte rien. `LocalDispatcher(handler)` exécute le handler
dans la tâche appelante (déterministe, pour les tests). Les deux respectent le
protocole `EnrichmentDispatcher`.

## Embedding par lots

`EmbeddingProvider.embed_batch(texts)` est additif ; le défaut boucle sur
`embed`. Pour les providers qui ne définissent que `embed`, utilisez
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
  Le writer ne réconcilie que les entrées de son propre `index_id` : plusieurs
  index peuvent partager une même outbox.

`SyncManager(..., writer_factory=lambda index, id_field: EnrichingBatchWriter(...))`
permet aux synchronisations de datasets de l'utiliser ; le défaut est inchangé.

## Runner et rafraîchissement des vecteurs

`EnrichmentRunner` transforme les jobs `ready` en vecteurs, de façon synchrone et sans courtier :

```python
runner = EnrichmentRunner(index, outbox, vectors, provider, index_id="products", fields=["body"])
runner.run_until_idle()          # ou run_once() ; LocalDispatcher(runner) le lance après chaque commit
```

Chaque tour réclame un lot par bail, lit le texte dans les champs stockés de
l'index, appelle `embed_batch` (un fournisseur qui n'a que `embed` est appelé en
boucle), vérifie les dimensions et écrit via `SqliteVectorStore.put`, gardé par
la génération du job, puis termine le job.

- **Job périmé** : si le `enr_hash` stocké diffère du `content_hash` du job, le
  document a été mis à jour entre-temps ; le job passe `discarded` sans écrire de vecteur.
- **Échec** : une erreur d'embedding remet le job `ready` (la tentative est
  journalisée) jusqu'à `max_attempts`, puis il passe `failed`. Une dimension
  incorrecte ou un document absent échoue immédiatement.
- **Suppressions** : une pierre tombale de vecteur est écrite pour chaque document supprimé.
- **Bail** : le bail d'un worker planté expire ; un autre runner reprend le job.

Les documents sont cherchables en lexical dès le commit. Les vecteurs arrivent
dans le fournisseur de vecteurs par `SearchApplication.refresh_vectors()` :

```python
app = SearchApplication(..., vector_provider=provider, vector_store=vectors,
                        enrichment_index_id="products", vector_refresh_interval=30.0)
app.refresh_vectors()            # incrémental, depuis le watermark (seq) de cette instance
app.refresh_vectors(force=True)  # recharge tout
```

Les événements de modification et de suppression sont appliqués depuis le
watermark propre à l'instance : plusieurs applications peuvent lire un même
magasin. `vector_refresh_interval` (défaut `None`, désactivé) démarre un thread
daemon, arrêté par `close()`. `build()` et `restore()` forcent un rafraîchissement.

## Sauvegarde

`enrichment.sqlite` (vecteurs, outbox, états de reprise) fait partie de la
sauvegarde : quand `vector_store` est défini, `app.backup()` le capture dans le
même snapshot que l'index (une entrée `backup.include` de même chemin est
prioritaire ; utilisez `enrichment_state_store(path, index_id=..., id_field=...)`
avec `backup_index`). À la restauration, un contrôle refuse la restauration avec
une erreur explicite si un vecteur vivant référence un document absent de
l'index restauré ou une génération que l'outbox n'a jamais enregistrée.

`benchmark/enrichment_bench.py` compare lexical seul (A), embedding synchrone
avec un faux fournisseur (B), outbox sans worker (C) et outbox avec un thread
worker saturé (D). Au moins 3 passages, médiane et dispersion, sortie JSON.

## Performance de référence

L'outbox a un coût sur le chemin d'écriture. `benchmark/enrichment_bench.py` le mesure (20 000 documents, 3 exécutions, médianes, machine au repos, 22/12/2026) :

| Scénario | Documents/s |
|---|---|
| A. Indexation lexicale seule (`BatchIndexWriter`) | 11 194 |
| C. Outbox + indexation lexicale, sans worker (`EnrichingBatchWriter`) | 7 576 |
| D. Outbox avec un runner qui interroge la file en même temps | 4 710 |

Écrire via l'outbox est environ 32 % plus lent que l'indexation lexicale seule. L'objectif préliminaire de la RFC était de 5 %.

Ces 32 % sont une **baseline provisoire ENR-1**, pas un objectif de performance atteint. Ils paient les garanties que la conception conserve :

- chaque job est écrit de façon durable dans SQLite ;
- l'indexation lexicale n'attend pas les workers d'enrichissement ;
- l'enrichissement reste asynchrone, idempotent, et survit à un crash.

Étapes suivantes, avant tout changement d'architecture :

1. Profiler le chemin d'écriture : transactions SQLite, écritures dans l'outbox, synchronisations disque.
2. Mesurer les trois cas (indexation seule, avec outbox, avec outbox et workers) sur plusieurs tailles de lots et de corpus.
3. Optimiser localement (transactions, regroupement) sans changer le modèle de cohérence, et vérifier la reprise après crash et l'idempotence après chaque changement.

L'architecture ne change que si le profilage montre que le coût est structurel.
