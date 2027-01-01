"""Registry of data source connectors, with lazy loading and third-party discovery.

A *connector* is a kind of data source (``csv``, ``sql``...) described by a
:class:`ConnectorInfo`: id, display name, parameters, capabilities, the pip
extra it needs and its limitations. The :class:`ConnectorRegistry` is
pre-filled with every built-in source type and builds sources from a
:class:`~whoosh_modern.data_sources.config.DataSourceConfig`; both
``DataSourceConfig.create()`` and ``DataSourceEngine`` go through it.

Nothing here imports a source class or an optional dependency at import
time: a connector names its factory by dotted path (``"module:function"``)
and the path is resolved on first use.

Third-party packages publish connectors in the ``whoosh_ng.connectors``
entry-point group (separate from ``whoosh_ng.plugins``). The group is read
once, lazily; a broken entry point is logged and skipped.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import importlib
import importlib.metadata
import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from whoosh_modern.data_sources.capabilities import Capability
from whoosh_modern.data_sources.errors import (
    ConnectorConfigError,
    ConnectorNotFound,
    ConnectorUnavailable,
)

__all__ = [
    "ENTRY_POINT_GROUP",
    "ConnectorInfo",
    "ConnectorRegistry",
    "ParamSpec",
    "get_registry",
]

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "whoosh_ng.connectors"

Factory = Callable[[Any], Any]
_B = "whoosh_modern.data_sources._builders:"


@dataclass(frozen=True)
class ParamSpec:
    """One configuration parameter of a connector.

    Attributes:
        name: Parameter name: a ``DataSourceConfig`` field or a key of
            ``DataSourceConfig.options``.
        required: Whether the connector cannot be built without it.
        description: One-line help text.
    """

    name: str
    required: bool = False
    description: str = ""


@dataclass(frozen=True)
class ConnectorInfo:
    """Metadata describing a connector.

    Attributes:
        id: Type string used in ``DataSourceConfig(type=...)``.
        display_name: Name shown to users.
        factory: ``callable(config) -> source``, or a ``"module:function"``
            path resolved on first use.
        description: One-line description.
        category: ``"file"``, ``"database"``, ``"api"``, ``"memory"`` or
            ``"orm"`` (free text for third parties).
        class_path: ``"module:Class"`` of the source, for documentation.
        params: Declared parameters.
        capabilities: What the connector's sources can do.
        extra: pip extra to install (``pip install whoosh-ng[extra]``).
        requires: pip packages needed when there is no extra.
        limitations: Known limits, one sentence each.
        builtin: ``True`` for connectors shipped with whoosh-ng.
        suffixes: File name endings the connector reads (``".csv"``), for
            connectors whose ``path`` parameter is a file.
    """

    id: str
    display_name: str
    factory: Factory | str
    description: str = ""
    category: str = "other"
    class_path: str = ""
    params: tuple[ParamSpec, ...] = ()
    capabilities: frozenset[Capability] = frozenset()
    extra: str | None = None
    requires: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    builtin: bool = False
    suffixes: tuple[str, ...] = ()

    @property
    def required_params(self) -> tuple[str, ...]:
        """Names of the required parameters."""
        return tuple(p.name for p in self.params if p.required)

    def install_hint(self) -> str:
        """Return what to install for this connector, or an empty string."""
        if self.extra:
            return f"pip install 'whoosh-ng[{self.extra}]'"
        if self.requires:
            return "pip install " + " ".join(self.requires)
        return ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable description (no factory)."""
        return {
            "id": self.id,
            "display_name": self.display_name,
            "description": self.description,
            "category": self.category,
            "class_path": self.class_path,
            "params": [
                {"name": p.name, "required": p.required, "description": p.description}
                for p in self.params
            ],
            "capabilities": sorted(c.value for c in self.capabilities),
            "extra": self.extra,
            "requires": list(self.requires),
            "limitations": list(self.limitations),
            "builtin": self.builtin,
            "suffixes": list(self.suffixes),
        }


def _caps(*names: str) -> frozenset[Capability]:
    return frozenset(Capability(n) for n in names)


_FILE = ("schema", "scan", "stream_batches", "count", "health_check")
_MEM = (*_FILE, "incremental")


def _builtins() -> list[ConnectorInfo]:
    def info(
        cid: str,
        name: str,
        cls: str,
        cat: str,
        params: tuple[ParamSpec, ...],
        caps: Any,
        desc: str,
        **kw: Any,
    ) -> ConnectorInfo:
        return ConnectorInfo(
            id=cid,
            display_name=name,
            factory=_B + f"build_{cid}",
            description=desc,
            category=cat,
            class_path=f"whoosh_modern.data_sources.{cls}",
            params=params,
            capabilities=_caps(*caps),
            builtin=True,
            **kw,
        )

    p = ParamSpec
    inc = (
        p("incremental_field", description="Field used for incremental syncs"),
        p("id_field", description="Unique identifier field"),
    )
    csv_params = (
        p("path", True, "CSV file"),
        p("delimiter", description="Column delimiter, or auto to detect , ; tab |"),
        p("encoding"),
        *inc,
        p("sample_size"),
        p("has_header", description="First row holds column names (default true)"),
        p("quotechar", description="Quote character"),
        p("escapechar", description="Escape character"),
        p("null_values", description="Strings read as null"),
        p("date_format", description="strptime format of dates (default ISO 8601)"),
        p("on_bad_line", description="error, skip or report invalid rows"),
        p("on_bad_value", description="reject the row of a value of the wrong type, or keep it"),
        p("decimal_separator", description="Decimal mark: . , or auto"),
        p("infer_types", description="Detect and convert bool/int/float/date columns"),
        p("type_tolerance", description="Share of odd values a typed column may hold (default 0)"),
        p("discovery_sample_size", description="Rows sampled to discover types"),
    )
    return [
        info(
            "csv",
            "CSV file",
            "fast_csv:FastCSVSource",
            "file",
            csv_params,
            (*_FILE, "incremental", "get_by_id", "checkpoint", "validate"),
            "Delimited text file read with csv.reader.",
            suffixes=(".csv", ".txt"),
        ),
        info(
            "tsv",
            "TSV file",
            "fast_csv:FastCSVSource",
            "file",
            csv_params,
            (*_FILE, "incremental", "get_by_id", "checkpoint", "validate"),
            "Tab-separated text file read like a CSV file with delimiter tab.",
            suffixes=(".tsv", ".tab"),
        ),
        info(
            "json",
            "JSON / JSON Lines file",
            "json:JSONSource",
            "file",
            (p("path", True, "JSON or JSONL file"), p("document_path"), p("encoding"), *inc),
            (*_FILE, "get_by_id", "validate"),
            "JSON array, object or JSON Lines file.",
            suffixes=(".json", ".jsonl", ".ndjson"),
            limitations=("No incremental reads: the file is read in full.",),
        ),
        info(
            "sql",
            "SQL database (DB-API)",
            "sql:SQLSource",
            "database",
            (
                p("connection", True, "DB-API connection, sqlite path or URL"),
                p("query", True, "SELECT statement"),
                *inc,
            ),
            (*_FILE, "incremental", "change_events", "get_by_id", "validate", "close", "async"),
            "Rows of a SELECT query through a DB-API connection.",
            limitations=("Free-form query: only run trusted SELECT statements.",),
        ),
        info(
            "sqlalchemy",
            "SQLAlchemy engine",
            "sqlalchemy_ds:SQLAlchemySource",
            "database",
            (p("connection", True, "SQLAlchemy engine"), p("query", description="SELECT"), *inc),
            (
                "schema",
                "scan",
                "stream_batches",
                "count",
                "health_check",
                "incremental",
                "change_events",
                "async",
            ),
            "Rows of a query through a synchronous SQLAlchemy engine.",
            extra="models",
        ),
        info(
            "sql_table",
            "SQL table (table mode)",
            "sql_table:SQLTableSource",
            "database",
            (
                p(
                    "connection",
                    True,
                    "SQLAlchemy URL or engine; env:VAR / ${keyring:svc/user} refs",
                ),
                p("table", True, "Table name (in options)"),
                p("schema", description="Schema name (in options)"),
                p("columns", description="Columns to read (in options); default all"),
                p("key_columns", description="Columns identifying a row, if no key (in options)"),
                p("batch_size", description="Rows per page (in options)"),
                p("statement_timeout_ms", description="Statement time limit (in options)"),
                *inc,
            ),
            (*_FILE, "incremental", "get_by_id", "checkpoint", "validate", "close"),
            "Rows of one table, scanned with keyset pagination from generated SQL.",
            extra="sql",
            limitations=(
                "Needs a key: declared by the table, or given as key_columns.",
                "Incremental reads skip rows whose incremental field is NULL.",
            ),
        ),
        info(
            "sqlalchemy_async",
            "SQLAlchemy async engine",
            "sqlalchemy_async_ds:AsyncSQLAlchemySource",
            "database",
            (p("connection", True, "AsyncEngine or URL"), p("query", description="SELECT"), *inc),
            ("schema", "scan", "stream_batches", "incremental", "close", "async"),
            "Rows of a query through an async SQLAlchemy engine (asyncpg, aiosqlite...).",
            extra="sqlalchemy-async",
            limitations=("Async only: wrap it with SyncSourceAdapter for sync pipelines.",),
        ),
        info(
            "rest",
            "REST API",
            "rest:RESTSource",
            "api",
            (
                p("url", True, "Endpoint URL"),
                p("params", description="Query parameters (in options)"),
                p("headers"),
                p("auth", description="type bearer, basic or api_key, and its values"),
                p("pagination", description="page, offset, cursor or next"),
                p("page_size"),
                p("document_path", description="Dotted path of the list; found by default"),
                p("timeout"),
                p("flatten", description="Nested objects as parent.child fields (in options)"),
                p("max_pages", description="Stop after this many pages (in options)"),
                *(
                    p(name, description="Name used by the API (in options)")
                    for name in (
                        "page_param",
                        "size_param",
                        "offset_param",
                        "limit_param",
                        "cursor_param",
                        "cursor_path",
                        "next_path",
                        "first_page",
                    )
                ),
            ),
            (*_FILE, "async", "validate"),
            "Paginated JSON REST endpoint, read with GET requests on one server only.",
            limitations=("No incremental reads: the API is read in full.",),
        ),
        info(
            "graphql",
            "GraphQL API",
            "graphql:GraphQLSource",
            "api",
            (
                p("url", True, "Endpoint URL"),
                p("query", True, "GraphQL query"),
                p("document_path"),
                p("headers"),
                p("auth"),
                p("timeout"),
            ),
            (*_MEM,),
            "Documents from a GraphQL query.",
        ),
        info(
            "parquet",
            "Parquet file",
            "parquet_ds:ParquetSource",
            "file",
            (p("path", True, "Parquet file"), p("engine"), *inc),
            (*_MEM,),
            "Parquet file read with pyarrow, pandas or polars.",
            suffixes=(".parquet",),
            requires=("pyarrow",),
        ),
        info(
            "pandas",
            "pandas DataFrame",
            "pandas_ds:PandasSource",
            "memory",
            (p("dataframe", True, "pandas DataFrame"), *inc),
            (*_MEM, "get_by_id"),
            "In-memory pandas DataFrame.",
            requires=("pandas",),
            limitations=("Built from code: the DataFrame cannot come from a config file.",),
        ),
        info(
            "polars",
            "Polars DataFrame",
            "polars_ds:PolarsSource",
            "memory",
            (p("dataframe", True, "Polars DataFrame"), *inc),
            (*_MEM, "get_by_id"),
            "In-memory Polars DataFrame.",
            requires=("polars",),
            limitations=("Built from code: the DataFrame cannot come from a config file.",),
        ),
        info(
            "pydantic",
            "Pydantic models",
            "pydantic:PydanticSource",
            "memory",
            (p("models", True, "List of model instances"), p("model"), *inc),
            (*_MEM, "get_by_id"),
            "In-memory Pydantic model instances.",
            extra="models",
            limitations=("Built from code: the models cannot come from a config file.",),
        ),
        info(
            "peewee",
            "Peewee ORM",
            "peewee_ds:PeeweeSource",
            "orm",
            (
                p("model", description="Peewee model (or give query)"),
                p("query"),
                p("connection", description="Peewee database"),
                *inc,
            ),
            ("schema", "scan", "count", "health_check", "incremental"),
            "Rows of a Peewee model or query.",
            requires=("peewee",),
        ),
        info(
            "tortoise",
            "Tortoise ORM",
            "tortoise_ds:TortoiseSource",
            "orm",
            (p("model", True, "Tortoise model"), *inc),
            ("schema", "scan", "count", "health_check", "incremental"),
            "Rows of a Tortoise ORM model.",
            requires=("tortoise-orm",),
        ),
        info(
            "iterable",
            "Python iterable",
            "iterable:IterableSource",
            "memory",
            (
                p("factory", True, "Callable returning the rows"),
                p("changes_factory"),
                p("row_mapper"),
                *inc,
            ),
            ("schema", "scan", "stream_batches", "get_by_id", "health_check", "incremental"),
            "Rows produced by an application callable.",
            limitations=(
                "incremental needs changes_factory.",
                "Built from code: the callable cannot come from a config file.",
            ),
        ),
        info(
            "async_iterable",
            "Python async iterable",
            "iterable:AsyncIterableSource",
            "memory",
            (
                p("factory", True, "Callable returning an async iterable"),
                p("changes_factory"),
                p("row_mapper"),
                *inc,
            ),
            ("schema", "scan", "stream_batches", "incremental", "async"),
            "Rows produced by an async application callable.",
            limitations=("Built from code: the callable cannot come from a config file.",),
        ),
    ]


def _resolve(path: str) -> Factory:
    """Import a ``"module:attribute"`` path."""
    module, _, attr = path.partition(":")
    return getattr(importlib.import_module(module), attr)  # type: ignore[no-any-return]


class ConnectorRegistry:
    """Registry of :class:`ConnectorInfo`, keyed by lowercase id.

    A new registry holds the built-in connectors. Third-party connectors are
    added with :meth:`register` or discovered from the
    ``whoosh_ng.connectors`` entry points on first lookup.

    Example:
        >>> registry = ConnectorRegistry()
        >>> registry.get("csv").display_name
        'CSV file'
    """

    def __init__(self, *, entry_points: bool = True) -> None:
        """Create a registry holding the built-in connectors.

        Args:
            entry_points: Discover third-party connectors from the
                ``whoosh_ng.connectors`` group on first use.
        """
        self._infos: dict[str, ConnectorInfo] = {}
        self._lock = threading.RLock()
        self._discover = entry_points
        for info in _builtins():
            self._infos[info.id] = info

    def register(self, info: ConnectorInfo, *, replace: bool = False) -> None:
        """Add a connector.

        Args:
            info: The connector description.
            replace: Allow replacing an existing connector (never a
                built-in one through entry points).

        Raises:
            ConnectorConfigError: If the id is empty or already taken.
        """
        key = info.id.strip().lower()
        if not key:
            raise ConnectorConfigError("Connector id must not be empty")
        with self._lock:
            if key in self._infos and not replace:
                raise ConnectorConfigError(f"Connector {key!r} is already registered", source=key)
            self._infos[key] = info

    def load_entry_points(self) -> None:
        """Read the ``whoosh_ng.connectors`` entry points (once).

        A broken entry point is logged and skipped. A third-party id that
        collides with an existing connector is ignored with a warning.
        """
        with self._lock:
            if not self._discover:
                return
            self._discover = False
            try:
                eps = list(importlib.metadata.entry_points(group=ENTRY_POINT_GROUP))
            except Exception:
                logger.warning("Cannot read %s entry points", ENTRY_POINT_GROUP, exc_info=True)
                return
            for ep in eps:
                try:
                    for info in self._as_infos(ep.load()):
                        self._add_third_party(info, ep.name)
                except Exception as exc:
                    logger.warning("Skipping connector entry point %r: %s", ep.name, exc)

    @staticmethod
    def _as_infos(obj: Any) -> list[ConnectorInfo]:
        if callable(obj) and not isinstance(obj, ConnectorInfo):
            obj = obj()
        items = [obj] if isinstance(obj, ConnectorInfo) else list(obj)
        if not items or not all(isinstance(i, ConnectorInfo) for i in items):
            raise TypeError("must be a ConnectorInfo or a callable/iterable returning them")
        return items

    def _add_third_party(self, info: ConnectorInfo, ep_name: str) -> None:
        key = info.id.strip().lower()
        if key in self._infos:
            logger.warning("Connector %r from entry point %r ignored: id taken", key, ep_name)
            return
        self._infos[key] = info

    def get(self, connector_id: str) -> ConnectorInfo:
        """Return the metadata of a connector.

        Args:
            connector_id: Connector id (case-insensitive).

        Returns:
            Its :class:`ConnectorInfo`.

        Raises:
            ConnectorNotFound: If no connector has this id.
        """
        key = str(connector_id).strip().lower()
        info = self._infos.get(key)
        if info is None:
            self.load_entry_points()
            info = self._infos.get(key)
        if info is None:
            available = tuple(self.ids())
            raise ConnectorNotFound(
                f"Unsupported DataSource type: {key!r}. Supported types: {', '.join(available)}",
                connector_id=key,
                available=available,
            )
        return info

    def has(self, connector_id: str) -> bool:
        """Return whether a connector is registered under this id."""
        try:
            self.get(connector_id)
        except ConnectorNotFound:
            return False
        return True

    __contains__ = has

    def ids(self) -> list[str]:
        """Return every connector id, sorted (loads entry points)."""
        self.load_entry_points()
        return sorted(self._infos)

    def connectors(self, *, category: str | None = None) -> list[ConnectorInfo]:
        """List connectors sorted by id (loads entry points).

        Args:
            category: Keep only this category.

        Returns:
            The matching :class:`ConnectorInfo` objects.
        """
        self.load_entry_points()
        return [
            self._infos[k]
            for k in sorted(self._infos)
            if category is None or self._infos[k].category == category
        ]

    def for_file(self, name: str) -> ConnectorInfo | None:
        """Return the connector that reads files named like ``name``, if any.

        Args:
            name: File name or path; only its ending counts, in any case.
        """
        ending = name.lower()
        for info in self.connectors():
            if any(ending.endswith(suffix) for suffix in info.suffixes):
                return info
        return None

    def create(self, config: Any) -> Any:
        """Build a data source from a configuration.

        Args:
            config: A ``DataSourceConfig`` or any object with a ``type``
                attribute. Third-party factories receive it as is.

        Returns:
            The data source.

        Raises:
            ConnectorNotFound: If ``config.type`` is not registered.
            ConnectorConfigError: If a required parameter is missing.
            ConnectorUnavailable: If an optional dependency is missing.
        """
        info = self.get(config.type)
        try:
            factory = _resolve(info.factory) if isinstance(info.factory, str) else info.factory
            return factory(config)
        except ConnectorUnavailable as exc:
            hint = info.install_hint()
            if not hint or hint in str(exc):
                raise
            raise ConnectorUnavailable(
                f"{exc}: {hint}", source=info.id, extra=exc.extra or info.extra
            ) from exc
        except ImportError as exc:
            hint = info.install_hint()
            raise ConnectorUnavailable(
                f"Connector {info.id!r} needs an optional dependency ({exc})"
                + (f": {hint}" if hint else ""),
                source=info.id,
                extra=info.extra,
            ) from exc


_default: ConnectorRegistry | None = None
_default_lock = threading.Lock()


def get_registry() -> ConnectorRegistry:
    """Return the process-wide registry, created on first call."""
    global _default
    if _default is None:
        with _default_lock:
            if _default is None:
                _default = ConnectorRegistry()
    return _default


def connector_param_values(config: Any, params: Iterable[ParamSpec]) -> dict[str, Any]:
    """Collect the values of ``params`` from a config (helper for factories).

    Looks in ``config.options`` first, then in the config's own attributes;
    unset (``None``) values are left out.

    Args:
        config: A ``DataSourceConfig``.
        params: Parameters to read.

    Returns:
        A name-to-value dict for the parameters that have a value.

    Raises:
        ConnectorConfigError: If a required parameter has no value.
    """
    options = getattr(config, "options", None) or {}
    values: dict[str, Any] = {}
    for spec in params:
        value = options.get(spec.name, getattr(config, spec.name, None))
        if value is None:
            if spec.required:
                raise ConnectorConfigError(
                    f"{config.type} source requires a {spec.name!r} parameter",
                    source=config.type,
                    field=spec.name,
                )
            continue
        values[spec.name] = value
    return values
