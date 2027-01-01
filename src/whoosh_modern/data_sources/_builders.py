"""Builders turning a ``DataSourceConfig`` into a built-in data source.

One function per built-in connector type. The registry references them by
dotted path and imports this module only when a source is created, and each
builder imports its source class (and the optional dependency behind it)
only when it runs, so merely listing connectors imports nothing optional.

Error messages are the historical ones of ``DataSourceConfig.create``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import importlib
from typing import Any

from whoosh_modern.data_sources.errors import ConnectorConfigError, ConnectorUnavailable

__all__ = ["BUILDERS"]


def _need(cfg: Any, attr: str, message: str) -> None:
    """Raise :class:`ConnectorConfigError` if ``cfg.attr`` is unset."""
    value = getattr(cfg, attr)
    if value is None or (isinstance(value, str | list) and not value):
        raise ConnectorConfigError(message, source=cfg.type, field=attr)


def _cls(module: str, name: str, message: str, extra: str | None = None) -> Any:
    """Import ``whoosh_modern.data_sources.<module>.<name>`` or explain what to install."""
    try:
        return getattr(importlib.import_module(f"whoosh_modern.data_sources.{module}"), name)
    except ImportError as e:
        raise ConnectorUnavailable(message, source=name, extra=extra) from e


def _common(cfg: Any) -> dict[str, Any]:
    return {
        "incremental_field": cfg.incremental_field,
        "id_field": cfg.id_field,
        "sample_size": cfg.sample_size,
    }


def build_sql(cfg: Any) -> Any:
    """Build a :class:`SQLSource`."""
    from whoosh_modern.data_sources.sql import SQLSource, open_connection
    from whoosh_modern.data_sources.sql_safety import SQLSafety

    _need(cfg, "connection", "SQLSource requires a 'connection' parameter")
    _need(cfg, "query", "SQLSource requires a 'query' parameter")
    safety = SQLSafety.from_options(cfg.options)
    return SQLSource(
        # A connection opened from a string is read-only with the configured
        # timeouts; one passed in as an object is left untouched.
        connection=open_connection(cfg.connection, safety),
        owns_connection=isinstance(cfg.connection, str),
        query=cfg.query,
        incremental_field=cfg.incremental_field,
        id_field=cfg.id_field,
        safety=safety if isinstance(cfg.connection, str) or _wants_safety(cfg) else None,
        allow_free_query=safety.allow_free_query,
    )


def _safety_kwargs(cfg: Any) -> dict[str, Any]:
    """Return the ``safety`` and ``allow_free_query`` arguments read from ``options``."""
    from whoosh_modern.data_sources.sql_safety import SQLSafety

    safety = SQLSafety.from_options(cfg.options)
    return {
        "safety": safety if _wants_safety(cfg) else None,
        "allow_free_query": safety.allow_free_query,
    }


def _wants_safety(cfg: Any) -> bool:
    """Return whether ``options`` asks for safety settings on a given connection."""
    keys = ("read_only", "statement_timeout_ms", "busy_timeout_ms", "preview_limit")
    return any(k in (cfg.options or {}) for k in keys)


_REST_OPTIONS = frozenset(
    {
        "params",
        "page_param",
        "size_param",
        "offset_param",
        "limit_param",
        "cursor_param",
        "cursor_path",
        "next_path",
        "first_page",
        "max_pages",
        "flatten",
    }
)


def build_rest(cfg: Any) -> Any:
    """Build a :class:`RESTSource`."""
    from whoosh_modern.data_sources.rest import RESTSource

    _need(cfg, "url", "RESTSource requires a 'url' parameter")
    options = {k: v for k, v in (cfg.options or {}).items() if k in _REST_OPTIONS}
    return RESTSource(
        url=cfg.url,
        method=cfg.method,
        headers=cfg.headers,
        auth=cfg.auth,
        pagination=cfg.pagination,
        page_size=cfg.page_size,
        document_path=cfg.document_path,
        incremental_field=cfg.incremental_field,
        timeout=cfg.timeout,
        **options,
    )


def build_csv(cfg: Any) -> Any:
    """Build a :class:`FastCSVSource`."""
    from whoosh_modern.data_sources.csv_options import CSVOptions
    from whoosh_modern.data_sources.fast_csv import FastCSVSource, delimiter_for_path

    _need(cfg, "path", "CSVSource requires a 'path' parameter")
    options = cfg.options or {}
    # ``delimiter`` in ``options`` wins; the config default "," yields to a
    # .tsv/.tab extension.
    delimiter = options.get("delimiter") or delimiter_for_path(cfg.path, cfg.delimiter)
    return FastCSVSource(
        options=CSVOptions.from_mapping(options),
        path=cfg.path,
        delimiter=delimiter,
        encoding=cfg.encoding,
        incremental_field=cfg.incremental_field,
        id_field=cfg.id_field,
        sample_size=cfg.sample_size,
    )


def build_tsv(cfg: Any) -> Any:
    """Build a :class:`FastCSVSource` reading tab-separated values."""
    options = dict(cfg.options or {})
    options.setdefault("delimiter", "\t" if cfg.delimiter == "," else cfg.delimiter)
    cfg = _with_options(cfg, options)
    return build_csv(cfg)


def _with_options(cfg: Any, options: dict[str, Any]) -> Any:
    """Return a shallow copy of ``cfg`` with other ``options``."""
    import copy

    clone = copy.copy(cfg)
    clone.options = options
    return clone


def build_json(cfg: Any) -> Any:
    """Build a :class:`JSONSource`."""
    from whoosh_modern.data_sources.json import JSONSource

    _need(cfg, "path", "JSONSource requires a 'path' parameter")
    return JSONSource(
        path=cfg.path,
        document_path=cfg.document_path,
        encoding=cfg.encoding,
        incremental_field=cfg.incremental_field,
        id_field=cfg.id_field,
        sample_size=cfg.sample_size,
    )


def build_graphql(cfg: Any) -> Any:
    """Build a :class:`GraphQLSource`."""
    from whoosh_modern.data_sources.graphql import GraphQLSource

    _need(cfg, "url", "GraphQLSource requires a 'url' parameter")
    _need(cfg, "query", "GraphQLSource requires a 'query' parameter")
    return GraphQLSource(
        url=cfg.url,
        query=cfg.query,
        document_path=cfg.document_path,
        headers=cfg.headers,
        auth=cfg.auth,
        timeout=cfg.timeout,
        sample_size=cfg.sample_size,
    )


def build_pydantic(cfg: Any) -> Any:
    """Build a :class:`PydanticSource`."""
    from whoosh_modern.data_sources.pydantic import PydanticSource

    _need(cfg, "models", "PydanticSource requires a 'models' list")
    return PydanticSource(models=cfg.models, model=cfg.model, **_common(cfg))


def build_sqlalchemy(cfg: Any) -> Any:
    """Build a :class:`SQLAlchemySource`."""
    _need(cfg, "connection", "SQLAlchemySource requires a 'connection' (SQLAlchemy engine)")
    cls = _cls(
        "sqlalchemy_ds",
        "SQLAlchemySource",
        "SQLAlchemySource requires sqlalchemy to be installed",
        "models",
    )
    return cls(engine=cfg.connection, query=cfg.query or "", **_common(cfg), **_safety_kwargs(cfg))


def build_sql_table(cfg: Any) -> Any:
    """Build a :class:`SQLTableSource` (table mode)."""
    from whoosh_modern.data_sources.sql_safety import SQLSafety

    _need(cfg, "connection", "SQLTableSource requires a 'connection' (URL, secret ref or engine)")
    options = cfg.options or {}
    table = options.get("table")
    if not table:
        raise ConnectorConfigError(
            "SQLTableSource requires options['table']", source=cfg.type, field="table"
        )
    cls = _cls(
        "sql_table",
        "SQLTableSource",
        "SQLTableSource requires sqlalchemy to be installed",
        "sql",
    )
    kwargs: dict[str, Any] = {}
    if options.get("batch_size") is not None:
        kwargs["batch_size"] = options["batch_size"]
    return cls(
        cfg.connection,
        table,
        schema=options.get("schema"),
        columns=options.get("columns"),
        id_field=cfg.id_field,
        key_columns=options.get("key_columns"),
        incremental_field=cfg.incremental_field,
        safety=SQLSafety.from_options(options),
        **kwargs,
    )


def build_sqlalchemy_async(cfg: Any) -> Any:
    """Build an :class:`AsyncSQLAlchemySource`."""
    _need(cfg, "connection", "AsyncSQLAlchemySource requires a 'connection' (AsyncEngine or URL)")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    return AsyncSQLAlchemySource(
        engine=cfg.connection, query=cfg.query or "", **_common(cfg), **_safety_kwargs(cfg)
    )


def _build_iterable(cfg: Any, class_name: str) -> Any:
    if cfg.factory is None:
        raise ConnectorConfigError(
            f"{cfg.type.lower()} source requires a 'factory' callable",
            source=cfg.type,
            field="factory",
        )
    from whoosh_modern.data_sources import iterable

    return getattr(iterable, class_name)(
        cfg.factory,
        changes_factory=cfg.changes_factory,
        row_mapper=cfg.row_mapper,
        id_field=cfg.id_field,
        incremental_field=cfg.incremental_field,
        sample_size=cfg.sample_size,
    )


def build_iterable(cfg: Any) -> Any:
    """Build an :class:`IterableSource`."""
    return _build_iterable(cfg, "IterableSource")


def build_async_iterable(cfg: Any) -> Any:
    """Build an :class:`AsyncIterableSource`."""
    return _build_iterable(cfg, "AsyncIterableSource")


def build_pandas(cfg: Any) -> Any:
    """Build a :class:`PandasSource`."""
    _need(cfg, "dataframe", "PandasSource requires a 'dataframe' parameter")
    cls = _cls("pandas_ds", "PandasSource", "PandasSource requires pandas to be installed")
    return cls(dataframe=cfg.dataframe, **_common(cfg))


def build_polars(cfg: Any) -> Any:
    """Build a :class:`PolarsSource`."""
    _need(cfg, "dataframe", "PolarsSource requires a 'dataframe' parameter")
    cls = _cls("polars_ds", "PolarsSource", "PolarsSource requires polars to be installed")
    return cls(dataframe=cfg.dataframe, **_common(cfg))


def build_parquet(cfg: Any) -> Any:
    """Build a :class:`ParquetSource`."""
    _need(cfg, "path", "ParquetSource requires a 'path' parameter")
    cls = _cls(
        "parquet_ds",
        "ParquetSource",
        "ParquetSource requires pyarrow, pandas, or polars to be installed",
    )
    return cls(path=cfg.path, engine=cfg.engine, **_common(cfg))


def build_peewee(cfg: Any) -> Any:
    """Build a :class:`PeeweeSource`."""
    if cfg.model is None and not cfg.query:
        raise ConnectorConfigError(
            "PeeweeSource requires a 'model' or 'query' parameter", source=cfg.type
        )
    cls = _cls("peewee_ds", "PeeweeSource", "PeeweeSource requires peewee to be installed")
    return cls(model=cfg.model, query=cfg.query, database=cfg.connection, **_common(cfg))


def build_tortoise(cfg: Any) -> Any:
    """Build a :class:`TortoiseSource`."""
    _need(cfg, "model", "TortoiseSource requires a 'model' parameter")
    cls = _cls(
        "tortoise_ds", "TortoiseSource", "TortoiseSource requires tortoise-orm to be installed"
    )
    return cls(model=cfg.model, **_common(cfg))


BUILDERS = {
    "sql": build_sql,
    "rest": build_rest,
    "csv": build_csv,
    "tsv": build_tsv,
    "json": build_json,
    "graphql": build_graphql,
    "pydantic": build_pydantic,
    "sqlalchemy": build_sqlalchemy,
    "sql_table": build_sql_table,
    "sqlalchemy_async": build_sqlalchemy_async,
    "iterable": build_iterable,
    "async_iterable": build_async_iterable,
    "pandas": build_pandas,
    "polars": build_polars,
    "parquet": build_parquet,
    "peewee": build_peewee,
    "tortoise": build_tortoise,
}
