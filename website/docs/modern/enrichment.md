---
title: "Asynchronous Enrichment"
sidebar_position: 62
---

# Asynchronous Enrichment

> **Module:** `whoosh_modern.enrichment`

> **Preview: core stores only, pipeline in later sprints.** This page covers the
> job model, the SQLite outbox, the vector side store and the dispatchers. No
> worker or broker exists yet.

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
a generation missing from the index; `generation_exists(index_id, doc_id, kind, generation)`
returns whether it exists (use it in the `check` hook of
`SQLiteStore`).

## Dispatchers

`NoOpDispatcher` accepts nothing. `LocalDispatcher(handler)` runs the handler
in the caller's task (deterministic, for tests). Both implement the
`EnrichmentDispatcher` protocol.

## Batch embedding

`EmbeddingProvider.embed_batch(texts)` is additive; the default loops over
`embed`. For providers that only define `embed`, use
`whoosh_modern.embeddings.protocol.embed_batch(provider, texts)`.

## Enriching batch writer

`EnrichingBatchWriter` wraps `BatchIndexWriter` (same behaviour, lexical search
is available right after the commit) and records the outbox intents. No
embedding is computed in the write path.

```python
from whoosh_modern.enrichment import EnrichingBatchWriter, SqliteEnrichmentStore

outbox = SqliteEnrichmentStore("enrichment.sqlite")
with EnrichingBatchWriter(index, outbox, index_id="products", fields=["body"]) as w:
    w.add_batch(docs)          # intents written as pending_commit, then documents
# commit -> reconcile -> ready jobs -> dispatcher (optional) notified
```

The schema must declare a stored field `enr_hash` (`fields.STORED()`, name
configurable with `hash_field`): it holds the SHA-256 of the enrichment fields
(`content_hash`) of the text actually indexed, which is what `reconcile`
compares. Intents are written in one transaction per batch, before the
documents; `apply_changes` records only the final state of each id.

- **Commit** (`commit()`/`close()`): reconcile, then notify the dispatcher of the
  `ready` documents. A dispatcher error is logged, never raised.
- **Deletes**: tombstone and deletion generation are written after the commit.
  `delete_by_term`/`delete_by_query` are not offered (they name no ids).
- **Failure / `cancel()`**: nothing is tombstoned; the intents stay
  `pending_commit` and the next reconcile drops them (document absent) or
  discards them (hash differs). Nothing becomes `ready` without a commit.
  The writer reconciles only the entries of its own `index_id`, so several
  indexes can share one outbox.

`SyncManager(..., writer_factory=lambda index, id_field: EnrichingBatchWriter(...))`
lets dataset syncs use it; the default is unchanged.

## Runner and vector refresh

`EnrichmentRunner` turns `ready` jobs into vectors, synchronously and without a broker:

```python
runner = EnrichmentRunner(index, outbox, vectors, provider, index_id="products", fields=["body"])
runner.run_until_idle()          # or run_once(); LocalDispatcher(runner) runs it after each commit
```

Each round claims a batch by lease, reads the text from the stored fields of the
index, calls `embed_batch` (a provider with only `embed` is looped over), checks
the dimensions and writes through `SqliteVectorStore.put`, guarded by the job
generation, then completes the job.

- **Stale job**: if the stored `enr_hash` differs from the job's `content_hash`
  the document was updated again; the job becomes `discarded` without writing a vector.
- **Failure**: an embedding error releases the job as `ready` (the attempt is
  logged) until `max_attempts`, then it becomes `failed`. A dimension mismatch or
  a missing document fails at once.
- **Deletes**: a vector tombstone is written for each deleted document.
- **Lease**: a crashed worker's lease expires; another runner reclaims the job.

Documents are searchable lexically right after the commit. Vectors reach the
vector provider through `SearchApplication.refresh_vectors()`:

```python
app = SearchApplication(..., vector_provider=provider, vector_store=vectors,
                        enrichment_index_id="products", vector_refresh_interval=30.0)
app.refresh_vectors()            # incremental, from this instance's watermark (seq)
app.refresh_vectors(force=True)  # reload everything
```

It applies change and delete events since the instance's own watermark, so
several applications can read one store. `vector_refresh_interval` (default
`None`, off) starts a daemon thread, stopped by `close()`. `build()` and
`restore()` force a refresh.

## Taskiq and taskiq-flow

Optional: a Taskiq broker can deliver "work is ready" and run the job on a worker
process. The SQLite outbox stays the source of truth (leases, generations,
tombstones, retries); Taskiq never replaces it. Core code imports nothing from
Taskiq: the integration lives in `whoosh_modern.integrations.taskiq` and raises an
`ImportError` naming the extra when the package is missing.

```bash
pip install "whoosh-ng[enrichment-taskiq]"   # taskiq
pip install "whoosh-ng[enrichment-flow]"     # + taskiq-flow
pip install taskiq-redis                     # example broker, your choice
```

`taskiq-redis` needs `redis>=8`, while the `redis` extra of whoosh-NG allows
`>=5,<9`: install both only with `redis>=8`.

Worker module (any broker; Redis is just an example):

```python
from taskiq import InMemoryBroker              # tests / single process
# from taskiq_redis import ListQueueBroker     # production example
from whoosh_modern.integrations.taskiq import make_enrichment_task

broker = InMemoryBroker()                      # ListQueueBroker("redis://localhost:6379")
runner = EnrichmentRunner(index, outbox, vectors, provider, index_id="ix", fields=["body"])
make_enrichment_task(broker, runner)           # registers "whoosh_ng.enrichment.run"
```

```bash
taskiq worker my_module:broker
```

Producer side, in the indexing process (the broker needs `await broker.startup()`):

```python
from whoosh_modern.integrations.taskiq import TaskiqDispatcher

writer = EnrichingBatchWriter(index, outbox, index_id="ix", fields=["body"],
                              dispatcher=TaskiqDispatcher(broker))
```

The message holds `index_id`, document ids, `kind` and `request_id` only: never
text or vectors. The producer does not import the worker code.

`make_enrichment_pipeline(broker, runner)` (module
`whoosh_modern.integrations.taskiq.flow`) builds a linear taskiq-flow `Pipeline`
`load -> process -> status` and adds `PipelineMiddleware` to the broker. `load`
leases a batch and passes job ids, `process` prepares, embeds, validates and
persists them with the runner, `status` returns the counts. Run it with
`await pipeline.kiq()`.

Guarantees:

- At-least-once delivery. A duplicate or late message claims nothing: a job already
  leased, done, discarded (stale generation) or cancelled is a no-op.
- A failing embedding goes back through the outbox retry path (`READY`, then
  `FAILED` after `max_attempts`); lost leases expire and are reclaimed.
- If the broker is down at commit time, the commit still succeeds and the jobs
  stay in the outbox for the next run.

## Dense and sparse in parallel (ENR-5)

A document has independent channels: `dense` (embedding) and `sparse` (`{term: weight}` from a `SparseEncoder` of `whoosh_modern.sparse`). Request both with `EnrichingBatchWriter(..., kinds=("dense", "sparse"))`. `SparseEnrichmentRunner` processes the `sparse` kind and writes to `SqliteSparseStore` (same file, own table); `EnrichmentRunner(kind=...)` only claims jobs of its kind. Leases, retries, backoff, stale-generation rejection and tombstones work as for dense. A missing or failed sparse (or dense) vector never hides the document from lexical search.

```python
from whoosh_modern.enrichment import SparseEnrichmentRunner, SqliteSparseStore
from whoosh_modern.integrations.taskiq.flow import make_dense_sparse_pipeline

sparse = SparseEnrichmentRunner(index, outbox, SqliteSparseStore(db), encoder,
                                index_id="ix", fields=["body"], owner="sparse-1")
pipeline = make_dense_sparse_pipeline(
    broker, dense_runner, sparse,
    max_parallel_batches={"dense": 2, "sparse": 1},
)
result = await pipeline.kiq_dataflow()   # result["status"]
```

The DAG (`extra enrichment-flow`) is `load` (lease a batch per kind), then `dense` and `sparse` in parallel, then `status` (fan-in). A branch that raises is reported as `{"error": ...}` and does not stop the other. `max_parallel_batches` is a per-kind, per-process limit: extra batches wait, none is dropped.

Pipelines are registered by name and version (`register_pipeline`, `build_pipeline`). The version appears in the task names (`whoosh_ng.enrichment.dag.<name>.v<version>.<step>`) and in `status`; register a new version instead of changing an existing one.

## Profiles per source (ENR-6)

An `EnrichmentProfile` declares, for one source, which kinds are enriched, with which model, on which fields and in which batch size. `name@version` goes into the outbox `profile_version` and each kind's model id into `model_revision`, so queued jobs stay reproducible. Profiles load from the `enrichment:` section of the configuration, keyed by source name (`WhooshNGConfig.enrichment`); the section is validated but `ConfigEngine.build()` does not wire it, you pass the profile to the writer or the sync yourself. Unknown keys, empty `fields`, `batch_size < 1` and a `name` containing `@` are rejected. `fields` is shared by all kinds (one content hash per document).

```yaml
enrichment:
  shop:                       # e-commerce: dense + sparse
    version: 1
    fields: [title, description]
    dense:  {model: multilingual-e5-small, batch_size: 32}
    sparse: {model: splade-v3-distil}
  docs:                       # documentation: dense + sparse, larger batches
    version: 1
    fields: [title, body]
    dense:  {model: bge-m3, batch_size: 64}
    sparse: {model: bge-m3-sparse, batch_size: 64}
  logs:                       # logs: selective, dense only
    version: 1
    fields: [message]
    dense:  {model: multilingual-e5-small}
```

These are examples, not defaults: with no `enrichment:` section nothing is enriched.

```python
from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.enrichment import profile_writer_factory, reenrich

profile = WhooshNGConfig.model_validate(cfg).enrichment["shop"]

# Incremental enrichment: synced adds, updates and deletes feed the outbox.
sync = SyncManager(datasets, index, jobs, checkpoints,
                   writer_factory=profile_writer_factory(outbox, profile, index_id="ix"))

# After changing a model id or bumping `version`: one call, no lexical reindex.
reenrich(outbox, "ix", profile, batch=1000)   # returns the number of jobs created
```

`reenrich` calls `SqliteEnrichmentStore.reprocess` for each enabled kind (or only `kind=`), `batch` documents at a time, until nothing is left. A document whose latest `DONE` job carries another model or another `profile_version` gets a job at the next generation, so a result computed under the older generation is rejected as stale. The call is idempotent and resumable. Limits: only `DONE` documents are requeued (a job still queued keeps the profile it was created with), and `EnrichingBatchWriter` also accepts `model_revision` as a `{kind: revision}` mapping.

## Reliability

**Error categories.** `EnrichmentRunner` classifies each provider or store error
with `is_retryable(exc) -> bool` (default `default_is_retryable`):

| Category | Examples | Outcome |
|---|---|---|
| Permanent | `PermanentEnrichmentError`, `ValueError` (invalid input, dimension mismatch), `TypeError`, `KeyError` | `FAILED` at once, error stored in `last_error` |
| Transient | `TimeoutError`, `OSError`, SQLite busy or locked, `TransientEnrichmentError`, unknown errors | `READY` again with a backoff, `FAILED` after `max_attempts` |

A batch rejected with a permanent error is re-embedded document by document, so
one bad document does not fail its neighbours.

**Backoff.** The delay after attempt `n` is `min(backoff_max, backoff_base * 2**(n-1))`,
reduced by a random `jitter` fraction (defaults 1 s, 300 s, 0.5). The job stays
unclaimable until its `not_before` time. `backoff_base=0` disables the wait.

**Poison jobs and requeue.** After `max_attempts` a job is `FAILED` with its last
error, including a job whose worker keeps crashing (its expired lease counts as
an attempt). List the dead letters with `store.list_by_status(JobStatus.FAILED)`
and send them back with `store.requeue_failed("ix")` (or `job_ids=[...]`); the
attempt budget restarts unless `reset_attempts=False`.

**Model change.** `store.reprocess("ix", "model-v2", limit=1000)` queues a new
`READY` job (same content hash, next generation) for every document whose last
done job used another `model_revision`, without touching the index. Run a runner
with `model_id="model-v2"`: its vectors replace the old ones. The call is
idempotent; repeat it until it returns 0 to resume a batched run.

**Schema migration.** `enrichment.sqlite` is versioned with `PRAGMA user_version`.
An older file is upgraded on open (column `not_before`).

## Status, pause and metrics (ENR-7)

`store.status(index_id=None)` returns one `QueueStatus` per index and kind:
`counts` per job state, `depth` (jobs `ready`), `oldest_ready_age` (backlog age in
seconds), `failed`, `progress` (`done / total`), `paused` and the last `errors`.
`status.report()` gives the generic `JobReport(type, target, state, progress, errors)`
(`state`: `idle`, `running`, `paused`, `failed`) that other job clients (sync,
backup) can publish in the same shape.

```python
store.pause("ix")              # or store.pause("ix", "sparse")
store.enqueue(key, "hash")     # still accepted: nothing is dropped
store.resume("ix")             # clears every pause of the index
```

The pause is stored in `enrichment.sqlite`. Runners do not claim a paused queue;
jobs already leased finish normally.

**Metrics.** `EnrichmentRunner(..., metrics=EnrichmentMetrics(registry))` updates,
per `index` and `kind`: `whoosh_enrichment_requests_total`, `_completed_total`,
`_failed_total`, `_retries_total`, `_stale_total`, `whoosh_enrichment_queue_depth`,
`whoosh_enrichment_processing_seconds` and `whoosh_enrichment_batch_size`. Without
`prometheus_client` (`pip install whoosh-ng[metrics]`) the object is a no-op.

**HTTP.** `create_app(index, enrichment=store, auth=...)` mounts, behind `auth`,
under `{prefix}/enrichment`:

| Route | Result |
|---|---|
| `GET /status?index_id=` | `{"queues": [QueueStatus...], "jobs": [JobReport...]}` |
| `POST /pause?index_id=&kind=` | `{"index_id", "kind", "paused": true}` |
| `POST /resume?index_id=&kind=` | `{"index_id", "kind", "paused": false}` |
| `POST /retry-failed?index_id=` | `{"index_id", "requeued": n}` |

Without `enrichment=` the routes do not exist (404).

## Backup

`enrichment.sqlite` (vectors, outbox, resume state) is part of the backup: when
`vector_store` is set, `app.backup()` captures it in the same snapshot as the
index (a `backup.include` entry with the same path takes precedence; use
`enrichment_state_store(path, index_id=..., id_field=...)` for `backup_index`).
On restore, a check refuses the restore with a clear error when a live vector
refers to a document missing from the restored index or to a generation the
outbox never recorded.

`benchmark/enrichment_bench.py` compares lexical only (A), synchronous
embedding with a fake provider (B), outbox without worker (C) and outbox with a
saturated worker thread (D). At least 3 runs, median and spread, JSON output.

## Performance baseline

The outbox has a cost on the write path. `benchmark/enrichment_bench.py` measures it (20,000 documents, 3 runs, medians, idle machine, 2026-12-22):

| Scenario | Documents/s |
|---|---|
| A. Lexical indexing only (`BatchIndexWriter`) | 11,194 |
| C. Outbox + lexical indexing, no worker (`EnrichingBatchWriter`) | 7,576 |
| D. Outbox with a runner polling at the same time | 4,710 |

Writing through the outbox is about 32 % slower than lexical indexing alone. The RFC's preliminary target was 5 %.

This 32 % is a **provisional ENR-1 baseline**, not a met performance goal. It pays for the guarantees the design keeps:

- each job is written durably to SQLite;
- lexical indexing does not wait for enrichment workers;
- enrichment stays asynchronous and idempotent, and survives a crash.

### Profiling (ENR-PERF, idle machine, 2026-12-23)

Where the cost goes, for 20,000 documents in one commit (medians of 5 runs, points of throughput lost against lexical indexing alone):

| Part | Cost |
|---|---|
| Content hash (computed, then stored in the index) | 7.6 points |
| Outbox intents (one SQLite transaction per batch) | about 12 points |
| Reconciliation after commit (hash lookup in the index, status update) | about 13 points |

What does not matter:

- **Disk syncs.** `PRAGMA synchronous=NORMAL` gains nothing measurable, so the outbox keeps the default full durability.
- **SQL indexes of the outbox.** Dropping them gains under 3 %, within noise.

What changes the number:

- **Corpus size.** 53 % at 2,000 documents (fixed costs dominate), 38 % at 10,000, 37 % at 50,000.
- **On-disk index.** 29 % against an on-disk lexical index, instead of 32 % against an index in RAM.
- **Commit size.** Each commit pays about 40 ms of fixed cost on a 100,000-document index (two SQLite transactions and opening a searcher). Commits of 100 documents lose 60 to 70 %; commits of 1,000 or more lose about 45 to 55 %.
- **Workers.** A worker in a separate process (the Taskiq deployment) raises the cost from 45 % to 57 % (20 commits of 1,000 documents). A worker thread in the same process costs more, because it competes for the GIL.

The reconciliation now finds each document with `searcher.document_number` instead of `searcher.document` (2.7 times faster), and scans all stored fields only when the batch is a third of the index or more. On a 100,000-document index this cuts the reconciliation from 154 to 107 ms for 1,000 documents and from 1,156 to 729 ms for 10,000.

**Runner throughput.** The profiling also found a real bottleneck on the worker side: the runner opened two SQLite transactions per document (store the vector, mark the job done), about 11 ms each, which capped it near 50 documents per second whatever the model. A batch is now one transaction (`shared_transaction`): every store call in it is a savepoint, so a failing document still rolls back alone, and a crash rolls back the whole batch, whose leased jobs are then reclaimed. A vector and its `done` mark are now written atomically. `process_ids` (the pipeline path) also reads its jobs in one transaction. With a fake embedder of 0.2 ms per text (640 jobs, 5 runs):

| Worker | Before | After |
|---|---|---|
| Internal runner, dense | 51 jobs/s | 1,314 jobs/s |
| Internal runners, dense then sparse | 36 jobs/s | 1,327 jobs/s |
| taskiq-flow linear pipeline (`InMemoryBroker`) | 39 jobs/s | 280 jobs/s |
| taskiq-flow DAG, dense ∥ sparse (`InMemoryBroker`) | 47 jobs/s | 185 jobs/s |

The taskiq-flow figures wait for each pipeline result (`wait_result` polls every 0.2 s), so they overstate the orchestration cost; workers that do not wait for results do not pay it. The DAG's two branches also take turns on the SQLite write lock, so dense ∥ sparse gains nothing over the two runners in sequence when the embedder is cheap; it pays off when the models are slow.

**Verdict.** No single part dominates: the cost is per-document work that pays for the guarantees (hash, durable intent, check against the index). The architecture does not change. To keep the cost low, commit in batches of 1,000 documents or more and run workers in separate processes.
