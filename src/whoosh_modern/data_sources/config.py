"""DataSource configuration DSL and factory.

Author: dorel14
Version: 3.2.0
"""

from dataclasses import dataclass, field, fields
from typing import Any, Literal

from whoosh_modern.data_sources.registry import get_registry
from whoosh_modern.data_sources.secrets import redact


@dataclass(repr=False)
class DataSourceConfig:
    """Declarative configuration for a DataSource.

    Provides a simple dataclass-based DSL for describing a data source
    and creating the appropriate DataSource implementation via
    :meth:`create`.

    Example:
        config = DataSourceConfig(
            type="csv",
            path="data/articles.csv",
            delimiter=",",
        )
        source = config.create()

    Args:
        type: The data source type (``"sql"``, ``"rest"``, ``"csv"``,
            ``"json"``, ``"graphql"``, ``"pydantic"``, ``"pandas"``,
            ``"polars"``, ``"parquet"``, ``"peewee"``, ``"sqlalchemy"``, ``"sql_table"``,
            ``"sqlalchemy_async"``, ``"tortoise"``, ``"iterable"`` or ``"async_iterable"``).
        path: Filesystem path (used by CSV, JSON, Parquet).
        url: Endpoint URL (used by REST, GraphQL).
        query: SQL query string (used by SQL, SQLAlchemy). ``sql_table`` takes
            ``options["table"]`` instead.
        connection: Database connection or engine (used by SQL,
            SQLAlchemy, Peewee). For ``sql`` a string is opened: ``sqlite:///file``
            or a ``.db``/``.sqlite`` path with :mod:`sqlite3`, any other URL
            with SQLAlchemy.
        models: List of Pydantic model instances (used by Pydantic).
        model: A Pydantic model class or Peewee/Tortoise model class.
        dataframe: A pandas or Polars DataFrame.
        delimiter: CSV delimiter (used by CSV).
        encoding: File encoding (used by CSV, JSON).
        document_path: Dotted path to documents in API/JSON response.
        incremental_field: Optional field for incremental syncs.
        id_field: Optional unique identifier field.
        method: HTTP method (used by REST).
        headers: HTTP headers (used by REST, GraphQL).
        auth: Authentication config (used by REST, GraphQL).
        pagination: Pagination strategy (used by REST).
        page_size: Items per page (used by REST).
        timeout: Request timeout in seconds (used by REST, GraphQL).
        sample_size: Rows to sample during schema discovery.
        engine: Parquet read engine (``"auto"``, ``"fastparquet"``,
            ``"pyarrow"``).
        factory: Callable returning the rows (used by iterable,
            async_iterable; set from code, not from a config file).
        changes_factory: Callable returning the rows changed since a value
            (used by iterable, async_iterable).
        row_mapper: Callable turning a row into a document, or None to skip
            it (used by iterable, async_iterable).
        options: Free-form parameters for third-party connectors
            (``whoosh_ng.connectors``); built-in types ignore it.
    """

    type: str
    path: str | None = None
    url: str | None = None
    query: str | None = None
    connection: Any = None
    models: list[Any] = field(default_factory=list)
    model: Any = None
    dataframe: Any = None
    delimiter: str = ","
    encoding: str = "utf-8"
    document_path: str | None = None
    incremental_field: str | None = None
    id_field: str | None = None
    method: str = "GET"
    headers: dict[str, str] | None = None
    auth: Any | None = None
    pagination: str | None = None
    page_size: int = 100
    timeout: int = 30
    sample_size: int = 5
    engine: Literal["auto", "fastparquet", "pyarrow"] = "auto"
    factory: Any = None
    changes_factory: Any = None
    row_mapper: Any = None
    options: dict[str, Any] = field(default_factory=dict)

    def __repr__(self) -> str:
        """Return a representation that hides secrets.

        Connection strings, ``auth``, ``headers`` and URLs are masked with
        :func:`~whoosh_modern.data_sources.secrets.redact`; non-string
        connections and bulky values (models, dataframes, callables) are
        shown by type only.

        Returns:
            A ``DataSourceConfig(...)`` string with only the set fields.
        """
        opaque = ("dataframe", "factory", "changes_factory", "row_mapper", "model")
        parts: list[str] = []
        for f in fields(self):
            value = getattr(self, f.name)
            if value is None or value == f.default or value in ([], {}):
                continue
            if f.name in opaque or (f.name == "connection" and not isinstance(value, str)):
                shown: Any = f"<{type(value).__name__}>"
            elif f.name == "models":
                shown = f"<{len(value)} models>"
            elif f.name == "query":
                shown = redact(str(value)[:50])
            elif f.name == "auth" and not isinstance(value, dict):
                shown = "***"
            else:
                shown = redact(value)
            parts.append(f"{f.name}={shown!r}")
        return f"DataSourceConfig({', '.join(parts)})"

    def create(self) -> Any:
        """Create a DataSource instance from this configuration.

        The type is looked up in the connector registry
        (:func:`~whoosh_modern.data_sources.registry.get_registry`), which
        knows every built-in type and the third-party connectors published
        in the ``whoosh_ng.connectors`` entry-point group.

        Returns:
            A DataSource instance.

        Raises:
            ConnectorNotFound: If the type is unknown.
            ConnectorConfigError: If a required parameter is missing.
            ConnectorUnavailable: If an optional dependency is missing.
            All three subclass :class:`ValueError`, as before.
        """
        return get_registry().create(self)
