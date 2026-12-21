---
title: "Asynchronous Enrichment"
sidebar_position: 62
---

# Asynchronous Enrichment

> **Module:** `whoosh_modern.enrichment`

> **Preview: core stores only, pipeline in later sprints.** This page covers the
> job model, the SQLite outbox, the vector side store and the dispatchers. No
> worker, broker or writer integration exists yet.

Enrichment (dense or sparse embeddings, classification...) is slow. The goal is
that a document is searchable as soon as it is indexed, and enriched later by
workers. Everything here uses the standard library only (`sqlite3`).

## One file: `enrichment.sqlite`

`SqliteEnrichmentStore` (outbox) and `SqliteVectorStore` (vectors) share one
SQLite file, so a single backup captures both. Use
`whoosh_modern.backup.SQLiteStore("enrichment", store.path)` to back it up in
the same snapshot as the index.

```python
from whoosh_modern.enrichment import (
    JobIdempotencyKey, SqliteEnrichmentStore, SqliteVectorStore,
)

outbox = SqliteEnrichmentStore("enrichment.sqlite")
vectors = SqliteVectorStore("enrichment.sqlite")

key = JobIdempotencyKey("products", "doc-1", generation=1, kind="dense")
outbox.enqueue(key, content_hash="abc")        # before the index commit
outbox.reconcile(lambda index, doc: lookup_hash(index, doc))  # after a crash or commit

(task,) = outbox.claim("worker-1", lease_seconds=60)
vectors.put("products", "doc-1", "dense", 1, "bge-base", [0.1, 0.2])
outbox.complete(task.job_id, "worker-1")
```

## Job states

`pending_commit -> ready -> leased -> done`, with `failed` (explicit
`retry()` back to `ready`), `discarded` and `cancelled`. Any other transition
raises `IllegalTransitionError`. A lease that expires returns the job to `ready`
(next `claim`), and the stale worker's `complete()` returns `False`.

## Reconciliation

A `pending_commit` entry is resolved against the index with the `content_hash`
of the content actually indexed: document absent, the entry is deleted;
hash equal, `ready`; hash different (update recorded, crash before commit),
`discarded`. The hash must be stored in the index (stored field) or computable
from stored fields. Deletes write a tombstone and bump a deletion generation;
open jobs of the document are cancelled and a worker finishing later cannot
complete.

## Vector store and incremental refresh

Every put and every delete gets a monotonic `seq`. Deletes are kept as
tombstones, so a reader holding a watermark calls `iter_changes(since_seq)`
and receives both changes and deletions. A put with an older generation, or
with a generation not above a tombstone's, is refused. Dimensions are
validated per index, kind and model.

After a restore, `find_orphans(generation_exists)` lists vectors that refer to
a generation missing from the index (use it in the `check` hook of
`SQLiteStore`).

## Dispatchers

`NoOpDispatcher` accepts nothing. `LocalDispatcher(handler)` runs the handler
in the caller's task (deterministic, for tests). Both implement the
`EnrichmentDispatcher` protocol.

## Batch embedding

`EmbeddingProvider.embed_batch(texts)` is additive; the default loops over
`embed`. For providers that only define `embed`, use
`whoosh_modern.embeddings.protocol.embed_batch(provider, texts)`.
