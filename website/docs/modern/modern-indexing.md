---
title: "Modern Indexing API"
sidebar_position: 250
---

# Modern Indexing API

Whoosh-NG provides an optimized indexing layer in `whoosh_modern.indexing` for high-throughput document ingestion. These utilities wrap the core Whoosh writer without modifying the library internals.

## BatchIndexWriter

`BatchIndexWriter` wraps a core Whoosh writer with optimizations for batch processing of large datasets.

### Key Optimizations

- Pre-computes schema field names for fast filtering (O(1) per-field validation)
- Skips fields not in the schema (avoiding per-document overhead)
- Uses `multisegment=True` to defer merging during indexing
- Supports configurable batch commits to reduce I/O pressure
- Accepts a callback for post-commit hooks

### Basic Usage

```python
from whoosh_modern.indexing import BatchIndexWriter
from whoosh import index

ix = index.open_dir("indexdir")

writer = BatchIndexWriter(ix, batch_size=5000, commit_every=10)

for batch in source.stream_batches(batch_size=5000):
    writer.add_batch(batch)

writer.close()
```

### Context Manager

```python
with BatchIndexWriter(ix, batch_size=10000) as writer:
    for doc in documents:
        writer.add_document(doc)
```

`add_document()` takes a dict or keyword fields (`writer.add_document(id="1", body="...")`).
Documents are buffered and written `batch_size` at a time; the buffer is written
before any other operation and when the writer closes, and `cancel()` drops it.
`doc_count` counts documents once their batch is written. `update_document()` and
`delete_document(doc_id)` are the one-document forms of `update_batch()` and
`delete_batch()` (they need a unique field, see below).

### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `batch_size` | 5000 | Number of documents per batch |
| `limitmb` | 512 | Memory limit for the writer (MB) |
| `commit_every` | None | Commit after N batches (None = no auto-commit during indexing) |
| `multisegment` | True | Use multisegment mode to defer merging |
| `callback` | None | Callback invoked after each commit |
| `**writer_kwargs` | None | Additional keyword args passed to `index.writer()` |

### With Commit Profiler

```python
from whoosh_modern.indexing import BatchIndexWriter
from whoosh_modern.profiling import CommitProfilerV2

profiler = CommitProfilerV2()
with BatchIndexWriter(ix, batch_size=5000, commit_every=5, commit_profiler=profiler) as writer:
    for batch in source.stream_batches(batch_size=5000):
        writer.add_batch(batch)

print(profiler.report())
```

---

## Updates and deletes

`BatchIndexWriter` also supports upserts and deletes keyed on a schema field declared
`unique=True`. The field is auto-detected when the schema has exactly one; otherwise pass
`unique_field="id"`. Add-only usage needs no unique field.

```python
from whoosh_modern.indexing import BatchIndexWriter, Change

with BatchIndexWriter(ix, unique_field="id") as writer:
    writer.update_batch([{"id": "1", "body": "new text"}])  # upsert
    writer.delete_batch(["2", "3"])                          # delete by unique value
    stats = writer.apply_changes([
        Change("add", doc={"id": "9", "body": "nine"}),
        Change("update", doc={"id": "1", "body": "again"}),
        Change("delete", doc_id="2"),
    ])
    print(stats)  # ChangeStats(added=1, updated=1, deleted=1)
```

A `ValueError` is raised if no valid unique field is available when an update or delete is requested.

## Deleting by term or query

`delete_by_term(field, value)` and `delete_by_query(query)` delete every matching document and return how many were deleted. `query` is a `whoosh.query.Query` or a query string (parsed against the schema, searched in every `TEXT` field, all terms required). Neither needs a unique field. Documents added earlier through the same writer are committed first so they can match.

```python
with BatchIndexWriter(ix) as writer:
    n = writer.delete_by_term("tag", "obsolete")
    m = writer.delete_by_query("red shoes")
```

The async writer has `adelete_by_term` and `adelete_by_query`.

## Committing without closing

`writer.commit()` writes the buffered documents and commits them: new searchers see them, and a later `cancel()` keeps them. The writer stays open and keeps its counters.

## Async writer

`AsyncBatchIndexWriter` (in `whoosh_modern.indexing.async_writer`) runs a `BatchIndexWriter` on one dedicated thread, so the event loop never blocks. It takes the same keyword arguments and has an async version of each operation: `aadd_batch`, `aupdate_batch` (upsert), `adelete_batch`, `aapply_changes`, `aadd_document`, `aupdate_document`, `adelete_document`, `acommit`, `aclose`, `acancel`.

```python
from whoosh_modern.indexing.async_writer import AsyncBatchIndexWriter

async with AsyncBatchIndexWriter(ix, batch_size=500) as writer:
    await writer.aadd_document(id="1", title="Blue")
    await writer.aupdate_document(id="2", title="Red")
    await writer.adelete_document("3")
    await writer.acommit()  # visible now, writer still open
```

The `async with` block commits on exit, or cancels uncommitted work if the block raises.

## AnalyzerCache

`AnalyzerCache` provides an LRU cache for analyzer results, avoiding redundant analysis work on repeated field values.

### Basic Usage

```python
from whoosh_modern.indexing import BatchIndexWriter
from whoosh_modern.profiling import AnalyzerCache

cache = AnalyzerCache(maxsize=50000)
analyzer = StandardAnalyzer()

for doc in docs:
    cache_key = f"title:{doc['title']}"
    tokens = cache.get(cache_key)
    if tokens is None:
        tokens = list(analyzer(doc['title']))
        cache.put(cache_key, tokens)
```

### With get_or_compute

```python
from whoosh_modern.profiling import AnalyzerCache

cache = AnalyzerCache(maxsize=50000)
analyzer = StandardAnalyzer()

for doc in docs:
    tokens = cache.get_or_compute(
        f"title:{doc['title']}",
        lambda: list(analyzer(doc['title']))
    )
```

### Cache Statistics

```python
cache = AnalyzerCache(maxsize=50000)
# ... use cache ...

print(f"Hit rate: {cache.hit_rate:.1%}")
print(f"Size: {cache.size}/{cache.maxsize}")
print(cache.report())
# Analyzer Cache Report
# ==================================================
#   Size: 4823/50000
#   Hits: 12543
#   Misses: 3421
#   Hit rate: 78.6%
```

### Sizing from Profiling Data

```python
from whoosh_modern.profiling import AnalyzerCache, CacheAnalyzer

analyzer = CacheAnalyzer()
analysis = analyzer.analyze(source.iter_documents())

cache = AnalyzerCache.from_profiling(analysis.to_dict())
# Creates an optimally sized cache based on field repetition ratios
```

---

## FieldAnalyzerCache

`FieldAnalyzerCache` wraps an analyzer and caches results per field, automatically generating cache keys from field name and value.

### Basic Usage

```python
from whoosh_modern.profiling import FieldAnalyzerCache

field_cache = FieldAnalyzerCache(
    analyzer=StandardAnalyzer(),
    fields=["Country", "City"],
    cache_size=50000,
)

for doc in docs:
    for field in ["Country", "City"]:
        tokens = field_cache.analyze(field, doc[field])
```

### Invalidating Cache Entries

```python
# Invalidate a specific entry
field_cache.invalidate("Country", "USA")

# Clear entire cache
field_cache.clear()
```

### Cache Statistics

```python
print(f"Hit rate: {field_cache.hit_rate:.1%}")
print(field_cache.report())
# Field Analyzer Cache Report
# ==================================================
#   Fields: ['City', 'Country']
#   Cache size: 4823/50000
#   Hit rate: 96.5%
#   Hits: 12543
#   Misses: 3421
```

---

## Available Data Sources

See [Data Source Manager](./data-source-manager.md) for how these sources are configured and synchronized.

| Class | Type | Dependencies |
|-------|------|-------------|
| `SQLSource` | SQLite, PostgreSQL, MySQL | `sqlite3` (stdlib) |
| `SQLAlchemySource` | Any SQLAlchemy-supported DB | `sqlalchemy` |
| `RESTSource` | REST APIs | none (stdlib `urllib`) |
| `GraphQLSource` | GraphQL APIs | none (stdlib `urllib`) |
| `FastCSVSource` | CSV files | none |
| `JSONSource` | JSON/JSONL files | none |
| `ParquetSource` | Parquet files | `pyarrow` or `pandas` |
| `PandasSource` | pandas DataFrames | `pandas` |
| `PolarsSource` | Polars DataFrames | `polars` |
| `PeeweeSource` | Peewee ORM | `peewee` |
| `TortoiseSource` | Tortoise ORM | `tortoise-orm` |
| `PydanticSource` | Pydantic models | `pydantic` |
