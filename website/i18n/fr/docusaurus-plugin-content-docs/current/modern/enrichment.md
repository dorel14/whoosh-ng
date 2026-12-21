---
title: "Enrichissement asynchrone"
sidebar_position: 62
---

# Enrichissement asynchrone

> **Module :** `whoosh_modern.enrichment`

> **Aperçu : magasins de base uniquement, pipeline dans les sprints suivants.**
> Cette page couvre le modèle de jobs, l'outbox SQLite, le magasin de vecteurs
> annexe et les dispatchers. Il n'existe pas encore de worker, de broker ni
> d'intégration au writer.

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
qui renvoient à une génération absente de l'index (à utiliser dans le hook
`check` de `SQLiteStore`).

## Dispatchers

`NoOpDispatcher` n'accepte rien. `LocalDispatcher(handler)` exécute le handler
dans la tâche appelante (déterministe, pour les tests). Les deux respectent le
protocole `EnrichmentDispatcher`.

## Embedding par lots

`EmbeddingProvider.embed_batch(texts)` est additif ; le défaut boucle sur
`embed`. Pour les providers qui ne définissent que `embed`, utilisez
`whoosh_modern.embeddings.protocol.embed_batch(provider, texts)`.
