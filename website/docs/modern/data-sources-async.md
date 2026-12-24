---
title: "Async SQLAlchemy source"
sidebar_position: 73
---

# Async SQLAlchemy source

`AsyncSQLAlchemySource` reads documents from a SQLAlchemy `AsyncEngine`
(PostgreSQL through `asyncpg`, SQLite through `aiosqlite`, MySQL through
`asyncmy`, ...) without blocking the event loop. This page explains when to use
it, how to configure it, and how it fits with `aindex` and the async methods of
`SearchView`.

## When to use it

Use it when your application already runs an asyncio event loop (FastAPI, a
background worker, a notebook) and the index must be built or refreshed while
the loop keeps serving requests. The loop stays free: rows are read with
`await`, and every index write runs on one dedicated thread.

Do not expect it to index faster. Indexing is CPU-bound in Whoosh, and the
async path adds a queue and a thread hop (see [Benchmark](#benchmark)). For a
one-shot script or a batch job, the blocking `SQLAlchemySource` is simpler and
slightly faster.

## Install

```bash
pip install "whoosh-ng[sqlalchemy-async]" asyncpg   # or aiosqlite
```

The extra provides `sqlalchemy[asyncio]`; the driver is yours to choose.

## Configuration

Build the source directly, or through `DataSourceConfig`:

```python
from whoosh_modern.data_sources.config import DataSourceConfig

source = DataSourceConfig(
    type="sqlalchemy_async",
    connection="postgresql+asyncpg://user:pass@localhost:5432/shop",
    query="SELECT id, title, body, updated_at FROM articles",
    incremental_field="updated_at",
    id_field="id",
    sample_size=5,
    options={"allow_free_query": True},  # a free SQL query is opt-in since 8.0
).create()
```

`DataSourceConfig` exposes `connection` (a URL or an `AsyncEngine`), `query`,
`incremental_field`, `id_field` and `sample_size`. The class itself also takes
`params`, `fetch_size`, `overrides`, `exclude` and `engine_options`:

```python
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

source = AsyncSQLAlchemySource(
    "postgresql+asyncpg://user:pass@localhost:5432/shop",
    "SELECT * FROM articles WHERE lang = :lang",
    params={"lang": "fr"},
    fetch_size=2000,
    engine_options={"pool_size": 5},
    allow_free_query=True,
)
```

A source built from a URL owns its engine: `aclose()` (or leaving `async with`)
disposes of it. An `AsyncEngine` you pass in stays yours to dispose.

The query goes through SQLAlchemy `text()`: write `:name` for a bind parameter
and `\:` for a literal colon (a JSON literal such as `'{"a":1}'`, for example).

`incremental_field` and `id_field` must be plain column names. They are
validated because they are placed in SQL; values always travel as bind
parameters.

### Schema discovery

`await source.adiscover_schema()` samples the first `sample_size` rows and
infers the Whoosh types from the Python values the driver returns, for example:

| PostgreSQL type | Python value | Whoosh field |
|---|---|---|
| `integer`, `bigint` | `int` | `NUMERIC` (int) |
| `numeric`, `double precision` | `Decimal`, `float` | `NUMERIC` (float) |
| `text`, `varchar`, `uuid` | `str`, `UUID` | `TEXT` |
| `jsonb` | `dict` | `KEYWORD` |
| `boolean` | `bool` | `BOOLEAN` |
| `timestamp`, `timestamptz`, `date` | `datetime`, `date` | `DATETIME` |

Integers beyond 32 bits (`bigint`) give a 64-bit `NUMERIC`, and a column
with fractional values (`Decimal`, `float`) gives `NUMERIC(float)`, so `1.50`
is not truncated to `1`. Only the sampled rows are inspected: if the first
wide or fractional value comes later, pass an override such as
`overrides={"big": NUMERIC(int, bits=64), "price": NUMERIC(float)}`.
A `Decimal` is indexed as a `float`: past 15 significant digits, store the
exact value in a separate `STORED` or `TEXT` field. Use `exclude=[...]` to
drop columns.
`SearchView` converts `Decimal`, `UUID` and `jsonb` values for you; `aindex`
writes the values as they come, so cast them in the query (`price::float8`,
`uid::text`, `meta::text`) when you use it directly.

## Streaming and keyset pagination

Two read modes cover the two needs.

- **Full reads** (`aiter_documents`, `astream_batches`) run the query once and
  stream the result through `AsyncConnection.stream` in partitions of
  `fetch_size` rows. Memory stays bounded by one partition, whatever the table
  size. Keep an `ORDER BY` in your query if you need a stable order.
- **Incremental reads** (`aiter_changes`) wrap your query and read in keyset
  order on `(incremental_field, id_field)`: rows with a greater timestamp, or
  the same timestamp and a greater id. There is no `OFFSET`, so the cost does not
  grow with the position, and rows sharing a timestamp are neither lost nor read
  twice.

## Incremental sync with `aiter_changes`

After each yielded row, `source.watermark` holds `(incremental value, id)`.
Store it, and pass both parts back to resume exactly where you stopped:

```python
async def sync(source, since, since_id=None):
    async for doc in source.aiter_changes(since, since_id):
        ...  # update the index
    return source.watermark  # persist it for the next run
```

`since_id` requires `id_field`; `aiter_changes` itself requires
`incremental_field`. Both raise `DataSourceError` otherwise.

## Indexing with `aindex`

`aindex` reads a source into an index with bounded memory:

```python
from whoosh_modern.indexing import aindex

async with AsyncSQLAlchemySource(url, query, allow_free_query=True) as source:
    schema = await source.adiscover_schema()
    report = await aindex(
        source, ix, batch_size=1000, commit_every=10, queue_size=4
    )
print(report.documents, report.batches, report.elapsed_seconds)
```

If the run fails or the task is cancelled, the reader is closed (connections go
back to the pool), the writer is cancelled, and the index keeps only the batches
committed with `commit_every`.

### Backpressure

A producer task reads batches into an `asyncio.Queue` of `queue_size` items
while the writer thread consumes them. When indexing is slower than the
database, the queue fills and the producer waits on `put`, which stops reading:
at most `queue_size` batches (plus the one being written) are in memory. Raise
`queue_size` to smooth bursts, lower it to cap memory.

## SearchView async methods

`SearchView.abuild`, `arefresh` and `areindex` accept the async source and keep
the validation, quality and drift behaviour of their blocking twins:

```python
from whoosh.fields import ID
from whoosh_modern.views import SearchView

view = SearchView(
    "articles",
    source,
    incremental_field="updated_at",
    fields={"id": ID(stored=True, unique=True)},  # needed for updates
)
ix = await view.abuild("indexdir")
changed = await view.arefresh()
```

Declare a unique key, as above, so a refreshed row replaces its old version
instead of adding a second document. The first `arefresh` after `abuild` reads
the whole source again; the next ones read only what changed.

## Benchmark

`benchmark/async_sqlalchemy_benchmark.py` indexes the same generated table with
the blocking `SQLAlchemySource` and with `AsyncSQLAlchemySource` plus `aindex`:

```bash
python benchmark/async_sqlalchemy_benchmark.py --rows 100000 --json result.json
python benchmark/async_sqlalchemy_benchmark.py --rows 50000 \
    --url postgresql+asyncpg://user:pass@localhost:5432/db
```

With `--url`, the blocking source needs a sync driver (`psycopg[binary]`, or
pass `--sync-url`). Measured on one Windows 11 laptop, Python 3.12, PostgreSQL
17 in a local Docker container, one run each:

| Backend | Rows | Source | Docs/s | Peak Python memory |
|---|---|---|---|---|
| SQLite (aiosqlite) | 100,000 | sync | 3,565 | 548 MB |
| SQLite (aiosqlite) | 100,000 | async | 2,764 | 547 MB |
| PostgreSQL (asyncpg) | 50,000 | sync | 3,076 | 274 MB |
| PostgreSQL (asyncpg) | 50,000 | async | 2,069 | 274 MB |

These numbers depend on the hardware, the database latency and the document
size: treat them as an order of magnitude, not a guarantee. They show that
(a) the async path costs 20 to 30 percent of throughput on a local database,
because the Whoosh writer is the bottleneck and the async path adds a queue and
thread hand-offs; and (b) peak memory is the same, since it is dominated by the
Whoosh writer buffer (`limitmb`), not by the source. What you buy is a free event
loop. Network latency to a remote database is where overlapping reads and
writes helps most.

## See also

- [Data sources](../examples/data-sources.md): every source, including
  `AsyncSQLAlchemySource` and `SyncSourceAdapter`.
- [SearchView](../examples/search-view.md#async-sources): `abuild`, `arefresh`,
  `areindex`.
- [Modern indexing](modern-indexing.md): `AsyncBatchIndexWriter`.
- [Data source contract and connector registry](./data-source-manager.md) — source contract
- [CSV source](./csv-source.md) — options, types and checkpoints
