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
