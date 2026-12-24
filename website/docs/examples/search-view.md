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
    allow_free_query=True,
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
    deleted_column="deleted_at",  # non-NULL means deleted,
    allow_free_query=True,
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

## Schema contracts and data quality

`SearchView` has three `schema_mode` values:

| Mode | Schema |
|---|---|
| `"merge"` (default) | Discovered schema, with the types in `fields=` replacing the discovered ones |
| `"discover"` | Discovered schema only. `fields=` must be empty (`ValueError` otherwise) |
| `"contract"` | `fields=` only (`ValueError` if empty). Discovery just checks that the source provides every required field, before anything is written (`ValidationError` otherwise) |

`exclude=[...]` leaves discovered fields out of the schema (`merge` and `discover`).

In `fields=`, a `FieldSpec` declares the type and what to do with values that do not fit:

| Option | Behaviour |
|---|---|
| `field` | Whoosh field (instance, class or alias) |
| `coerce` | Name from `COERCIONS` (`int`, `float`, `bool`, `date`, `datetime`, `str`) or a callable |
| `on_error` | `"null"` (default): leave the field out; `"default"`: use `default`; `"skip_document"`: drop the document; `"raise"`: `ValidationError` |
| `default` | Value used when `on_error="default"` |
| `keep_raw` | Name of a stored-only field receiving the raw source value |
| `required` | In `contract` mode, the source must provide the field (default `True`) |

Example: a music catalogue whose `year` column is text with dirty values such as `"invalid-year"`.

```python
from whoosh.fields import ID, NUMERIC, TEXT
from whoosh_modern.schema_contract import FieldSpec
from whoosh_modern.views import SearchView

view = SearchView(
    name="albums",
    source=source,  # rows: (1, "Nevermind", "1991"), (2, "Red", "invalid-year")
    schema_mode="contract",
    fields={
        "id": ID(stored=True, unique=True),
        "title": FieldSpec(TEXT(stored=True)),
        "year": FieldSpec(
            NUMERIC(int, stored=True),
            coerce="int",
            on_error="null",
            keep_raw="year_raw",
        ),
    },
    on_quality_issue=lambda field, raw, exc: print(field, raw, exc),
)
ix = view.build("indexdir")

report = view.quality_report()
print(report.rejected)  # {"year": 1}
print(report.samples)   # {"year": ["invalid-year"]}
```

Clean years become numbers (range filters and sorting work). The dirty value
is left out of `year` and kept in `year_raw`.

- `on_quality_issue(field, raw_value, error)` is called for each rejected value, whatever the `on_error` policy.
- `quality_report()` returns a `QualityReport` (`rejected`, `samples`, `skipped_documents`, `total_rejected`, `to_dict()`). It is reset at the start of each build, refresh and reindex, and `refresh()` applies the same specs.
- A plain field (not a `FieldSpec`) still raises `ValidationError` on a value it cannot hold.
- `QualityReport.sample_limit` (default 20) caps the distinct samples kept per field.

## Schema drift

The source can change after the index was built (a column added, dropped or retyped). `schema_drift()` discovers the source schema again and returns a `SchemaDiff` (`added`, `removed`, `changed`; falsy when the schemas match). Sources that cache their schema (pandas, polars, SQLAlchemy, Peewee, Tortoise, async SQLAlchemy) expose `reset_schema()`, called first so the source is read again.

```python
diff = view.schema_drift()
if diff:
    print(diff.summary())  # e.g. "added: author"
```

`on_drift` sets what `refresh()` and `arefresh()` do, before writing anything:

| `on_drift` | Behaviour |
|---|---|
| `"warn"` (default) | Logs the drift and refreshes |
| `"raise"` | Raises `SchemaDriftError` (a subclass of `SchemaMismatchError`, with `.diff`); nothing is written. Rebuild to apply the new schema |
| `"ignore"` | No check |

Any other value raises `ValueError`. The same `fields`, `exclude` and `schema_mode` rules as `build()` apply. In `contract` mode, only required contract fields the source no longer provides count, reported as `removed`.

`schema_metadata.json` in the index directory holds `schema_version`, `schema_fingerprint` and `updated_at`.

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

Fields already in the index are left alone. The added fields are recorded in `view.fields` (as optional `FieldSpec` in `contract` mode), so later refreshes fill them and `schema_drift()` does not report them, and `schema_fingerprint` is updated. Existing documents stay without the new fields until they are updated or reindexed.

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
        allow_free_query=True,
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
[Data Sources](data-sources.md) for the blocking `SyncSourceAdapter` route, and
[Async SQLAlchemy source](../modern/data-sources-async.md) for the source itself.
