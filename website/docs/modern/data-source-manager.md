---
title: "Data source contract and connector registry"
sidebar_position: 74
---

# Data source contract and connector registry

> **Module:** `whoosh_modern.data_sources` (`capabilities`, `contract`, `errors`, `registry`)

Every data source follows the same contract: a few required methods, a set of
optional ones, and a *capability* list that says which optional methods work.
Connectors (`csv`, `sql`, `rest`, ...) are listed in a registry that builds
sources from a `DataSourceConfig` and lets third-party packages add their own.
Nothing here changes how existing sources or `DataSourceConfig.create()` work.

## Capabilities

`capabilities_of(source)` returns a `frozenset[Capability]`.

| Capability | Meaning |
|---|---|
| `SCHEMA` | `discover_schema()` / `adiscover_schema()` |
| `SCAN` | `iter_documents()` / `aiter_documents()` |
| `STREAM_BATCHES` | `stream_batches()` |
| `GET_BY_ID` | `get(doc_id)` |
| `INCREMENTAL` | `iter_changes(since)` |
| `CHANGE_EVENTS` | `iter_change_events(since)` (upserts and deletes) |
| `COUNT` | `document_count()` |
| `VALIDATE` | `validate()` |
| `HEALTH_CHECK` | `health_check()` |
| `CLOSE` | `close()` / `aclose()` |
| `ASYNC` | `aiter_documents()` |

```python
from whoosh_modern.data_sources.capabilities import Capability, capabilities_of
from whoosh_modern.data_sources.fast_csv import FastCSVSource

caps = capabilities_of(FastCSVSource("articles.csv"))
Capability.INCREMENTAL in caps   # True
Capability.GET_BY_ID in caps     # False
```

Capabilities are derived from the methods a source has, so existing and custom
sources need no change. A source that has a method it cannot honestly serve
defines `capabilities()` to say so; `capabilities_of` then uses that answer.
`derive_capabilities(source)` gives the derived set to start from:

```python
from whoosh_modern.data_sources.capabilities import Capability, derive_capabilities

class MySource:
    ...
    def capabilities(self):
        return derive_capabilities(self) - {Capability.INCREMENTAL}
```

`JSONSource` and `IterableSource` (without `changes_factory`) do this: their
`iter_changes` exists for protocol compatibility but never returns changes.

## Optional methods

These protocols live in `whoosh_modern.data_sources.contract` and are
`runtime_checkable`.

### `validate()`

`ValidatableDataSource.validate()` checks the configuration, connectivity and
schema **without reading the whole source** and returns a `ValidationReport`.
It never raises for a bad configuration: failures go in the report.

```python
report = source.validate()
report.ok          # False if any check has level "error"
report.errors      # list of CheckResult(name, level, message, field)
report.warnings
report.to_dict()   # JSON-serializable, for an API or UI
report.raise_if_invalid()   # raises SourceValidationError
```

Implemented for CSV (file, encoding, header, `id_field`, `incremental_field`),
JSON (file, syntax, fields), SQL (query is a `SELECT`, it runs with `LIMIT 0`,
columns) and REST (URL, method, pagination, sizes; `validate(check_connection=True)`
also fetches the first page).

### `get(doc_id)`

`LookupDataSource.get(doc_id)` returns one document or `None`. It needs
`id_field`, and compares the stored value and its string form, so `get("2")`
finds id `2`. Implemented where it is cheap: `SQLSource` (a filtered subquery),
and `JSONSource`, `IterableSource`, `PydanticSource`, `PandasSource`,
`PolarsSource` (a scan of data already in memory or small). Sources that cannot
do it cheaply do not define it, and do not report `GET_BY_ID`.

### `close()`

`ClosableDataSource.close()` releases connections and handles and is safe to
call twice. `close_source(source)` calls it when it exists and does nothing
otherwise; `await aclose_source(source)` prefers `aclose()`. `SQLSource.close()`
closes the extra connections its pool created. The connection you pass in stays
open: it is yours to close. A connection the source opened itself (from a
connection string in a configuration, `owns_connection=True`) is closed too.

## Errors

All connector errors subclass `DataSourceError`, so existing `except` clauses
keep working. The ones raised by `DataSourceConfig.create()` also subclass
`ValueError`, which is what it raised before. Each has a stable `code`:

| Error | `code` | Raised when |
|---|---|---|
| `ConnectorNotFound` | `connector_not_found` | the type is not registered (`.available` lists the types) |
| `ConnectorConfigError` | `connector_config_invalid` | a required parameter is missing or invalid |
| `ConnectorUnavailable` | `connector_unavailable` | an optional dependency is missing (`.extra` names the pip extra) |
| `ConnectionFailed` | `connection_failed` | the backend cannot be reached |
| `SourceValidationError` | `source_validation_failed` | `report.raise_if_invalid()` on a failed report |

```python
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import ConnectorUnavailable

try:
    DataSourceConfig(type="sqlalchemy", connection="sqlite://").create()
except ConnectorUnavailable as exc:
    print(exc.code, exc.extra)   # connector_unavailable models
```

## The connector registry

```python
from whoosh_modern.data_sources.registry import get_registry

registry = get_registry()
for info in registry.connectors():
    print(info.id, info.display_name, sorted(c.value for c in info.capabilities))

info = registry.get("sql")
info.required_params     # ('connection', 'query')
info.install_hint()      # '' (stdlib); "pip install 'whoosh-ng[models]'" for sqlalchemy
info.to_dict()           # JSON-serializable
```

A `ConnectorInfo` holds the id, display name, description, category
(`file`, `database`, `api`, `memory`, `orm`), `params` (`ParamSpec` with
`required`), `capabilities`, the pip `extra` or `requires` packages, and
`limitations`. The registry is pre-filled with every built-in type: `csv`,
`json`, `sql`, `sqlalchemy`, `sqlalchemy_async`, `rest`, `graphql`, `parquet`,
`pandas`, `polars`, `pydantic`, `peewee`, `tortoise`, `iterable` and
`async_iterable`.

Listing connectors imports no optional dependency: factories are resolved by
dotted path the first time a source is built.

`DataSourceConfig.create()` and `DataSourceEngine` (the `data_source` section
of `WhooshNGConfig`) both build through the registry, so they support the same
types, third-party ones included. Free-form parameters for third-party
connectors go in `options`, on `DataSourceConfig` and on `DataSourceConfigModel`.

## Publish a third-party connector

Declare an entry point in the `whoosh_ng.connectors` group. It is separate from
`whoosh_ng.plugins` (search plugins) and the legacy `whoosh.*` groups are not
read.

```toml
# pyproject.toml of your package
[project.entry-points."whoosh_ng.connectors"]
acme = "acme_whoosh.connector:connector_info"
```

The target is a `ConnectorInfo`, a callable returning one, or a callable
returning several:

```python
# acme_whoosh/connector.py
from whoosh_modern.data_sources.capabilities import Capability
from whoosh_modern.data_sources.registry import (
    ConnectorInfo,
    ParamSpec,
    connector_param_values,
)

PARAMS = (ParamSpec("token", required=True), ParamSpec("region"))


def _factory(config):
    from acme_whoosh.source import AcmeSource   # import your SDK here, not at module level

    return AcmeSource(**connector_param_values(config, PARAMS))


connector_info = ConnectorInfo(
    id="acme",
    display_name="Acme CRM",
    factory=_factory,                 # or "acme_whoosh.connector:_factory"
    params=PARAMS,
    capabilities=frozenset({Capability.SCHEMA, Capability.SCAN}),
    extra="acme",
)
```

Users then write `DataSourceConfig(type="acme", options={"token": "..."})`.
`connector_param_values` reads each parameter from `options`, then from the
config's own fields, and raises `ConnectorConfigError` for a missing required one.

The group is read once, on the first lookup of an unknown id or the first
listing. A broken entry point is logged and skipped, never raised, and a
third-party id cannot replace a built-in connector. If the factory raises
`ImportError`, the user gets a `ConnectorUnavailable` with the install hint
built from `extra` or `requires`.

You can also register in code: `get_registry().register(info)`.

## Behaviour notes

- `DataSourceEngine` used to build only `csv`, `json`, `sql`, `rest` and
  `parquet` and ignored `id_field`, `incremental_field`, `document_path` and the
  pagination settings. It now supports every registered type and applies them.
- `SQLSource.close()` is new. It never closes a connection you passed in; it
  closes the one it opened from a configuration connection string.

## REST APIs

```python
from whoosh_modern.data_sources.rest import RESTSource

source = RESTSource(
    "https://shop.example.com/v1/products?active=1",
    auth={"type": "bearer", "token": token},  # or basic, or api_key with an optional "header"
    pagination="page",            # page, offset, cursor, next, or None
    page_param="p",               # the names this API uses
    size_param="per_page",
    flatten=True,                 # {"brand": {"name": ...}} becomes "brand.name"
)
source.probe()                    # lists of documents, pagination and total of the first response
```

- `document_path` is found when it is not given: the response itself, `results`, `data`, `items`..., else its likeliest list of objects. A response without any list is an error.
- `next` follows the link of the response (`next`, `@odata.nextLink`, the `Link` header, or `next_path`).
- A read is complete or fails. It does not stop because a page is shorter than asked, since a server may cap the size; `max_pages` stops it on purpose.
- A busy server (429, 502, 503, 504) is asked again, after the delay it gives, four times at most.
- Redirections and next pages stay on the same server, so credentials go nowhere else. Responses are limited to 50 MB. Only `GET` is supported.

## SQL safety

> **Module:** `whoosh_modern.data_sources.sql_safety` (extra `sql`: `pip install "whoosh-ng[sql]"`)

A SQL query typed into a user interface or an API is untrusted input. SQL sources now have
three layers of defence.

### SELECT-only validator

`validate_select_only(sql, dialect=None)` parses the text with `sqlglot` (never a regular
expression, so `'a;b'` and `/* ; DROP TABLE t */` are handled correctly) and accepts only:

- exactly one statement;
- a `SELECT`, `WITH ... SELECT` or a set operation (`UNION`, ...) of selects.

It refuses any DML or DDL node anywhere (modifying CTEs, `SELECT INTO`, `INTO OUTFILE`,
`COPY`, `ATTACH`, `PRAGMA`, `SET`, `FOR UPDATE`) and any call to a function of
`FORBIDDEN_FUNCTIONS` (`pg_read_file`, `lo_import`, `dblink`, `load_extension`, `LOAD_FILE`,
`pg_sleep`, ...). It raises `UnsafeQueryError` (`code = "unsafe_sql"`, a `DataSourceError`).
Without `sqlglot` it raises an `ImportError` that names the install command.

The former check was `query.startswith("SELECT")`: it refused a valid `WITH` query and let
`SELECT 1; DROP TABLE x` through on drivers that accept several statements.

### Read-only sessions

`SQLSafety(read_only=True)` is applied to every connection the source opens (a connection
string in a configuration, a URL given to `AsyncSQLAlchemySource`, an engine you pass with
`safety=`):

| Database | Setting |
|---|---|
| SQLite | `PRAGMA query_only = ON` |
| PostgreSQL | `SET default_transaction_read_only = on` |
| MySQL / MariaDB | `SET SESSION TRANSACTION READ ONLY` |

A connection object you pass in yourself is left untouched unless you give `safety=`.

### Timeouts and preview

| Database | Statement time limit |
|---|---|
| SQLite | `busy_timeout` plus a progress handler that interrupts the statement |
| PostgreSQL | `statement_timeout` |
| MySQL / MariaDB | `max_execution_time` (`max_statement_time` on MariaDB) |

`statement_timeout_ms` is a whole number of milliseconds, at least 1 (a fraction is rounded up,
so it never becomes 0, which means "no limit").

`preview(limit=None)` returns the first rows only, capped by `preview_limit` (default 100).

On async SQLite engines (`aiosqlite`) the session is read-only and `busy_timeout` applies, but
the statement time limit is not enforced: a warning is logged. Use PostgreSQL or MySQL, or a
sync SQLite source, when you need a hard limit.

The SQLite time limit counts only the time the statement runs, per thread, so a slow consumer
between two fetches does not use up the budget.

### Configuration

All settings live in `DataSourceConfig.options` (or `options:` in the YAML/JSON configuration
read by `ConfigEngine`):

```python
from whoosh_modern.data_sources.config import DataSourceConfig

source = DataSourceConfig(
    type="sql",
    connection="sqlite:///shop.db",
    query="SELECT * FROM products",
    options={
        "read_only": True,            # default
        # "statement_timeout_ms": 30000,  # opt-in, e.g. 30000; default: no limit
        "busy_timeout_ms": 5000,      # SQLite only
        "preview_limit": 100,
        "allow_free_query": True,     # required for a free query; default None: refused
    },
).create()
```

### Free queries need an explicit opt-in

A free `query` is the riskiest input. `allow_free_query` sets the policy:

- `None` (default): refused with `DataSourceSecurityError`, like `False`, with a message asking for
  `allow_free_query=True`.
- `True`: allowed, and validated (requires `sqlglot`).
- `False`: refused with `DataSourceSecurityError` (`code = "security_violation"`). This is the
  setting for Studio and API paths, where only administrators may enable free queries.

Since 8.0 the default is refusal. The table mode below (SQL
generated from a table and columns) is the normal path.

## SQL table mode

> **Modules:** `whoosh_modern.data_sources.sql_table`, `sql_introspection`, `secrets`
> (extra `sql`: `pip install "whoosh-ng[sql]"`)

`SQLTableSource` reads one table without any SQL text from the user. Statements are built with
SQLAlchemy `select()` on the reflected table: names are quoted by the dialect, values are bound
parameters, and table, schema and column names must also match `[A-Za-z_][A-Za-z0-9_]*`
(anything else, such as `a; DROP TABLE x`, is refused before any connection). Sessions are
read-only and use the same statement timeout as the query mode.

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.sql_table import SQLTableSource

source = SQLTableSource(
    "postgresql://app:${env:DB_PASSWORD}@db/shop",
    table="articles",
    schema="public",                  # optional
    columns=["id", "title", "updated_at"],  # optional subset; must include the key
    incremental_field="updated_at",   # optional
    batch_size=1000,
)
for doc in source.scan_from(store=FileCheckpointStore(".checkpoints")):
    ...
```

The same source through the registry: `DataSourceConfig(type="sql_table", connection=url,
id_field=..., incremental_field=..., options={"table": "articles", "schema": ..., "columns":
[...], "batch_size": 500, "statement_timeout_ms": 30000}).create()`.

### Keyset pagination and the key

A full scan never uses `OFFSET`. Each page is `WHERE key > last ORDER BY key LIMIT n`, so the
cost of a page stays flat on large tables. The key is, in order: `id_field` (it must be the
primary key or a non-null unique column), `key_columns`, the primary key (a composite key is
fine), or the first unique key without null. A table with none of them is refused with
`NoUsableKeyError` (`code = "no_usable_key"`); add a key, or give
`key_columns=["client", "article"]`. These columns are checked on the whole table before the first
page, and refused if a value is empty or repeated. `sample(limit)` reads a few rows without a key.

`scan_from(checkpoint=None, store=None, key=None, save_every=1000)` resumes after a
`Checkpoint` (the key of the last finished row). With a store, progress is saved every
`save_every` rows and when the scan ends or is closed, so an interrupted scan restarts where
it stopped (at-least-once: the row being handled is delivered again). A checkpoint written for
another table or key is refused.

`iter_changes(since)` orders by `(incremental_field, key)`: rows that share the last value of
the previous run are neither lost nor repeated. Rows whose incremental value is `NULL` are not
returned (use a full scan); deletions are not detected. `since` is `None`, a scalar, a
`(value, key)` tuple or a `Checkpoint`; `source.checkpoint` holds the position to pass next
time. Values are compared as the database stores them, so SQLite dates kept as text work.

`get(id)` needs a single-column key; `document_count()`, `discover_schema()` (Whoosh types from
the column types), `validate()` and `health_check()` are available as for other sources.

### Discovering tables and columns

`sql_introspection` asks the database catalog through `sqlalchemy.inspect`, on SQLite,
PostgreSQL and MySQL alike:

```python
from sqlalchemy import create_engine
from whoosh_modern.data_sources.sql_introspection import describe_table, list_tables

engine = create_engine("sqlite:///shop.db")
list_tables(engine)                       # ('articles', 'tags')  (views excluded)
info = describe_table(engine, "articles")
info.primary_key                          # ('id',)
info.columns[1]                           # ColumnInfo(name='slug', type='VARCHAR(40)', nullable=False, ...)
info.unique_keys, info.single_column_keys()
```

`list_schemas`, `list_tables(bind, schema=None)` and `describe_table(bind, table, schema=None)`
return frozen dataclasses (`TableInfo`, `ColumnInfo`, `UniqueKey`); `alist_tables`,
`alist_schemas` and `adescribe_table` do the same on an `AsyncEngine`.

### Secret references

whoosh-NG never stores a secret. A connection string can hold a reference instead, resolved
only when the first connection opens:

| Form | Meaning |
|---|---|
| `env:DB_URL` (whole value) | the environment variable `DB_URL` |
| `keyring:whoosh/db` (whole value) | the keyring entry service `whoosh`, user `db` |
| `postgresql://u:${env:DB_PASSWORD}@db/app` | inline, percent-encoded into the URL |

`keyring` is optional (`pip install "whoosh-ng[keyring]"`); without it a `keyring:` reference
raises `ConnectorUnavailable` naming the extra. A missing variable or entry raises
`SecretResolutionError` (`code = "secret_unresolved"`) that names the reference, never a
value. `repr()`, `metadata()`, `name` and error messages show the reference or the redacted
URL (`user:***@host`), never the password. `SecretRef("env:VAR").resolve()` and
`resolve_secrets(text)` are available for your own code.

Table mode is tested on SQLite; PostgreSQL has an opt-in test (`WHOOSH_NG_POSTGRES_URL` plus a
sync driver) and MySQL is not tested in CI.

## Schema discovery report

`whoosh_modern.discovery.analyze()` reads a bounded sample of any iterable of dicts or any data
source and returns a `SchemaReport`, before you map anything to an index.

```python
from whoosh_modern.discovery import analyze

report = analyze(source, sample_size=500)   # default: 1000 rows
report.id_candidates                        # ("id", "sku", "ext_id")
report.field("price").normalized_type       # "float"
report.to_dict()                            # JSON-serializable; SchemaReport.from_dict() reads it back
```

Each `FieldReport` holds the declared `source_type`, a `normalized_type` from a closed vocabulary
(`string`, `int`, `float`, `bool`, `date`, `datetime`, `json`, `binary`, `null`, `mixed`), the
nullability and null rate, the distinct count (a lower bound when `distinct_bounded` is set),
a few truncated examples (binary values are redacted), candidate roles (`id`, `text`, `numeric`,
`metadata`, `date`) and a suggested Whoosh field type. ISO 8601 strings count as `date` or
`datetime`.

Every attribute carries a provenance in `FieldReport.provenance`:

| Provenance | Meaning | Example |
|---|---|---|
| `guaranteed` | declared by the source | SQL column type, `NOT NULL`, primary or unique key |
| `estimated` | computed on the sample | null rate, a field unique in the sample |
| `inferred` | heuristic | a name ending with `id` |

With a `SQLTableSource` the declared columns and keys are merged in as `guaranteed`, even for an
empty table. With plain dicts nothing is guaranteed. `id_candidates` lists guaranteed keys first,
then fields unique without nulls in the sample, then name-only guesses. The sample size defaults
to the source's `discovery_sample_size` option when it has one; it does not change
`DataSourceConfig.sample_size`.

`key_candidates` answers another question: which fields, together, identify a row. It holds the
keys the source declares (`is_declared_key(...)`), else the smallest groups, of three fields at
most, unique in the sample: `(("order", "line"),)`. `check_key(rows, columns)` counts the rows
whose identifier is empty or repeated.

## Datasets and field mapping

`whoosh_modern.datasets` turns a discovery report into a stored, reusable definition: a `Dataset`
holds a source reference, an id field, a `MappingSpec` and index parameters. Everything is plain
JSON data (no callables, no Whoosh instances).

```python
from whoosh_modern.datasets import Dataset, FileDatasetStore, MappingSpec, SourceRef
from whoosh_modern.discovery import analyze

mapping = MappingSpec.from_report(analyze(rows))  # proposal to review
ds = Dataset(
    name="books",
    source_ref=SourceRef("csv", {"path": "books.csv"}),
    id_field="isbn",
    mapping=mapping,
)
assert ds.validate() == []          # list of DatasetIssue, empty when usable
schema = ds.build_schema()
saved = FileDatasetStore("datasets").save(ds)   # version 1
```

Each `FieldMapping` has `source`, `target` (rename), `role` (`id`, `text`, `keyword`, `numeric`,
`date`, `boolean`, `metadata`, `stored`, `vector`, `exclude`), `convert` (a name from
`COERCIONS`; unknown names are refused), `on_error`, `required`, an optional `analyzer` name and
JSON `options`. `MappingSpec.compile()` returns the `FieldSpec` contract per target field.
An identifier may join several fields: `MappingSpec.from_report(report, report.key_candidates[0])`
adds a field `id` with `parts=("order", "line")`, whose value is `1001|2`. Other concatenations and
extraction are not supported; the `vector` role only records `dimension`
and `model` and creates no index field.

A dataset never holds a secret: connector options may only contain `env:` / `keyring:`
references. An inline password, a URL with credentials or a `password=...` string raises
`DatasetError`. `validate()` reports an unknown connector, a missing or non-`id` id field,
duplicate targets and similar issues before anything is created.

`FileDatasetStore` writes one `<name>.json` per dataset, atomically. `save()` stores
`version + 1`; saving from a stale version raises `DatasetConflictError`, so reload and retry.

### From a source to a dataset

Connectors are strict by default: a CSV file is UTF-8 and comma separated unless told otherwise.
`whoosh_modern.datasets.propose` holds the settings that read most real files, and proposes a
mapping. Search Studio uses it, and it works without Studio:

```python
from whoosh_modern.datasets.propose import file_ref, preview_source, propose_dataset

dataset = propose_dataset("orders", file_ref("orders.csv"))  # a Dataset, to review then index
found = preview_source(file_ref("orders.csv"))               # report, rows and mapping
```

| Function | Result |
|---|---|
| `file_ref(path, **settings)` | Separator, encoding, decimal comma and types detected; a wrong value does not reject its row |
| `table_ref(connection, table, schema)` | One minute at most per page of rows |
| `api_ref(api, path, **settings)` | A path that cannot leave the URL of the API |
| `preview_source(ref)` | 1,000 rows, their fields and a mapping with an identifier |
| `set_role(field, role, kind)` | The same field for another use, with its conversion |
| `keep_choices(proposed, kept)` | The choices of a dataset applied to a newer source |

`encoding="auto"` also works on the CSV and JSON connectors alone: UTF-8, UTF-16, else Windows-1252.

## Synchronization

`whoosh_modern.sync` runs a dataset's source into its index and keeps the history. A `SyncManager`
needs a `DatasetStore`, the index (or a callable returning it for a dataset), a `JobStore`
(`FileJobStore`, JSON files) and a `CheckpointStore` (`FileCheckpointStore`).

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.sync import FileJobStore, SyncManager

manager = SyncManager(
    FileDatasetStore("datasets"), index, FileJobStore("sync"), FileCheckpointStore("checkpoints")
)
run = manager.run("books", "full")          # or "incremental" (default)
run.status, run.counters                    # succeeded / partial / failed, read/created/updated/deleted/errors/unreadable
manager.history("books")                    # latest runs, newest first
manager.delete_dataset("books")             # definition, job, history, checkpoint; not the index
```

- **Modes.** `full` reads every row and upserts it. `incremental` reads what changed since the
  saved checkpoint, through the source's `iter_changes(since)` (for example `sql_table` with an
  `incremental_field`) or `iter_change_events(since)`; a source with neither is refused with a
  clear error, use `full`. So is a source that has an empty `incremental_field` (a CSV or
  `sql_table` dataset without one): the run is recorded as `failed` instead of an empty success.
- **An absence is not a deletion.** Documents missing from the source are never removed. Only
  explicit delete events (a source `Change` of kind `delete`, such as a soft-deleted row) delete.
- **Idempotence and delivery.** Writes go through `BatchIndexWriter.apply_changes`, so replaying
  the same rows is harmless. The checkpoint is saved only after the commit succeeded
  (at-least-once): a failed run leaves it untouched. A successful `full` run clears it, so the
  next incremental run starts from the beginning of the changes.
- **Mapping.** Rows go through the dataset `MappingSpec` (renames, `COERCIONS`, `on_error`). A
  rejected row counts as an error and the run ends `partial`; a source or commit failure ends
  `failed`. Error samples are bounded (10) and redacted: secrets (`env:` / `keyring:`) are
  resolved only when the source is built and masked in every stored message.
- **One run at a time per dataset.** A concurrent `run()` raises `SyncError`.
- **Scheduling.** `manager.schedule("books", 3600, "incremental")` stores a `SyncJob`;
  `manager.due()` lists the jobs due and `manager.run_due()` runs them (trigger `scheduled`).
  The manager starts no thread: call `run_due()` from cron, APScheduler or a simple loop.

## See also

- [CSV source](./csv-source.md) — options, types and checkpoints
- [Async SQLAlchemy source](./data-sources-async.md) — async database source
- [Provider Integration](./provider-integration.md) — pipeline guide for all providers
- [Configuration Engine](./configuration-engine.md) — configuration layer
- [Data Sources](../examples/data-sources.md) — examples for every source
