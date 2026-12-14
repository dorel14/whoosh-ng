"""DataSource configuration DSL and factory.

Author: dorel14
Version: 3.0.0
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.data_sources.graphql import GraphQLSource
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.data_sources.pydantic import PydanticSource
from whoosh_modern.data_sources.rest import RESTSource
from whoosh_modern.data_sources.sql import SQLSource


@dataclass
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
            ``"polars"``, ``"parquet"``, ``"peewee"``, ``"sqlalchemy"``, ``"sqlalchemy_async"``,
            ``"tortoise"``, ``"iterable"`` or ``"async_iterable"``).
        path: Filesystem path (used by CSV, JSON, Parquet).
        url: Endpoint URL (used by REST, GraphQL).
        query: SQL query string (used by SQL, SQLAlchemy).
        connection: Database connection or engine (used by SQL,
            SQLAlchemy, Peewee).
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

    def create(self) -> Any:
        """Create a DataSource instance from this configuration.

        Returns:
            A DataSource instance.

        Raises:
            ValueError: If the configuration is invalid or unsupported.
        """
        source_type = self.type.lower()

        if source_type == "sql":
            if self.connection is None:
                raise ValueError("SQLSource requires a 'connection' parameter")
            if not self.query:
                raise ValueError("SQLSource requires a 'query' parameter")
            return SQLSource(
                connection=self.connection,
                query=self.query,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
            )

        if source_type == "rest":
            if not self.url:
                raise ValueError("RESTSource requires a 'url' parameter")
            return RESTSource(
                url=self.url,
                method=self.method,
                headers=self.headers,
                auth=self.auth,
                pagination=self.pagination,
                page_size=self.page_size,
                document_path=self.document_path,
                incremental_field=self.incremental_field,
                timeout=self.timeout,
            )

        if source_type == "csv":
            if not self.path:
                raise ValueError("CSVSource requires a 'path' parameter")
            return FastCSVSource(
                path=self.path,
                delimiter=self.delimiter,
                encoding=self.encoding,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "json":
            if not self.path:
                raise ValueError("JSONSource requires a 'path' parameter")
            return JSONSource(
                path=self.path,
                document_path=self.document_path,
                encoding=self.encoding,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "graphql":
            if not self.url:
                raise ValueError("GraphQLSource requires a 'url' parameter")
            if not self.query:
                raise ValueError("GraphQLSource requires a 'query' parameter")
            return GraphQLSource(
                url=self.url,
                query=self.query,
                document_path=self.document_path,
                headers=self.headers,
                auth=self.auth,
                timeout=self.timeout,
                sample_size=self.sample_size,
            )

        if source_type == "pydantic":
            if not self.models:
                raise ValueError("PydanticSource requires a 'models' list")
            return PydanticSource(
                models=self.models,
                model=self.model,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "sqlalchemy":
            if self.connection is None:
                raise ValueError("SQLAlchemySource requires an 'engine' parameter")
            try:
                from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
            except ImportError as e:
                raise ValueError("SQLAlchemySource requires sqlalchemy to be installed") from e
            return SQLAlchemySource(
                engine=self.connection,
                query=self.query or "",
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type in ("iterable", "async_iterable"):
            if self.factory is None:
                raise ValueError(f"{source_type} source requires a 'factory' callable")
            from whoosh_modern.data_sources.iterable import AsyncIterableSource, IterableSource

            source_class = IterableSource if source_type == "iterable" else AsyncIterableSource
            return source_class(
                self.factory,
                changes_factory=self.changes_factory,
                row_mapper=self.row_mapper,
                id_field=self.id_field,
                incremental_field=self.incremental_field,
                sample_size=self.sample_size,
            )

        if source_type == "sqlalchemy_async":
            if self.connection is None:
                raise ValueError(
                    "AsyncSQLAlchemySource requires a 'connection' (AsyncEngine or URL)"
                )
            from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

            return AsyncSQLAlchemySource(
                engine=self.connection,
                query=self.query or "",
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "pandas":
            if self.dataframe is None:
                raise ValueError("PandasSource requires a 'dataframe' parameter")
            try:
                from whoosh_modern.data_sources.pandas_ds import PandasSource
            except ImportError as e:
                raise ValueError("PandasSource requires pandas to be installed") from e
            return PandasSource(
                dataframe=self.dataframe,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "polars":
            if self.dataframe is None:
                raise ValueError("PolarsSource requires a 'dataframe' parameter")
            try:
                from whoosh_modern.data_sources.polars_ds import PolarsSource
            except ImportError as e:
                raise ValueError("PolarsSource requires polars to be installed") from e
            return PolarsSource(
                dataframe=self.dataframe,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "parquet":
            if not self.path:
                raise ValueError("ParquetSource requires a 'path' parameter")
            try:
                from whoosh_modern.data_sources.parquet_ds import ParquetSource
            except ImportError as e:
                raise ValueError(
                    "ParquetSource requires pyarrow, pandas, or polars to be installed"
                ) from e
            return ParquetSource(
                path=self.path,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
                engine=self.engine,
            )

        if source_type == "peewee":
            if self.model is None and not self.query:
                raise ValueError("PeeweeSource requires a 'model' or 'query' parameter")
            try:
                from whoosh_modern.data_sources.peewee_ds import PeeweeSource
            except ImportError as e:
                raise ValueError("PeeweeSource requires peewee to be installed") from e
            return PeeweeSource(
                model=self.model,
                query=self.query,
                database=self.connection,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        if source_type == "tortoise":
            if self.model is None:
                raise ValueError("TortoiseSource requires a 'model' parameter")
            try:
                from whoosh_modern.data_sources.tortoise_ds import TortoiseSource
            except ImportError as e:
                raise ValueError("TortoiseSource requires tortoise-orm to be installed") from e
            return TortoiseSource(
                model=self.model,
                incremental_field=self.incremental_field,
                id_field=self.id_field,
                sample_size=self.sample_size,
            )

        raise ValueError(
            f"Unsupported DataSource type: {source_type!r}. "
            "Supported types: sql, sqlalchemy, sqlalchemy_async, rest, csv, json, graphql, "
            "pydantic, pandas, polars, parquet, peewee, tortoise, iterable, async_iterable"
        )
