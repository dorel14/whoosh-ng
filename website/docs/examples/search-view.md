---
title: "SearchView"
sidebar_position: 250
---

# SearchView

`SearchView` integrates a `DataSource` with Whoosh indexing. It discovers
schema, validates the source, builds the index, and supports incremental
refresh and schema evolution.

## Basic Usage

```python
from whoosh_modern.views import SearchView
from whoosh_modern.data_sources.sql import SQLSource
import sqlite3

conn = sqlite3.connect("data/articles.db")
source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
)

view = SearchView(
    name="articles",
    source=source,
)

# Build index (discovers schema, validates, populates)
ix = view.build("indexdir")
```

## Full Reindex vs Incremental Refresh

```python
# Full reindex (clears and rebuilds the entire index)
count = view.reindex()

# Incremental refresh (only changed documents since last sync)
count = view.refresh()
```

## Propagating Deletions (Soft Deletes)

`refresh()` only sees rows whose `incremental_field` moved forward, so a row
removed with `DELETE` never reaches the index. Use a soft-delete column
instead: set it (and bump `incremental_field`) when a row is deleted, and pass
it as `deleted_column`. `SQLSource` and `SQLAlchemySource` then:

- skip soft-deleted rows in `iter_documents()`, `stream_batches()` and
  `iter_changes()`, so a full build never indexes them;
- report them through `iter_change_events(since)` as `Change` events of kind
  `"delete"`, keyed by `id_field` (which becomes mandatory).

`SearchView.refresh()` detects sources that implement `iter_change_events` and
removes deleted documents from the index by `id_field`. Mark `id_field` as
`unique` so that updates replace the old document instead of duplicating it.

```python
import sqlite3

from whoosh.fields import ID
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.views import SearchView

conn = sqlite3.connect("data/articles.db")
# articles(id TEXT, title TEXT, updated_at TEXT, deleted_at TEXT NULL)
source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    deleted_column="deleted_at",  # non-NULL means deleted
)
view = SearchView(
    name="articles",
    source=source,
    fields={"id": ID(stored=True, unique=True)},
    incremental_field="updated_at",
)
view.build("indexdir")

# Later, the application soft-deletes a row:
conn.execute(
    "UPDATE articles SET deleted_at = datetime('now'), updated_at = datetime('now') "
    "WHERE id = '42'"
)
conn.commit()

view.refresh()  # document 42 is removed from the index
```

You can also consume the events yourself, for example to feed another system:

```python
from datetime import datetime

for change in source.iter_change_events(since=datetime(2024, 1, 1)):
    if change.kind == "delete":
        print("deleted", change.doc_id)
    else:
        print("upserted", change.document)
```

Any source can join in by implementing the `ChangeEventDataSource` protocol
(`whoosh_modern.data_sources.changes`): a single
`iter_change_events(since)` method yielding `Change.upsert(document, doc_id)`
or `Change.delete(doc_id)`.

## Validation

```python
# Run validation before building
results = view.validate()
for result in results:
    print(f"Level {result.level}: {'PASS' if result.passed else 'FAIL'}")
    for error in result.errors:
        print(f"  ERROR: {error}")
    for warning in result.warnings:
        print(f"  WARNING: {warning}")
```

Validation levels:
1. **Structural** — DataSource availability, schema detection
2. **Search** — Indexable fields, term vectors, searchable analyzers
3. **Performance** — Performance warnings (e.g., TEXT fields on large datasets)
4. **Runtime** — Sample iteration, type conformance

## Field Overrides

Customize field types after schema discovery:

```python
from whoosh.fields import TEXT, NUMERIC, DATETIME

view = SearchView(
    name="custom",
    source=source,
    fields={
        "title": TEXT(stored=True, phrase=False),
        "price": NUMERIC(int, sortable=True),
        "published": DATETIME(sortable=True),
    },
)
```

## Facets

Configure facet settings:

```python
view = SearchView(
    name="faceted",
    source=source,
    facets={
        "category": {"type": "terms", "limit": 50},
        "price": {"type": "range", "buckets": ["0-100", "100-500", "500+"]},
    },
)
```

## Middleware

Attach middleware to the search pipeline:

```python
from whoosh_modern.views import SearchView
from whoosh_modern.middleware import LoggingMiddleware, RetryMiddleware

view = SearchView(
    name="with_middleware",
    source=source,
    middleware=[
        RetryMiddleware(attempts=3, backoff="exponential"),
        LoggingMiddleware(),
    ],
)
```

## Strict Mode

```python
view = SearchView(
    name="strict",
    source=source,
    strict=True,  # Raise ValidationError on any validation failure
)
```

## Schema Evolution

Add new fields to an existing index without a full reindex:

```python
view = SearchView(name="articles", source=source)
view.build("indexdir")

# Add a new field
view.evolve_schema({
    "new_field": TEXT(stored=True),
})
```

### Schema Version Checking

```python
view = SearchView(name="articles", source=source, schema_version="2.1")
view.build("indexdir")

# Check if the stored schema version matches
if not view.check_schema_version():
    print("Schema version mismatch, consider reindexing")
```

## Async Sources

With a source that has `astream_batches` or `aiter_documents` (for example
`AsyncSQLAlchemySource`), use the async twins `abuild`, `arefresh` and
`areindex`. Reading happens on the event loop; every index write runs on one
dedicated thread. Validation samples the first 100 documents. Sources without
async methods run the blocking version in a worker thread, so the same code
works for any source.

```python
import asyncio

from whoosh.fields import ID
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.views import SearchView


async def main() -> None:
    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT * FROM articles",
        incremental_field="updated_at",
        id_field="id",
    ) as source:
        view = SearchView(
            "articles",
            source,
            incremental_field="updated_at",
            fields={"id": ID(stored=True, unique=True)},  # needed for updates
        )
        ix = await view.abuild("indexdir_view")
        print(ix.doc_count(), "documents")
        print(await view.arefresh(), "refreshed")  # first refresh re-reads everything
        print(await view.arefresh(), "refreshed")  # nothing new since the watermark


asyncio.run(main())
```

`arefresh` follows the same watermark rule as `refresh`: the next sync starts
after the highest `incremental_field` value seen. A source given as an
`AsyncEngine` must not be used on another event loop at the same time; see
[Data Sources](data-sources.md) for the blocking `SyncSourceAdapter` route.
