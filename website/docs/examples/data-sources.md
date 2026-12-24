---
title: "Data Sources"
sidebar_position: 253
---

# Data Sources

Whoosh-NG provides a flexible data source layer for indexing documents from SQL databases, REST APIs, GraphQL APIs, file-based formats, and custom data providers.

## DataSource Protocol

All data sources implement the `DataSource` protocol, which defines the interface for querying, schema discovery, and metadata retrieval.

```python
from whoosh_modern.data_sources import DataSource

class DataSource(Protocol):
    @property
    def name(self) -> str: ...

    def discover_schema(self) -> Schema: ...
    def iter_documents(self) -> Iterator[Document]: ...
    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]: ...
    def health_check(self) -> bool: ...
```

### Capability Protocols

| Protocol | Description |
|----------|-------------|
| `DataSource` | Base protocol: name, schema, iteration, metadata |
| `IncrementalDataSource` | Supports `iter_changes(since)` |
| `AsyncDataSource` | Async document streaming via `aiter_documents()` |
| `RefreshableDataSource` | `refresh()` support |
| `CountableDataSource` | `document_count()` |
| `MetadataDataSource` | `metadata()` |
| `ObservableDataSource` | Observer callbacks for document changes |

---

## SQLSource

`SQLSource` connects to SQL databases and yields documents from query results with automatic connection pooling.

### Basic Usage

```python
from whoosh_modern.data_sources.sql import SQLSource
import sqlite3

conn = sqlite3.connect("mydb.db")
source = SQLSource(
    connection=conn,
    query="SELECT * FROM products",
    allow_free_query=True,
)

# Discover schema from result-set metadata
schema = source.discover_schema()

# Iterate documents
for doc in source.iter_documents():
    print(doc["title"], doc["price"])

# Get metadata
meta = source.metadata()
# {"type": "sql", "query": "SELECT * FROM products", ...}

# Get document count
count = source.document_count()
```

### Connection Pooling (SQLSource)

Connection pooling is supported via `pool_size` for long-running processes:

```python
from whoosh_modern.data_sources.sql import SQLSource

source = SQLSource(
    connection="sqlite:///mydb.db",  # URL or connection object
    query="SELECT * FROM products",
    pool_size=10,          # Max connections in pool,
    allow_free_query=True,
)
```

### GROUP BY Aggregation

```python
source = SQLSource(
    connection=conn,
    query="""
        SELECT category, COUNT(*) as doc_count,
               AVG(price) as avg_price
        FROM products
        GROUP BY category
    """,
    allow_free_query=True,
)

# Each aggregated row becomes a document
for doc in source.iter_documents():
    print(doc["category"], doc["doc_count"], doc["avg_price"])
```

### JOINs with Column Aliases

`SQLSource` uses result-set metadata for schema discovery. Always use column aliases in JOINs.

```python
source = SQLSource(
    connection=conn,
    query="""
        SELECT
            p.id AS product_id,
            p.name AS product_name,
            c.name AS category_name
        FROM products p
        JOIN categories c ON p.category_id = c.id
    """,
    allow_free_query=True,
)
```

### Incremental Sync

```python
from datetime import datetime

source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    allow_free_query=True,
)

# Get documents changed since a timestamp
for doc in source.iter_changes(since=datetime(2025, 1, 1)):
    print(doc["id"], doc["updated_at"])
```

### Security

- **Identifiers are allowlisted.** `incremental_field`, `id_field` and `deleted_column`
  must match `[A-Za-z_][A-Za-z0-9_]*` (ASCII letters, digits, underscores). They are checked
  in the constructor and quoted wherever SQL is generated. `"id)--"`, `"a;b"`, `"x/**/y"`,
  `"a b"` and non-ASCII names raise `DataSourceError`. Keywords such as `select` are valid
  column names (they are quoted).
- **Queries are checked.** The `query` must be a single read-only `SELECT` (validated with
  `sqlglot`, extra `sql`), connections opened from a configuration are read-only, and statement
  timeouts can be set. A free `query` is refused unless you pass `allow_free_query=True`.
  Never build it from user input. See [SQL safety](../modern/data-source-manager.md#sql-safety).
- **Secrets are masked.** `repr()`, `name`, `metadata()` and log messages of the sources and of
  `DataSourceConfig` / `DataSourceConfigModel` replace passwords, tokens, API keys and URL
  credentials with `***` (`postgresql://bob:***@host/db`). Use
  `whoosh_modern.data_sources.secrets.redact()` for your own logs.
- **Connection strings.** In a config file, `connection` may be `sqlite:///path/to.db` or a
  `.db` / `.sqlite` path (opened with `sqlite3`), or any other SQLAlchemy URL (requires
  SQLAlchemy, `pip install "whoosh-ng[models]"`).

### SQLAlchemySource

For SQLAlchemy users, use `SQLAlchemySource` which supports engine-based connection management:

```python
from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
from sqlalchemy import create_engine

engine = create_engine("postgresql://user:pass@localhost/mydb")
source = SQLAlchemySource(
    engine=engine,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    allow_free_query=True,
)

schema = source.discover_schema()
```

### AsyncSQLAlchemySource

`AsyncSQLAlchemySource` reads from a SQLAlchemy `AsyncEngine` without blocking
the event loop, for FastAPI and other asyncio applications. Install the
`sqlalchemy-async` extra and an async driver (`aiosqlite`, `asyncpg`, ...):

```bash
pip install "whoosh-ng[sqlalchemy-async]" aiosqlite
```

Pass a URL (the source creates the engine and closes it on `aclose()` or at the
end of `async with`) or an existing `AsyncEngine` (it stays yours to dispose).
Rows are streamed in partitions of `fetch_size`.

```python
import asyncio
import os

from whoosh.index import create_in
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource


async def build_index() -> None:
    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///data/articles.db",  # or "postgresql+asyncpg://..."
        "SELECT id, title, body, updated_at FROM articles",
        incremental_field="updated_at",
        id_field="id",
        fetch_size=500,
        allow_free_query=True,
    ) as source:
        schema = await source.adiscover_schema()
        print(await source.adocument_count(), "documents")

        os.makedirs("indexdir", exist_ok=True)
        ix = create_in("indexdir", schema)
        writer = ix.writer()
        async for batch in source.astream_batches(batch_size=500):
            # Indexing is CPU-bound: keep it off the event loop.
            await asyncio.to_thread(lambda b=batch: [writer.add_document(**d) for d in b])
        await asyncio.to_thread(writer.commit)


asyncio.run(build_index())
```

Incremental reads use keyset order on `(incremental_field, id_field)`. After
each row, `source.watermark` holds `(updated_at, id)`; pass both back to resume
exactly where you stopped, even when several rows share a timestamp:

```python
async def sync(source: AsyncSQLAlchemySource, since, since_id=None) -> tuple:
    async for doc in source.aiter_changes(since, since_id):
        ...  # update the index
    return source.watermark  # store it for the next run
```

Bind parameters go in `params` (`:name` placeholders):

```python
source = AsyncSQLAlchemySource(
    engine,
    "SELECT * FROM articles WHERE lang = :lang",
    params={"lang": "fr"},
    allow_free_query=True,
)
```

See [Async SQLAlchemy source](../modern/data-sources-async.md) for streaming vs
keyset reads, backpressure and benchmark numbers.

### Indexing an async source with `aindex`

`aindex` streams an async source into an index with bounded memory: a producer
task reads batches into a queue of `queue_size` items while a single writer
thread indexes them (the event loop is never blocked). If the run fails or the
task is cancelled, the reader generator is closed (connections go back to the
pool), the writer is cancelled and the index stays valid with only the
documents committed so far (`commit_every`).

```python
import asyncio
import os

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.indexing import aindex


async def main() -> None:
    schema = Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True), body=TEXT)
    os.makedirs("indexdir", exist_ok=True)
    ix = create_in("indexdir", schema)

    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT CAST(id AS TEXT) AS id, title, body FROM articles",
        allow_free_query=True,
    ) as source:
        report = await aindex(
            source,
            ix,
            batch_size=500,
            commit_every=10,  # keep committed batches if the run is interrupted
            queue_size=4,  # at most 4 batches in memory between read and write
            callback=lambda r: print(r.documents, "documents"),
        )
    print(report.documents, report.batches, f"{report.elapsed_seconds:.2f}s")


asyncio.run(main())
```

`AsyncBatchIndexWriter` is the lower-level building block
(`aadd_batch`, `aupdate_batch`, `adelete_batch`, `aapply_changes`, `aclose`,
`acancel`); every call runs on one dedicated thread.

### Using an async source from blocking code

`SyncSourceAdapter` gives an async source the blocking `DataSource` interface
(`discover_schema`, `iter_documents`, `stream_batches`, `iter_changes`,
`document_count`, `health_check`), so it works with the synchronous
`SearchView.build()`. It runs the source on a private event loop in a daemon
thread. Breaking out of a loop early closes the async generator.

```python
from whoosh_modern.data_sources import SyncSourceAdapter
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.views import SearchView

# Pass a URL (not an AsyncEngine): the engine is then created on the adapter's loop.
with SyncSourceAdapter(
    AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT * FROM articles",
        incremental_field="updated_at",
        id_field="id",
        allow_free_query=True,
    )
) as source:
    view = SearchView("articles", source, incremental_field="updated_at")
    ix = view.build("indexdir_sync")
    print(ix.doc_count(), "documents")
    for batch in source.stream_batches(4):
        print(len(batch))
```

Two rules apply:

- Do not call the adapter (or `AsyncBridge`) from a thread that runs an event
  loop: it raises `RuntimeError`. In async code use the async API
  (`aindex`, `SearchView.abuild`).
- Loop affinity: an `AsyncEngine` must not be used on two event loops at the
  same time. Give `AsyncSQLAlchemySource` a URL rather than an engine you also
  use elsewhere, so the engine is created on the adapter's loop.

For fully blocking code without the adapter, `SQLAlchemySource` remains available.


### PeeweeSource

For Peewee ORM users:

```python
from whoosh_modern.data_sources.peewee_ds import PeeweeSource
from peewee import SqliteDatabase

db = SqliteDatabase("mydb.db")
source = PeeweeSource(
    database=db,
    model=MyArticleModel,
    fields=["id", "title", "content"],
)

schema = source.discover_schema()
```

### TortoiseSource

For Tortoise ORM users (async):

```python
from whoosh_modern.data_sources.tortoise_ds import TortoiseSource

source = TortoiseSource(
    model="myapp.models.Article",
    fields=["id", "title", "content"],
)

schema = source.discover_schema()
count = source.document_count()
```

---

## Application-fed sources

`IterableSource` and `AsyncIterableSource` index rows that the application reads
itself. Use them when whoosh-ng must not own a database connection, for example in
an API where only the API talks to the database through its own `AsyncSession`.

Each source stores a *factory*, a callable that returns the rows. The factory is
called again for every read, so the source can be read many times, and the
constructor does no I/O. When a read stops early (schema sampling, a cancelled
task), the application's generator is closed, which releases its session.

```python
from whoosh_modern.data_sources.iterable import AsyncIterableSource
from whoosh_modern.indexing import BatchIndexWriter


async def track_rows():
    async with sessionmaker() as session:  # the application's own session
        result = await session.stream(select(Track))
        async for track in result.scalars():
            yield {"id": str(track.id), "title": track.title, "year": track.year}


async def changed_rows(since):
    async with sessionmaker() as session:
        result = await session.stream(select(Track).where(Track.updated_at > since))
        async for track in result.scalars():
            yield {"id": str(track.id), "title": track.title, "updated_at": track.updated_at}


source = AsyncIterableSource(
    track_rows,
    name="tracks",
    changes_factory=changed_rows,
    id_field="id",
    incremental_field="updated_at",
)

with BatchIndexWriter(ix) as writer:
    async for batch in source.astream_batches(500):
        writer.add_batch(batch)
last_sync = source.watermark

# Later: upsert what changed since the last sync.
with BatchIndexWriter(ix) as writer:
    writer.update_batch([doc async for doc in source.aiter_changes(last_sync)])
last_sync = source.watermark
```

Options (both classes):

| Option | Description |
|---|---|
| `factory` | Callable returning an iterable (sync) or async iterable (async) of row mappings |
| `changes_factory` | Callable taking `since` and returning the changed rows; enables `iter_changes()` / `aiter_changes()` |
| `row_mapper` | Turns a row into a document dict, or returns `None` to skip it (may be a coroutine function for the async source) |
| `schema` | Schema returned by `discover_schema()` instead of inferring one from a sample |
| `id_field` | Unique document id field, for upserts |
| `incremental_field` | Field whose last value becomes `source.watermark` during a changes stream |
| `sample_size`, `overrides`, `exclude` | Schema inference options, as for the other sources |

`IterableSource` works the same way with a plain function or generator, for example
`IterableSource(lambda: rows)`. Both can also be built with
`DataSourceConfig(type="iterable", factory=...)` or `type="async_iterable"`; the
factory is set from code, not from a configuration file.

## RESTSource

`RESTSource` fetches documents from REST APIs with pagination and authentication.

### Basic Usage

```python
from whoosh_modern.data_sources.rest import RESTSource

source = RESTSource(
    url="https://api.example.com/v2/products",
    method="GET",
    headers={"Authorization": "Bearer your_token"},
    pagination="page",
    page_size=50,
)

# Discover schema from first page
schema = source.discover_schema()

# Iterate all documents (handles pagination automatically)
for doc in source.iter_documents():
    print(doc["name"], doc["price"])

# Get document count
count = source.document_count()
```

### Pagination Strategies

| Strategy | Parameters | Behavior |
|----------|-----------|----------|
| `page` | `?page=N&size=M` | Fetches page N with M items per page |
| `offset` | `?offset=N&limit=M` | Fetches M items starting at N |
| `cursor` | `?cursor=XYZ&size=M` | Follows `next_cursor` in response |

```python
# Page-based pagination
source = RESTSource(
    url="https://api.example.com/articles",
    pagination="page",
    page_size=50,
)

# Offset-based pagination
source = RESTSource(
    url="https://api.example.com/records",
    pagination="offset",
    page_size=100,
)

# Cursor-based pagination
source = RESTSource(
    url="https://api.example.com/feed",
    pagination="cursor",
    page_size=100,
)
```

### Authentication

```python
# Bearer token via headers
source = RESTSource(
    url="https://api.example.com/data",
    headers={"Authorization": "Bearer your_token"},
)

# API key via headers
source = RESTSource(
    url="https://api.example.com/data",
    headers={"X-API-Key": "your_api_key"},
)

# Basic auth via headers
import base64
creds = base64.b64encode(b"user:pass").decode()
source = RESTSource(
    url="https://api.example.com/data",
    headers={"Authorization": f"Basic {creds}"},
)
```

### Document Path

For nested API responses, use `document_path` to extract documents:

```python
# API returns: {"data": {"results": [...]}}
source = RESTSource(
    url="https://api.example.com/api/v2/products",
    document_path="data.results",
    pagination="page",
)
```

---

## GraphQLSource

`GraphQLSource` fetches documents from a GraphQL API endpoint:

```python
from whoosh_modern.data_sources.graphql import GraphQLSource

source = GraphQLSource(
    url="https://api.example.com/graphql",
    query="""
        query GetProducts($limit: Int!, $offset: Int!) {
            products(limit: $limit, offset: $offset) {
                id
                name
                price
                description
            }
        }
    """,
    pagination="offset",
    page_size=100,
    headers={"Authorization": "Bearer your_token"},
)

schema = source.discover_schema()
for doc in source.iter_documents():
    print(doc["id"], doc["name"])
```

---

## File-Based Data Sources

Whoosh-NG supports indexing from various file formats with optimized readers.

### FastCSVSource

High-performance CSV reader with configurable encoding and delimiter:

```python
from whoosh_modern.data_sources.fast_csv import FastCSVSource

source = FastCSVSource(
    file_path="data/products.csv",
    id_field="id",
    incremental_field="updated_at",
    delimiter=",",
    encoding="utf-8",
)

schema = source.discover_schema()
count = source.document_count()
for doc in source.iter_documents():
    print(doc)
```

### JSONSource

Index from JSON files or JSON Lines (.jsonl) files:

```python
from whoosh_modern.data_sources.json import JSONSource

# JSON array file
source = JSONSource(file_path="data/products.json")

# JSON Lines file (one JSON object per line)
source = JSONSource(
    file_path="data/logs.jsonl",
    format="jsonl",
)

schema = source.discover_schema()
```

### ParquetSource

Index from Parquet files using pyarrow or pandas backend:

```python
from whoosh_modern.data_sources.parquet_ds import ParquetSource

source = ParquetSource(
    file_path="data/large_dataset.parquet",
    engine="pyarrow",  # or "pandas"
    batch_size=1000,
)

schema = source.discover_schema()
```

### PandasSource

Index directly from a pandas DataFrame:

```python
from whoosh_modern.data_sources.pandas_ds import PandasSource
import pandas as pd

df = pd.read_csv("data/products.csv")
source = PandasSource(dataframe=df)

schema = source.discover_schema()
```

### PolarsSource

Index from a Polars DataFrame (faster, lazy evaluation):

```python
from whoosh_modern.data_sources.polars_ds import PolarsSource
import polars as pl

df = pl.read_csv("data/products.csv")
source = PolarsSource(dataframe=df)

schema = source.discover_schema()
```

---

## DataSourceConfig

For programmatic configuration, use `DataSourceConfig` to define data source properties:

```python
from whoosh_modern.data_sources.config import DataSourceConfig

config = DataSourceConfig(
    type="sql",
    connection=conn,
    query="SELECT * FROM products",
    id_field="id",
    incremental_field="updated_at",
    options={"allow_free_query": True},  # a free SQL query is opt-in since 8.0
)

source = config.create()
schema = source.discover_schema()
```

### Config File Support

Data source configurations can be loaded from dictionaries:

```python
from whoosh_modern.data_sources.config import DataSourceConfig

# From dict
config = DataSourceConfig.from_dict({
    "type": "rest",
    "url": "https://api.example.com/v2/products",
    "pagination": "page",
    "page_size": 50,
})
source = config.create()
```

Supported `type` values: `sql`, `sqlalchemy`, `rest`, `csv`, `json`, `graphql`,
`pydantic`, `pandas`, `polars`, `parquet`, `peewee`, `tortoise`.

### Available Data Sources

| Class | Source Type | Dependencies |
|-------|------------|--------------|
| `SQLSource` | SQLite, PostgreSQL, MySQL | `sqlite3` (stdlib) |
| `SQLAlchemySource` | Any SQLAlchemy-supported DB | `sqlalchemy` |
| `AsyncSQLAlchemySource` | Any SQLAlchemy async driver (asyncio) | `sqlalchemy[asyncio]` + driver |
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
| `IterableSource` | Rows produced by the application | none |
| `AsyncIterableSource` | Rows produced by the application (asyncio) | none |

For the shared contract (capabilities, `validate()`, `get()`, `close()`), the error codes and the connector registry, including how to publish your own connector, see [Data source contract and connector registry](../modern/data-source-manager.md).

## See also

- [CSV source](../modern/csv-source.md) — options, types and checkpoints
- [Provider Integration](../modern/provider-integration.md) — pipeline guide for all providers
