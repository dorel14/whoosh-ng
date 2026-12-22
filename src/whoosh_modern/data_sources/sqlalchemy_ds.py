"""SQLAlchemy DataSource implementation (optional backend).

Author: dorel14
Version: 3.1.0
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from typing import Any

from whoosh.fields import TEXT, Schema
from whoosh_modern.data_sources._async_bridge import iter_in_thread
from whoosh_modern.data_sources.changes import Change, split_soft_deleted
from whoosh_modern.data_sources.secrets import redact, resolve_secrets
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

logger = logging.getLogger(__name__)

Document = Mapping[str, Any]


class SQLAlchemySource:
    """SQLAlchemy-based data source implementing the DataSource protocol.

    Supports any SQLAlchemy dialect (PostgreSQL, MySQL, SQLite, Oracle, etc.)
    with proper type mapping and connection pooling via SQLAlchemy's pool.

    Uses SQLAlchemy result-set metadata and sampled values to infer the
    Whoosh schema via :meth:`SchemaDiscovery.infer_schema`, which is
    robust for JOINs and subqueries. The inspector-based type map
    (``_build_type_map``) is retained as a fallback.

    Example:
        from sqlalchemy import create_engine
        from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

        engine = create_engine("postgresql://user:pass@localhost/db")
        source = SQLAlchemySource(engine=engine, query="SELECT * FROM articles")

    Args:
        engine: A SQLAlchemy ``Engine`` instance used to connect to the
            database.
        query: SQL ``SELECT`` statement whose results are iterated as
            documents.
        incremental_field: Optional column name for incremental syncs.
        id_field: Optional primary-key or unique-column name.
        schema: Optional pre-built Whoosh :class:`~whoosh.fields.Schema`.
            If ``None``, schema is discovered automatically.
        sample_size: Number of rows to inspect during schema discovery.
        deleted_column: Optional soft-delete column (a flag or a
            ``deleted_at`` timestamp). Rows where it is truthy are skipped
            by :meth:`iter_documents`, :meth:`stream_batches` and
            :meth:`iter_changes`, and reported as deletions by
            :meth:`iter_change_events`. Requires ``id_field``.
        safety: Optional :class:`~whoosh_modern.data_sources.sql_safety.SQLSafety`.
            When given, connections the engine opens from now on are
            read-only and limited (a ``connect`` event is installed on the
            engine). Install it before the first use of the engine.
        allow_free_query: ``None`` (default) warns with ``DeprecationWarning``
            that free queries will need ``True``; ``False`` refuses them;
            ``True`` allows them. The query must be one read-only ``SELECT``.
    """

    def __init__(
        self,
        engine: Any,
        query: str,
        incremental_field: str | None = None,
        id_field: str | None = None,
        schema: Schema | None = None,
        sample_size: int = 5,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
        deleted_column: str | None = None,
        safety: SQLSafety | None = None,
        allow_free_query: bool | None = None,
    ) -> None:
        for kind, column in (
            ("incremental_field", incremental_field),
            ("id_field", id_field),
            ("deleted_column", deleted_column),
        ):
            if column is not None:
                _validate_identifier(column, kind=kind)
        if deleted_column is not None and id_field is None:
            raise DataSourceError(
                "deleted_column requires id_field to identify deleted documents",
                field=deleted_column,
            )
        policy = allow_free_query
        if policy is None and safety is not None:
            policy = safety.allow_free_query
        if isinstance(engine, str):
            # A URL (``${env:VAR}`` references allowed) is turned into an engine.
            from sqlalchemy import create_engine

            engine = create_engine(resolve_secrets(engine))
        dialect = getattr(engine, "dialect", None)
        self._policy = policy
        self._safe_checked = False
        if policy is None:
            # Legacy use: the text is checked on first execution.
            warn_free_query(stacklevel=3)
        else:
            check_query(query, dialect, allow_free_query=policy, source="sqlalchemy")
            self._safe_checked = True
        if safety is not None and engine is not None:
            install_engine_safety(engine, safety)
        self.safety = safety
        self.deleted_column = deleted_column
        self._engine: Any = engine
        self.query = query
        self.incremental_field = incremental_field
        self.id_field = id_field
        self.sample_size = sample_size
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self._schema = schema
        self._last_sync_value: Any = None

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            A string in the form ``sqlalchemy:<query_prefix>``.
        """
        return f"sqlalchemy:{redact(self.query[:50])}"

    def health_check(self) -> bool:
        """Return True if the database connection is healthy.

        Returns:
            ``True`` if a trivial ``SELECT 1`` succeeds, ``False``
            otherwise.
        """
        try:
            with self._engine.connect() as conn:
                conn.execute(__import__("sqlalchemy").text("SELECT 1"))
            return True
        except Exception:
            return False

    def reset_schema(self) -> None:
        """Forget the cached discovered schema.

        The next schema discovery reads the source again, so a
        :class:`~whoosh_modern.views.search.SearchView` drift check sees
        columns added or removed since the first discovery.
        """
        self._schema = None

    def discover_schema(self) -> Schema:
        """Discover schema from query result metadata using SQLAlchemy.

        Samples ``sample_size`` rows from the query result and uses
        :meth:`SchemaDiscovery.infer_schema` to build a Whoosh ``Schema``
        from column names, SQL type metadata, and value-based inference.
        This approach is robust for JOINs and subqueries where the
        SQLAlchemy inspector (which parses the ``FROM`` clause) fails.

        Falls back to the inspector-based ``_build_type_map`` only when
        the result-set approach raises an exception.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            query's result columns.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        if self._schema is not None:
            return self._schema

        if not self.query or self._engine is None:
            raise DataSourceError(
                "SQLAlchemySource requires a 'query' and 'engine' to discover schema",
                source="sqlalchemy",
            )

        columns: list[str] = []
        try:
            from sqlalchemy import text

            with self._engine.connect() as conn:
                stmt = text(self.query)
                result = conn.execution_options(stream_results=True).execute(stmt)
                columns = list(result.keys())

                if not columns:
                    return Schema()

                sql_types: list[str | None] = []
                try:
                    cursor_desc = result.cursor.description  # type: ignore[union-attr]
                except Exception:
                    cursor_desc = None

                if cursor_desc:
                    for col_name in columns:
                        col_type = next(
                            (desc[1] for desc in cursor_desc if desc[0] == col_name),
                            None,
                        )
                        sql_types.append(col_type if isinstance(col_type, str) else None)
                else:
                    sql_types = [None] * len(columns)

                self._schema = SchemaDiscovery.from_result_set(
                    list(zip(columns, sql_types, strict=True)),
                    overrides=self.overrides,
                    exclude=self.exclude,
                )
                return self._schema
        except Exception:
            logger.debug(
                "Streaming schema discovery failed; falling back to inspection", exc_info=True
            )

        if columns:
            try:
                from sqlalchemy import inspect

                inspector = inspect(self._engine)
                dialect = self._engine.dialect
                type_map = self._build_type_map(inspector, dialect, columns)
                self._schema = SchemaDiscovery.apply_contract(
                    Schema(**type_map), self.overrides, self.exclude
                )
                return self._schema
            except Exception:
                self._schema = SchemaDiscovery.apply_contract(
                    Schema(**{col: TEXT(stored=True) for col in columns}),
                    self.overrides,
                    self.exclude,
                )
                return self._schema

        self._schema = Schema()
        return self._schema

    def _build_type_map(self, inspector: Any, dialect: Any, columns: list[str]) -> dict[str, Any]:
        """Build Whoosh field types from SQLAlchemy column types.

        Args:
            inspector: A SQLAlchemy ``Inspector`` for the engine.
            dialect: The SQLAlchemy ``Dialect`` in use.
            columns: List of column names from the query result.

        Returns:
            A mapping of column names to Whoosh field instances
            (e.g. ``TEXT(stored=True)``).
        """
        type_map: dict[str, Any] = {}
        for col_name in columns:
            try:
                col_info = inspector.get_columns(self._get_table_name())
                col_type = next((c["type"] for c in col_info if c["name"] == col_name), None)
                if col_type is not None:
                    type_map[col_name] = self._map_sqlalchemy_type(col_type, dialect)
                else:
                    type_map[col_name] = TEXT(stored=True)
            except Exception:
                type_map[col_name] = TEXT(stored=True)
        return type_map

    def _get_table_name(self) -> str:
        """Extract table name from query (best effort).

        Parses the ``FROM`` clause of the configured query to guess
        the primary table name.

        Returns:
            The guessed table name, or ``"unknown"`` if it cannot be
            determined.
        """
        query_upper = self.query.upper()
        if "FROM" in query_upper:
            parts = query_upper.split("FROM")[1].strip()
            table = parts.split()[0].strip('`"[] ')
            return table
        return "unknown"

    def _map_sqlalchemy_type(self, col_type: Any, dialect: Any) -> Any:
        """Map SQLAlchemy type to Whoosh field.

        Delegates to the canonical
        :class:`whoosh_modern.models.base.TypeMapper`: the column's
        ``python_type`` is mapped when available, otherwise the SQL type name
        is mapped through :meth:`~whoosh_modern.models.base.TypeMapper.map_dtype`.

        Args:
            col_type: A SQLAlchemy column type instance.
            dialect: The SQLAlchemy ``Dialect`` in use.

        Returns:
            A Whoosh field instance matching the column type, or
            ``TEXT(stored=True)`` as a fallback.
        """
        from whoosh.fields import STORED, TEXT
        from whoosh_modern.models.base import TypeMapper
        from whoosh_modern.models.types import SearchOptions

        options = SearchOptions(stored=True)
        try:
            python_type = col_type.python_type
        except Exception:
            python_type = None

        if python_type is not None:
            mapped = TypeMapper.map(python_type, options)
            if mapped is not STORED:
                return mapped

        mapped = TypeMapper.map_dtype(type(col_type).__name__, options)
        return mapped if mapped is not None else TEXT(stored=True)

    def iter_documents(self) -> Iterator[Document]:
        """Yield documents from the SQLAlchemy query.

        Executes the configured ``SELECT`` and yields each row as a
        dictionary of column-name → value.

        Yields:
            Document dictionaries from the query result.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        from sqlalchemy import text

        if self._engine is None or not self.query:
            raise DataSourceError(
                "SQLAlchemySource requires a 'query' and 'engine' to iterate documents",
                source="sqlalchemy",
            )

        self._ensure_safe()
        with self._engine.connect() as conn:
            stmt = text(self.query)
            result = conn.execution_options(stream_results=True).execute(stmt)
            columns = list(result.keys())

            for row in result:
                doc: dict[str, Any] = dict(zip(columns, row, strict=True))
                if not self._is_deleted(doc):
                    yield doc

    def _is_deleted(self, doc: Mapping[str, Any]) -> bool:
        """Return whether a row is soft-deleted.

        Args:
            doc: The row as a mapping.

        Returns:
            ``True`` if ``deleted_column`` is set and truthy in ``doc``.
        """
        return self.deleted_column is not None and bool(doc.get(self.deleted_column))

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        """Yield documents from the SQLAlchemy query result in batches.

        Uses SQLAlchemy's native ``result.fetchmany(batch_size)`` for
        efficient batch reading from the database, mirroring the pattern
        from :class:`~whoosh_modern.data_sources.sql.SQLSource`.

        Args:
            batch_size: Maximum number of rows per batch.

        Yields:
            Lists of document dictionaries, each list containing at
            most ``batch_size`` items.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        from sqlalchemy import text

        if self._engine is None or not self.query:
            raise DataSourceError(
                "SQLAlchemySource requires a 'query' and 'engine' to stream batches",
                source="sqlalchemy",
            )

        self._ensure_safe()
        with self._engine.connect() as conn:
            stmt = text(self.query)
            result = conn.execution_options(stream_results=True).execute(stmt)
            columns = list(result.keys())

            while True:
                rows = result.fetchmany(batch_size)
                if not rows:
                    break
                batch = [dict(zip(columns, row, strict=True)) for row in rows]
                batch = [doc for doc in batch if not self._is_deleted(doc)]
                if batch:
                    yield batch

    def iter_changes(self, since: Any) -> Iterator[Document]:
        """Yield documents changed since a timestamp.

        Soft-deleted rows (see ``deleted_column``) are skipped; use
        :meth:`iter_change_events` to receive them as deletions.

        Args:
            since: A value (timestamp, ID, etc.) to compare against the
                ``incremental_field``.

        Yields:
            Changed, non-deleted document dictionaries.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        for row in self._iter_changed_rows(since):
            if not self._is_deleted(row):
                yield row

    def iter_change_events(self, since: Any) -> Iterator[Change]:
        """Yield upsert and delete events since ``since``.

        A changed row whose ``deleted_column`` is truthy becomes a
        delete event keyed by ``id_field``; any other changed row becomes
        an upsert. Soft deletes must update ``incremental_field`` so that
        the row is picked up.

        Args:
            since: A value (timestamp, ID, etc.) to compare against the
                ``incremental_field``.

        Yields:
            :class:`~whoosh_modern.data_sources.changes.Change` events.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        for row in self._iter_changed_rows(since):
            if self.deleted_column is None:
                yield Change.upsert(row, row.get(self.id_field) if self.id_field else None)
            else:
                yield split_soft_deleted(row, self.deleted_column, self.id_field)

    def _iter_changed_rows(self, since: Any) -> Iterator[dict[str, Any]]:
        """Yield every row changed since ``since`` using SQLAlchemy, deleted or not.

        Wraps the base query in a subquery filtered on
        ``<incremental_field> > :since``, so base queries ending in
        ``ORDER BY``, ``LIMIT`` or ``GROUP BY`` stay valid.

        Args:
            since: A value (timestamp, ID, etc.) to compare against
                the ``incremental_field``.

        Yields:
            Document dictionaries whose ``incremental_field`` value
            is greater than ``since``.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        from sqlalchemy import text

        if not self.incremental_field:
            return

        if self._engine is None or not self.query:
            raise DataSourceError(
                "SQLAlchemySource requires a 'query' and 'engine' to iterate changes",
                source="sqlalchemy",
            )

        _validate_identifier(self.incremental_field)

        base = self.query.strip().rstrip(";")
        column = quote_identifier(self.incremental_field, getattr(self._engine, "dialect", None))
        query = f"SELECT * FROM ({base}) AS _whoosh_changes WHERE {column} > :since"

        self._ensure_safe()
        with self._engine.connect() as conn:
            stmt = text(query)
            result = conn.execute(stmt, {"since": since})
            columns = list(result.keys())

            for row in result:
                doc: dict[str, Any] = dict(zip(columns, row, strict=True))
                yield doc

    def document_count(self) -> int:
        """Return total document count using SQLAlchemy.

        Wraps the configured query in ``SELECT COUNT(*) FROM (...)``.

        Returns:
            The number of rows returned by the base query.

        Raises:
            DataSourceError: If ``query`` or ``engine`` is missing.
        """
        from sqlalchemy import text

        if self._engine is None or not self.query:
            raise DataSourceError(
                "SQLAlchemySource requires a 'query' and 'engine' to count documents",
                source="sqlalchemy",
            )

        self._ensure_safe()
        count_query = f"SELECT COUNT(*) FROM ({self.query}) AS count_query"
        with self._engine.connect() as conn:
            stmt = text(count_query)
            result = conn.execute(stmt)
            row = result.fetchone()
            return row[0] if row else 0

    def _ensure_safe(self) -> None:
        """Check a legacy (policy ``None``) query once, before it first runs.

        Raises:
            UnsafeQueryError: If the query is not a safe single SELECT.
        """
        if self._safe_checked:
            return
        check_query(
            self.query,
            getattr(self._engine, "dialect", None),
            allow_free_query=None,
            source="sqlalchemy",
            warn=False,
        )
        self._safe_checked = True

    def preview(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return the first rows of the query, never more than ``preview_limit``.

        Args:
            limit: Rows wanted; defaults to and is capped by
                ``safety.preview_limit`` (100 without safety settings).

        Returns:
            Up to ``limit`` rows as documents.

        Raises:
            ValueError: If ``limit`` is lower than 1.
        """
        from sqlalchemy import text

        self._ensure_safe()
        cap = self.safety.preview_limit if self.safety else DEFAULT_PREVIEW_LIMIT
        count = cap if limit is None else min(limit, cap)
        if count < 1:
            raise ValueError("preview limit must be >= 1")
        base = self.query.strip().rstrip(";")
        with self._engine.connect() as conn:
            result = conn.execute(
                text(f"SELECT * FROM ({base}) AS _whoosh_preview LIMIT {int(count)}")
            )
            columns = list(result.keys())
            return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this source.

        Returns:
            A dictionary with keys ``type``, ``query``,
            ``incremental_field``, ``id_field``, and ``dialect``.
        """
        return {
            "type": "sqlalchemy",
            "query": redact(self.query),
            "incremental_field": self.incremental_field,
            "id_field": self.id_field,
            "dialect": getattr(self._engine.dialect, "name", "unknown"),
            "sample_size": self.sample_size,
        }

    def __repr__(self) -> str:
        """Return a representation without the query text or credentials.

        Returns:
            A string such as ``SQLAlchemySource(name='sqlalchemy:SELECT ...')``.
        """
        return f"SQLAlchemySource(name={self.name!r})"

    async def adiscover_schema(self) -> Schema:
        """Async equivalent of :meth:`discover_schema` via ``asyncio.to_thread``.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            query's result columns.
        """
        return await asyncio.to_thread(self.discover_schema)

    async def aiter_documents(self) -> AsyncIterator[Document]:
        """Stream documents from a worker thread, a chunk at a time.

        Yields:
            Document dictionaries, one per non-deleted row.
        """
        async for doc in iter_in_thread(self.iter_documents()):
            yield doc

    async def astream_batches(self, batch_size: int = 1000) -> AsyncIterator[list[dict[str, Any]]]:
        """Stream batches from a worker thread, one batch at a time.

        Args:
            batch_size: Maximum number of rows per batch.

        Yields:
            Lists of document dictionaries, each list containing at
            most ``batch_size`` items.
        """
        async for batch in iter_in_thread(self.stream_batches(batch_size), chunk_size=1):
            yield batch
