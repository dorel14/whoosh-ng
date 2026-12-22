"""Native async SQLAlchemy data source built on ``AsyncEngine``.

:class:`AsyncSQLAlchemySource` reads documents without blocking the event
loop, which suits FastAPI and other asyncio applications. It streams rows
through ``AsyncConnection.stream`` in partitions of ``fetch_size`` rows and
reads incremental changes in keyset order on ``(incremental_field,
id_field)``, so equal timestamps neither lose nor duplicate rows across
calls.

Requires the ``sqlalchemy-async`` extra (``sqlalchemy[asyncio]``) and an
async driver such as ``aiosqlite`` or ``asyncpg``.

Example:
    >>> import asyncio
    >>> from whoosh_modern.data_sources.sqlalchemy_async_ds import (
    ...     AsyncSQLAlchemySource,
    ... )
    >>> async def main():
    ...     async with AsyncSQLAlchemySource(
    ...         "sqlite+aiosqlite:///articles.db", "SELECT * FROM articles"
    ...     ) as source:
    ...         async for doc in source.aiter_documents():
    ...             print(doc)
    >>> asyncio.run(main())  # doctest: +SKIP
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable, Mapping
from typing import TYPE_CHECKING, Any

from whoosh.fields import TEXT, Schema
from whoosh_modern.data_sources.secrets import redact
from whoosh_modern.data_sources.sql import (
    _validate_identifier,  # pyright: ignore[reportPrivateUsage]
    quote_identifier,
)
from whoosh_modern.data_sources.sql_safety import (
    DEFAULT_PREVIEW_LIMIT,
    SQLSafety,
    check_query,
    install_engine_safety,
    warn_free_query,
)
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

__all__ = ["AsyncSQLAlchemySource"]

logger = logging.getLogger(__name__)

_SUBQUERY_ALIAS = "_whoosh_src"


def _sql_text(sql: str) -> Any:
    """Build a SQLAlchemy ``text()`` clause, importing SQLAlchemy lazily.

    Args:
        sql: SQL text.

    Returns:
        The ``TextClause``.

    Raises:
        DataSourceError: If SQLAlchemy is missing.
    """
    _sqlalchemy()
    from sqlalchemy import text

    return text(sql)


def _column_key(row: Mapping[str, Any], name: str) -> str | None:
    """Find the result column matching a configured name.

    Databases fold unquoted identifiers (PostgreSQL to lower case, Oracle
    to upper case), so an exact match is tried first, then a
    case-insensitive one.

    Args:
        row: A result row as a dictionary.
        name: The configured column name.

    Returns:
        The key of ``row`` for that column, or ``None`` if absent.
    """
    if name in row:
        return name
    folded = name.casefold()
    return next((key for key in row if key.casefold() == folded), None)


def _sqlalchemy() -> Any:
    """Import the SQLAlchemy asyncio extension lazily.

    Returns:
        The ``sqlalchemy.ext.asyncio`` module.

    Raises:
        DataSourceError: If SQLAlchemy or its asyncio support is missing.
    """
    try:
        import sqlalchemy.ext.asyncio as sa_asyncio
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise DataSourceError(
            "AsyncSQLAlchemySource needs the 'sqlalchemy-async' extra: "
            "pip install 'whoosh-ng[sqlalchemy-async]'",
            source="sqlalchemy_async",
        ) from exc
    return sa_asyncio


class AsyncSQLAlchemySource:
    """Async data source over a SQLAlchemy ``AsyncEngine``.

    Implements the async protocols (``aiter_documents``,
    ``astream_batches``, ``aiter_changes``, ``adiscover_schema``,
    ``adocument_count``, ``ahealth_check``). It has no blocking
    counterparts: drive it from a coroutine.

    The engine is owned by the source when it is given as a URL (the
    source creates it and :meth:`aclose` disposes of it); an
    ``AsyncEngine`` passed in stays the caller's to dispose.

    Args:
        engine: An ``AsyncEngine`` or a database URL with an async driver,
            for example ``"postgresql+asyncpg://..."`` or
            ``"sqlite+aiosqlite:///file.db"``.
        query: ``SELECT`` statement producing one document per row.
        incremental_field: Column used by :meth:`aiter_changes`.
        id_field: Unique column; used as keyset tie-breaker for changes.
        params: Bind parameters for ``query`` (``:name`` placeholders).
        sample_size: Number of rows sampled for schema discovery.
        fetch_size: Rows fetched per round trip while streaming.
        overrides: Field type overrides applied to the discovered schema.
        exclude: Field names dropped from the discovered schema.
        engine_options: Extra keyword arguments for
            ``create_async_engine`` when ``engine`` is a URL.
        safety: :class:`~whoosh_modern.data_sources.sql_safety.SQLSafety`
            (read-only mode, timeouts, preview cap). An engine the source
            creates from a URL is always read-only (default settings when
            ``None``); an ``AsyncEngine`` passed in is only changed when
            ``safety`` is given. SQLite statement time limits are not
            enforced on async engines (``busy_timeout`` is).
        allow_free_query: ``None`` (default) warns with ``DeprecationWarning``
            that free queries will need ``True``; ``False`` refuses them;
            ``True`` allows them.

    Attributes:
        watermark: ``(incremental value, id value)`` of the last row
            yielded by :meth:`aiter_changes`, or ``None``. Pass its parts
            back as ``since`` and ``since_id`` to resume.

    Raises:
        DataSourceError: If ``query`` is empty, or ``incremental_field`` or
            ``id_field`` is not a plain column name (letters, digits,
            underscores).
        ValueError: If ``fetch_size`` or ``sample_size`` is lower than 1.
    """

    def __init__(
        self,
        engine: str | AsyncEngine,
        query: str,
        *,
        incremental_field: str | None = None,
        id_field: str | None = None,
        params: Mapping[str, Any] | None = None,
        sample_size: int = 5,
        fetch_size: int = 1000,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
        engine_options: Mapping[str, Any] | None = None,
        safety: SQLSafety | None = None,
        allow_free_query: bool | None = None,
    ) -> None:
        if not query or not query.strip():
            raise DataSourceError(
                "AsyncSQLAlchemySource requires a query", source="sqlalchemy_async"
            )
        if fetch_size < 1:
            raise ValueError(f"fetch_size must be >= 1, got {fetch_size}")
        if sample_size < 1:
            raise ValueError(f"sample_size must be >= 1, got {sample_size}")
        for kind, column in (("incremental_field", incremental_field), ("id_field", id_field)):
            if column is not None:
                _validate_identifier(column, kind=kind)
        self.query = query.strip().rstrip(";")
        policy = allow_free_query
        if policy is None and safety is not None:
            policy = safety.allow_free_query
        hint = (
            engine.split(":", 1)[0] if isinstance(engine, str) else getattr(engine, "dialect", None)
        )
        self._policy = policy
        self._dialect_for_check = hint
        self._safe_checked = False
        if policy is None:
            # Legacy use: the text is checked on first use, as in SQLSource.
            warn_free_query(stacklevel=3)
        else:
            check_query(self.query, hint, allow_free_query=policy, source="sqlalchemy_async")
            self._safe_checked = True
        self.safety = safety
        self.incremental_field = incremental_field
        self.id_field = id_field
        self.params: dict[str, Any] = dict(params or {})
        self.sample_size = sample_size
        self.fetch_size = fetch_size
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self.watermark: tuple[Any, Any] | None = None
        self._schema: Schema | None = None
        if isinstance(engine, str):
            self._url: str | None = engine
            self._engine: Any = None
            self._engine_options = dict(engine_options or {})
        else:
            self._url = None
            self._engine = engine
            self._engine_options = {}
            if safety is not None:
                install_engine_safety(engine, safety)

    # ------------------------------------------------------------------
    # Engine lifecycle
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            ``sqlalchemy_async:`` followed by the start of the query.
        """
        return f"sqlalchemy_async:{redact(self.query[:50])}"

    def __repr__(self) -> str:
        """Return a representation without the query text or credentials.

        Returns:
            A string such as ``AsyncSQLAlchemySource(name='sqlalchemy_async:...')``.
        """
        return f"AsyncSQLAlchemySource(name={self.name!r})"

    def _dialect_hint(self) -> Any:
        """Return the engine dialect, or the backend name parsed from the URL.

        Returns:
            A SQLAlchemy dialect, a backend name string, or ``None``.
        """
        if self._engine is not None:
            return getattr(self._engine, "dialect", None)
        if self._url:
            return self._url.split(":", 1)[0].split("+", 1)[0]
        return None

    @property
    def owns_engine(self) -> bool:
        """Return whether :meth:`aclose` disposes of the engine.

        Returns:
            ``True`` when the source was built from a URL.
        """
        return self._url is not None

    def _ensure_safe(self) -> None:
        """Check a legacy (policy ``None``) query once, before it first runs.

        Raises:
            UnsafeQueryError: If the query is not a safe single SELECT.
        """
        if self._safe_checked:
            return
        check_query(
            self.query,
            self._dialect_for_check,
            allow_free_query=None,
            source="sqlalchemy_async",
            warn=False,
        )
        self._safe_checked = True

    def _get_engine(self, *, check: bool = True) -> Any:
        """Return the engine, creating it from the URL on first use.

        Args:
            check: Validate a legacy (policy ``None``) query first; the health
                check passes ``False`` because it only runs ``SELECT 1``.

        Returns:
            The ``AsyncEngine``.
        """
        if check:
            self._ensure_safe()
        if self._engine is None:
            self._engine = _sqlalchemy().create_async_engine(self._url, **self._engine_options)
            install_engine_safety(self._engine, self.safety or SQLSafety())
        return self._engine

    async def apreview(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return the first rows of the query, never more than ``preview_limit``.

        Args:
            limit: Rows wanted; defaults to and is capped by
                ``safety.preview_limit`` (100 without safety settings).

        Returns:
            Up to ``limit`` rows as documents.

        Raises:
            ValueError: If ``limit`` is lower than 1.
        """
        cap = self.safety.preview_limit if self.safety else DEFAULT_PREVIEW_LIMIT
        count = cap if limit is None else min(limit, cap)
        if count < 1:
            raise ValueError("preview limit must be >= 1")
        sql = f"SELECT * FROM ({self.query}) AS {_SUBQUERY_ALIAS} LIMIT {int(count)}"
        async with self._get_engine().connect() as conn:
            result = await conn.execute(_sql_text(sql), self.params)
            columns = list(result.keys())
            return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]

    async def aclose(self) -> None:
        """Dispose of the engine if the source created it."""
        if self.owns_engine and self._engine is not None:
            await self._engine.dispose()
            self._engine = None

    async def __aenter__(self) -> AsyncSQLAlchemySource:
        """Enter an ``async with`` block.

        Returns:
            The source itself.
        """
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """Leave an ``async with`` block, closing an owned engine.

        Args:
            *exc_info: Exception details, ignored.
        """
        await self.aclose()

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    async def _stream(
        self, sql: str, params: Mapping[str, Any], partition_size: int
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Stream a statement as lists of row dictionaries.

        Args:
            sql: SQL text to execute.
            params: Bind parameters.
            partition_size: Rows per yielded list.

        Yields:
            Lists of at most ``partition_size`` row dictionaries.
        """
        clause = _sql_text(sql)
        async with self._get_engine().connect() as conn:
            result = await conn.stream(clause, dict(params))
            columns = list(result.keys())
            async for rows in result.partitions(partition_size):
                yield [dict(zip(columns, row, strict=True)) for row in rows]

    async def aiter_documents(self) -> AsyncIterator[dict[str, Any]]:
        """Stream every document of the query.

        Yields:
            One dictionary per row.
        """
        async for rows in self._stream(self.query, self.params, self.fetch_size):
            for row in rows:
                yield row

    async def astream_batches(self, batch_size: int = 1000) -> AsyncIterator[list[dict[str, Any]]]:
        """Stream the documents in batches.

        Args:
            batch_size: Maximum number of documents per batch.

        Yields:
            Lists of at most ``batch_size`` documents.

        Raises:
            ValueError: If ``batch_size`` is lower than 1.
        """
        if batch_size < 1:
            raise ValueError(f"batch_size must be >= 1, got {batch_size}")
        async for rows in self._stream(self.query, self.params, batch_size):
            yield rows

    async def aiter_changes(
        self, since: Any, since_id: Any = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream rows changed after a watermark, in keyset order.

        Rows come ordered by ``incremental_field`` then ``id_field``. With
        ``since_id`` the condition is ``(inc > since) OR (inc = since AND
        id > since_id)``, so a resumed sync neither skips nor repeats rows
        that share a timestamp. :attr:`watermark` follows the last yielded
        row.

        Args:
            since: Last ``incremental_field`` value already processed.
            since_id: Last ``id_field`` value already processed for that
                ``since`` value; needs ``id_field``.

        Yields:
            Changed rows as dictionaries.

        Raises:
            DataSourceError: If ``incremental_field`` is unset, or
                ``since_id`` is given without ``id_field``.
        """
        inc = self.incremental_field
        if inc is None:
            raise DataSourceError(
                "aiter_changes requires incremental_field", source="sqlalchemy_async"
            )
        if since_id is not None and self.id_field is None:
            raise DataSourceError("since_id requires id_field", source="sqlalchemy_async")

        params = dict(self.params)
        params["_whoosh_since"] = since
        alias = _SUBQUERY_ALIAS
        dialect = self._dialect_hint()
        inc_sql = f"{alias}.{quote_identifier(inc, dialect)}"
        id_sql = f"{alias}.{quote_identifier(self.id_field, dialect)}" if self.id_field else ""
        if since_id is not None:
            params["_whoosh_since_id"] = since_id
            where = (
                f"{inc_sql} > :_whoosh_since OR "
                f"({inc_sql} = :_whoosh_since AND {id_sql} > :_whoosh_since_id)"
            )
        else:
            where = f"{inc_sql} > :_whoosh_since"
        order = inc_sql + (f", {id_sql}" if id_sql else "")
        sql = f"SELECT * FROM ({self.query}) AS {alias} WHERE {where} ORDER BY {order}"

        inc_key: str | None = None
        id_key: str | None = None
        async for rows in self._stream(sql, params, self.fetch_size):
            for row in rows:
                if inc_key is None:
                    inc_key = _column_key(row, inc)
                    id_key = _column_key(row, self.id_field) if self.id_field else None
                self.watermark = (
                    row.get(inc_key) if inc_key is not None else None,
                    row.get(id_key) if id_key is not None else None,
                )
                yield row

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------

    def reset_schema(self) -> None:
        """Forget the cached discovered schema.

        The next schema discovery reads the source again, so a
        :class:`~whoosh_modern.views.search.SearchView` drift check sees
        columns added or removed since the first discovery.
        """
        self._schema = None

    async def adiscover_schema(self) -> Schema:
        """Infer the schema from the first ``sample_size`` rows.

        Column types are inferred from the sampled values; columns of an
        empty result become ``TEXT``. The result is cached.

        Returns:
            The discovered Whoosh schema, with ``overrides`` and
            ``exclude`` applied.
        """
        if self._schema is not None:
            return self._schema

        clause = _sql_text(self.query)
        async with self._get_engine().connect() as conn:
            result = await conn.stream(clause, dict(self.params))
            try:
                columns = list(result.keys())
                sample = [
                    dict(zip(columns, row, strict=True))
                    for row in await result.fetchmany(self.sample_size)
                ]
            finally:
                await result.close()

        if sample:
            self._schema = SchemaDiscovery.from_sample(
                sample, self.sample_size, overrides=self.overrides, exclude=self.exclude
            )
            # Columns that are NULL in every sampled row still belong to the schema.
            missing = [
                c for c in columns if c not in self._schema.names() and c not in self.exclude
            ]
            for column in missing:
                self._schema.add(column, TEXT)
        else:
            self._schema = SchemaDiscovery.apply_contract(
                Schema(**{c: TEXT for c in columns}), self.overrides, self.exclude
            )
        return self._schema

    async def adocument_count(self) -> int:
        """Count the rows of the query.

        Returns:
            The number of documents.
        """
        clause = _sql_text(f"SELECT COUNT(*) FROM ({self.query}) AS {_SUBQUERY_ALIAS}")
        async with self._get_engine().connect() as conn:
            result = await conn.execute(clause, dict(self.params))
            return int(result.scalar_one())

    async def ahealth_check(self, timeout: float = 5.0) -> bool:
        """Check that the database answers ``SELECT 1`` in time.

        Args:
            timeout: Seconds to wait before giving up.

        Returns:
            ``True`` if the database answered, ``False`` otherwise.
        """
        clause = _sql_text("SELECT 1")

        async def ping() -> None:
            async with self._get_engine(check=False).connect() as conn:
                await conn.execute(clause)

        try:
            await asyncio.wait_for(ping(), timeout)
        except Exception:
            logger.debug("health check failed for %s", self.name, exc_info=True)
            return False
        return True

    def metadata(self) -> dict[str, Any]:
        """Return descriptive metadata.

        Returns:
            Source name, query, key columns and fetch size.
        """
        return {
            "name": self.name,
            "query": redact(self.query),
            "incremental_field": self.incremental_field,
            "id_field": self.id_field,
            "fetch_size": self.fetch_size,
            "owns_engine": self.owns_engine,
        }
