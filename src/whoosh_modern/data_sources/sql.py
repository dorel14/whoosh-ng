"""SQL DataSource implementation with GROUP BY, JOIN, incremental support,
and connection pooling.

Author: dorel14
Version: 3.1.0
"""

import asyncio
import logging
import re
import sqlite3
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from datetime import datetime
from typing import Any

from whoosh.fields import Schema
from whoosh_modern.data_sources._async_bridge import iter_in_thread
from whoosh_modern.data_sources.changes import Change, split_soft_deleted
from whoosh_modern.data_sources.contract import ValidationReport, check_fields
from whoosh_modern.data_sources.secrets import redact, resolve_secrets
from whoosh_modern.data_sources.sql_safety import (
    DEFAULT_PREVIEW_LIMIT,
    SQLSafety,
    check_query,
    configure_connection,
    dbapi_dialect,
    install_engine_safety,
    validate_select_only,
    warn_free_query,
)
from whoosh_modern.exceptions import DataSourceError, SchemaDiscoveryError
from whoosh_modern.schema_discovery import SchemaDiscovery

logger = logging.getLogger(__name__)

Document = Mapping[str, Any]

_IDENTIFIER_PART = r"[A-Za-z_][A-Za-z0-9_]*"
# Allowlist, not a blacklist: only plain ASCII names (optionally schema.table) can
# reach generated SQL. Unicode is refused on purpose (homoglyph tricks); re.ASCII
# plus fullmatch also rejects a trailing newline.
_IDENTIFIER_RE = re.compile(_IDENTIFIER_PART, re.ASCII)
_QUALIFIED_RE = re.compile(rf"{_IDENTIFIER_PART}\.{_IDENTIFIER_PART}", re.ASCII)


def _validate_identifier(
    name: str, *, allow_schema: bool = False, kind: str = "identifier"
) -> None:
    """Validate that an identifier is safe for SQL interpolation.

    Only ``[A-Za-z_][A-Za-z0-9_]*`` is accepted, or two such parts joined by
    a dot (``schema.table``) when ``allow_schema`` is true. Everything else
    (spaces, quotes, comments, semicolons, parentheses, unicode, empty
    strings) is rejected.

    Args:
        name: The identifier to validate.
        allow_schema: Accept ``schema.table`` in addition to a plain name.
        kind: What the identifier designates, used in the error message.

    Raises:
        DataSourceError: If the identifier is not a string or not allowed.
    """
    if not isinstance(name, str) or not name:
        raise DataSourceError(f"Invalid {kind}: {name!r} (empty or not a string)")
    if _IDENTIFIER_RE.fullmatch(name):
        return
    if allow_schema and _QUALIFIED_RE.fullmatch(name):
        return
    raise DataSourceError(
        f"Invalid {kind}: {name[:80]!r}; use letters, digits and underscores"
        + (" (optionally schema.table)" if allow_schema else ""),
        field=name[:80],
    )


def quote_identifier(name: str, dialect: Any = None) -> str:
    """Validate then quote an identifier (or ``schema.table``) for SQL.

    With a SQLAlchemy dialect the dialect's own quoting rules apply
    (quotes only when needed: reserved words, mixed case). Without one,
    each part is wrapped in standard double quotes, or backticks for MySQL
    dialect names.

    Args:
        name: Plain identifier or ``schema.table``.
        dialect: Optional SQLAlchemy dialect, or a dialect name string.

    Returns:
        The quoted identifier, safe to interpolate.

    Raises:
        DataSourceError: If ``name`` is not an allowed identifier.
    """
    _validate_identifier(name, allow_schema=True)
    preparer = getattr(dialect, "identifier_preparer", None)
    if preparer is not None:
        return ".".join(preparer.quote(part) for part in name.split("."))
    dialect_name = dialect if isinstance(dialect, str) else getattr(dialect, "name", "")
    quote = "`" if str(dialect_name).startswith(("mysql", "mariadb")) else '"'
    return ".".join(f"{quote}{part}{quote}" for part in name.split("."))


def _dbapi_dialect_name(connection: Any) -> str:
    """Guess the SQL dialect name of a DB-API connection from its module.

    Args:
        connection: A DB-API connection or engine.

    Returns:
        ``"mysql"`` for MySQL drivers, otherwise an empty string.
    """
    module = type(connection).__module__.lower()
    return "mysql" if any(m in module for m in ("mysql", "mariadb")) else ""


def _paramstyle(connection: Any) -> str:
    """Return the DB-API ``paramstyle`` of a connection's driver.

    A SQLAlchemy ``raw_connection()`` is unwrapped to its driver connection.

    Args:
        connection: A DB-API connection.

    Returns:
        The driver module's ``paramstyle`` (``"qmark"`` when unknown).
    """
    import sys

    conn = getattr(connection, "dbapi_connection", None) or connection
    module = sys.modules.get(type(conn).__module__.split(".")[0])
    return getattr(module, "paramstyle", "qmark")


def open_connection(connection: Any, safety: SQLSafety | None = None) -> Any:
    """Turn a connection string into a DB-API connection.

    Non-string values are returned unchanged. ``sqlite:///path``, a bare
    ``:memory:`` and plain paths ending in ``.db``, ``.sqlite`` or
    ``.sqlite3`` are opened with :mod:`sqlite3` (shareable between threads,
    as :class:`SQLSource` reads from worker threads). Any other URL goes
    through SQLAlchemy ``create_engine(url).raw_connection()``.

    With ``safety``, the connections this function opens (never one passed
    in) are put in read-only mode with the configured timeouts.

    Args:
        connection: A DB-API connection, an engine, or a string.
        safety: Optional :class:`~whoosh_modern.data_sources.sql_safety.SQLSafety`.

    Returns:
        An object exposing ``cursor()``.

    Raises:
        DataSourceError: If the string is empty or SQLAlchemy is missing
            for a non-SQLite URL.
        SecretResolutionError: If a ``${env:VAR}`` or ``${keyring:...}``
            reference in the string cannot be resolved.
    """
    if not isinstance(connection, str):
        return connection
    target = connection.strip()
    if not target:
        raise DataSourceError("SQL connection string is empty")
    lowered = target.lower()
    is_file = target == ":memory:" or lowered.endswith((".db", ".sqlite", ".sqlite3"))
    # A SQLite path is not a URL: substitute secrets without percent-encoding.
    target = resolve_secrets(target, encode=not (is_file or lowered.startswith("sqlite:")))
    if lowered.startswith("sqlite:"):
        path = target[len("sqlite:") :]
        if path.startswith("//"):
            path = path[2:]
            # sqlite:///rel.db -> "rel.db"; sqlite:////abs.db -> "/abs.db"
            path = path[1:] if path.startswith("/") else path
        return _safe_sqlite(path or ":memory:", safety)
    if is_file:
        return _safe_sqlite(target, safety)
    try:
        from sqlalchemy import create_engine
    except ImportError as exc:
        raise DataSourceError(
            "Opening a non-SQLite connection URL requires SQLAlchemy: "
            "pip install 'whoosh-ng[models]' (or pip install sqlalchemy)"
        ) from exc
    engine = create_engine(target)
    if safety is not None:
        install_engine_safety(engine, safety)
    return engine.raw_connection()


def _safe_sqlite(path: str, safety: SQLSafety | None) -> sqlite3.Connection:
    """Open a SQLite file shareable between threads, applying ``safety``."""
    conn = sqlite3.connect(path, check_same_thread=False)
    if safety is not None:
        try:
            configure_connection(conn, "sqlite", safety)
        except Exception:
            conn.close()
            raise
    return conn


class _ConnectionPool:
    """Simple connection pool for SQLite or DB-API 2.0 connections.

    Maintains a small list of reusable connections to avoid the overhead
    of creating a new connection per operation. When the pool is empty
    a new connection is created from the base connection (if supported)
    or the singleton connection is returned.

    Args:
        connection: A DB-API 2.0 connection or a factory object that
            supports ``connect()``.
        max_size: Maximum number of idle connections to retain in the
            pool.
    """

    def __init__(self, connection: Any, max_size: int = 5) -> None:
        self._connection = connection
        self._max_size = max_size
        self._available: list[Any] = [connection]

    def acquire(self) -> Any:
        """Acquire a connection from the pool.

        Returns:
            A usable connection, either from the pool or newly created.
        """
        if self._available:
            return self._available.pop()
        if hasattr(self._connection, "connect"):
            return self._connection.connect()
        return self._connection

    def release(self, connection: Any) -> None:
        """Release a connection back to the pool.

        Args:
            connection: The connection to return to the pool. If the
                pool is at capacity the connection is silently
                discarded.
        """
        if len(self._available) < self._max_size:
            self._available.append(connection)

    def close_all(self, *, keep_base: bool = False) -> None:
        """Close all pooled connections.

        Args:
            keep_base: Leave the base connection given to the pool open
                (it belongs to the caller); only the connections the pool
                created are closed.
        """
        while self._available:
            conn = self._available.pop()
            if keep_base and conn is self._connection:
                continue
            if hasattr(conn, "close"):
                conn.close()


class SQLSource:
    """SQL data source implementing the DataSource protocol.

    Executes a user-provided SQL query and yields each row as a
    document. Supports optional incremental syncing, connection
    pooling, and both sync and async iteration.

    Args:
        connection: A DB-API 2.0 connection or a SQLAlchemy-style
            engine that supports ``cursor()``.
        query: SQL ``SELECT`` statement whose results are iterated.
        incremental_field: Optional column name used for incremental
            syncs.
        id_field: Optional column name that uniquely identifies a
            document.
        pool_size: Maximum number of connections in the internal pool.
        owns_connection: Whether the source opened ``connection`` itself;
            only then does :meth:`close` close it. A connection passed in by
            the caller stays open.
        deleted_column: Optional soft-delete column (a flag or a
            ``deleted_at`` timestamp). Rows where it is truthy are skipped
            by :meth:`iter_documents`, :meth:`stream_batches` and
            :meth:`iter_changes`, and reported as deletions by
            :meth:`iter_change_events`. Requires ``id_field``.
        safety: Optional :class:`~whoosh_modern.data_sources.sql_safety.SQLSafety`
            applied to ``connection`` (read-only mode, timeouts). Not applied
            by default to a connection passed in; connections opened from a
            configuration string always get it.
        allow_free_query: Policy for the free ``query`` text. ``None``
            (default) warns with ``DeprecationWarning`` that it will need
            ``True``; ``False`` refuses it; ``True`` allows it. The query must
            be a single read-only ``SELECT`` (checked with sqlglot, extra
            ``sql``) except when the policy is ``None`` and sqlglot is absent.
    """

    def __init__(
        self,
        connection: Any,
        query: str,
        incremental_field: str | None = None,
        id_field: str | None = None,
        pool_size: int = 5,
        owns_connection: bool = False,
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
        self._policy = policy
        self._safe_checked = False
        if policy is None:
            # Legacy use: the text is checked on first use, so that validate()
            # can still report a bad query instead of the constructor raising.
            warn_free_query(stacklevel=3)
        else:
            check_query(query, dbapi_dialect(connection), allow_free_query=policy, source="sql")
            self._safe_checked = True
        if safety is not None and not owns_connection:
            configure_connection(connection, dbapi_dialect(connection), safety)
        self.safety = safety
        self.deleted_column = deleted_column
        self.connection = connection
        self.query = query
        self.incremental_field = incremental_field
        self.id_field = id_field
        self.pool_size = pool_size
        # True when the source opened ``connection`` itself (from a
        # connection string): only then does close() close it.
        self.owns_connection = owns_connection
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self.last_sync_value: Any = None
        self._schema: Schema | None = None
        self._pool: _ConnectionPool | None = None
        self._columns: list[str] | None = None
        self._compiled_mapper: Any = None

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            ``sql:`` followed by the first 50 characters of the query, with
            secrets masked.
        """
        return f"sql:{redact(self.query[:50])}"

    def health_check(self) -> bool:
        """Return True if the database connection is healthy.

        Returns:
            ``True`` if a trivial ``SELECT 1`` succeeds, ``False``
            otherwise.
        """
        try:
            cursor = self.connection.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
            return True
        except Exception:
            return False

    def validate(self) -> ValidationReport:
        """Check the query, the connection and the id/incremental columns.

        Runs the query once with ``LIMIT 0``: no row is read.

        Returns:
            The :class:`ValidationReport`; it never raises.
        """
        report = ValidationReport(self.name)
        if not report.add("query_set", bool(self.query and self.query.strip()), "'query' is empty"):
            return report
        if not report.add("connection", self.connection is not None, "'connection' is required"):
            return report
        try:
            validate_select_only(self.query, dbapi_dialect(self.connection))
        except (ImportError, DataSourceError) as e:
            report.add("query_select", False, str(e), field="query")
            return report
        try:
            cursor = self.connection.cursor()
            cursor.execute(self._append_limit_zero(self.query))
            columns = [d[0] for d in cursor.description] if cursor.description else []
        except Exception as e:
            report.add("query_runs", False, f"Query failed: {e}", field="query")
            return report
        report.add("query_runs", True)
        check_fields(
            report,
            columns,
            id_field=self.id_field,
            incremental=self.incremental_field,
        )
        if self.deleted_column is not None:
            check_fields(report, columns, id_field=self.deleted_column)
        return report

    def get(self, doc_id: Any) -> Document | None:
        """Return the row whose ``id_field`` equals ``doc_id``.

        Wraps the query in a subquery filtered on ``<id_field> = ?``.

        Args:
            doc_id: Identifier value.

        Returns:
            The row as a document, or ``None`` if there is none (or it is
            soft-deleted).

        Raises:
            DataSourceError: If ``id_field`` is not set.
        """
        if not self.id_field:
            raise DataSourceError("get() requires id_field to be set", source=self.name)
        self._ensure_safe()
        base = self.query.strip().rstrip(";")
        column = quote_identifier(self.id_field, _dbapi_dialect_name(self.connection))
        cursor = self.connection.cursor()
        cursor.execute(f"SELECT * FROM ({base}) AS _whoosh_get WHERE {column} = ?", (doc_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        doc = dict(zip(self._cursor_columns(cursor), row, strict=True))
        return None if self._is_deleted(doc) else doc

    def close(self) -> None:
        """Close the connections the source opened.

        The extra connections created by the pool are always closed.
        ``connection`` is closed only when the source opened it
        (``owns_connection=True``, as when a configuration gives a
        connection string); a connection passed in by the caller stays
        open and remains the caller's to close. Safe to call more than once.
        """
        if self._pool is not None:
            self._pool.close_all(keep_base=not self.owns_connection)
            self._pool = None
        if not self.owns_connection:
            return
        close = getattr(self.connection, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                logger.debug("SQLSource.close: connection already closed", exc_info=True)

    def _ensure_safe(self) -> None:
        """Check a legacy (policy ``None``) query once, before it first runs.

        Raises:
            UnsafeQueryError: If the query is not a safe single SELECT.
        """
        if self._safe_checked:
            return
        check_query(
            self.query,
            dbapi_dialect(self.connection),
            allow_free_query=None,
            source="sql",
            warn=False,
        )
        self._safe_checked = True

    def _get_connection(self) -> Any:
        """Get a connection, using the pool if available.

        Lazily initialises the internal :class:`_ConnectionPool` on
        first call.

        Returns:
            A connection obtained from the pool.
        """
        if self._pool is None:
            self._pool = _ConnectionPool(self.connection, max_size=self.pool_size)
        return self._pool.acquire()

    def _get_columns(self) -> list[str]:
        """Get column names from the query result, cached.

        Returns:
            A list of column name strings extracted from the cursor
            description.
        """
        if self._columns is not None:
            return self._columns

        self._ensure_safe()
        cursor = self.connection.cursor()
        cursor.execute(self.query)
        self._columns = [desc[0] for desc in cursor.description] if cursor.description else []
        return self._columns

    def _cursor_columns(self, cursor: Any) -> list[str]:
        """Read the column names of an executed cursor and refresh the cache.

        The rows of a cursor always match its own description, even when the
        table gained or lost columns since the names were first cached.

        Args:
            cursor: A cursor whose query has been executed.

        Returns:
            The column names, in row order.
        """
        if not cursor.description:
            return self._get_columns()
        columns = [desc[0] for desc in cursor.description]
        if columns != self._columns:
            self._columns = columns
            self._compiled_mapper = None
        return columns

    def compile_mapper(self) -> Any:
        """Return a compiled document mapper for this source.

        Pre-computes column names for fast row-to-doc mapping.

        Returns:
            A callable that accepts a raw database row (tuple/list)
            and returns a dictionary mapping column names to values.
        """
        if self._compiled_mapper is not None:
            return self._compiled_mapper

        columns = self._get_columns()

        def mapper(row: Any) -> dict[str, Any]:
            return dict(zip(columns, row, strict=True))

        self._compiled_mapper = mapper
        return self._compiled_mapper

    def discover_schema(self) -> Schema:
        """Discover schema from query result metadata.

        Applies ``LIMIT 0`` to the query for fast metadata-only
        introspection, then uses :class:`SchemaDiscovery` to infer
        Whoosh field types from the column descriptions.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            query's column metadata.

        Raises:
            DataSourceError: If the incremental field is invalid or
                not found in the query results.
            SchemaDiscoveryError: If duplicate column names are
                detected.
        """
        self._ensure_safe()
        schema_query = self.query.rstrip(";")
        if not schema_query.upper().endswith("LIMIT"):
            schema_query = self._append_limit_zero(schema_query)

        cursor = self.connection.cursor()
        cursor.execute(schema_query)
        columns = [(desc[0], desc[1]) for desc in cursor.description] if cursor.description else []

        seen_names: set[str] = set()
        for col_name, _ in columns:
            if col_name in seen_names:
                raise SchemaDiscoveryError(
                    f"Duplicate column name: {col_name}",
                    field=col_name,
                )
            seen_names.add(col_name)

        if self.incremental_field:
            column_names = {col_name for col_name, _ in columns}
            if self.incremental_field not in column_names:
                raise DataSourceError(
                    f"Incremental field {self.incremental_field!r} not found in query results",
                    field=self.incremental_field,
                )
            _validate_identifier(self.incremental_field)

        self._schema = SchemaDiscovery.from_result_set(
            columns, overrides=self.overrides, exclude=self.exclude
        )
        return self._schema

    @staticmethod
    def _append_limit_zero(query: str) -> str:
        """Append LIMIT 0 to a query for metadata-only introspection.

        Args:
            query: The original SQL query string.

        Returns:
            The query with `` LIMIT 0`` appended, stripped of any
            trailing semicolon.
        """
        stripped = query.rstrip().rstrip(";").strip()
        return f"{stripped} LIMIT 0"

    def iter_documents(self) -> Iterator[Document]:
        """Yield documents from the SQL query result.

        Yields:
            Document dictionaries, one per row in the result set.
        """
        self._ensure_safe()
        cursor = self.connection.cursor()
        cursor.execute(self.query)
        columns = self._cursor_columns(cursor)

        for row in cursor:
            doc = dict(zip(columns, row, strict=True))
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
        """Yield documents from the SQL query result in batches.

        Uses fetchmany() for efficient batch reading from the database.

        Args:
            batch_size: Maximum number of rows per batch.

        Yields:
            Lists of document dictionaries, each list containing at
            most ``batch_size`` items.
        """
        self._ensure_safe()
        cursor = self.connection.cursor()
        cursor.execute(self.query)
        columns = self._cursor_columns(cursor)

        while True:
            rows = cursor.fetchmany(batch_size)
            if not rows:
                break
            batch = [dict(zip(columns, row, strict=True)) for row in rows]
            batch = [doc for doc in batch if not self._is_deleted(doc)]
            if batch:
                yield batch

    def iter_changes(self, since: datetime) -> Iterator[Document]:
        """Yield documents changed since a timestamp.

        Soft-deleted rows (see ``deleted_column``) are skipped; use
        :meth:`iter_change_events` to receive them as deletions.

        Args:
            since: A ``datetime`` value to compare against the
                ``incremental_field``.

        Yields:
            Changed, non-deleted document dictionaries.

        Raises:
            DataSourceError: If the incremental field is not found in the
                schema.
        """
        for row in self._iter_changed_rows(since):
            if not self._is_deleted(row):
                yield row

    def iter_change_events(self, since: datetime) -> Iterator[Change]:
        """Yield upsert and delete events since a timestamp.

        A changed row whose ``deleted_column`` is truthy becomes a
        delete event keyed by ``id_field``; any other changed row becomes
        an upsert. Soft deletes must update ``incremental_field`` so that
        the row is picked up.

        Args:
            since: A ``datetime`` value to compare against the
                ``incremental_field``.

        Yields:
            :class:`~whoosh_modern.data_sources.changes.Change` events.

        Raises:
            DataSourceError: If the incremental field is not found in the
                schema.
        """
        for row in self._iter_changed_rows(since):
            if self.deleted_column is None:
                yield Change.upsert(row, row.get(self.id_field) if self.id_field else None)
            else:
                yield split_soft_deleted(row, self.deleted_column, self.id_field)

    def _iter_changed_rows(self, since: datetime) -> Iterator[dict[str, Any]]:
        """Yield every row changed since a timestamp, deleted or not.

        Wraps the base query in a subquery filtered on
        ``<incremental_field> > ?``, so base queries ending in
        ``ORDER BY``, ``LIMIT`` or ``GROUP BY`` stay valid.

        Args:
            since: A ``datetime`` value to compare against the
                ``incremental_field``.

        Yields:
            Document dictionaries whose ``incremental_field`` value
            is greater than ``since``.

        Raises:
            DataSourceError: If the incremental field is not set or
                not found in the schema.
        """
        if not self.incremental_field:
            return

        schema = self.discover_schema()
        field_names = {name for name, _ in schema.items()}
        if self.incremental_field not in field_names:
            raise DataSourceError(
                f"Incremental field {self.incremental_field!r} not found in schema",
                field=self.incremental_field,
            )
        _validate_identifier(self.incremental_field)

        self._ensure_safe()
        cursor = self.connection.cursor()
        style = _paramstyle(self.connection)
        base = self.query.strip().rstrip(";")
        if style in ("format", "pyformat"):
            base = base.replace("%", "%%")  # a literal % would read as a placeholder
        placeholder = {"qmark": "?", "numeric": ":1", "named": ":since"}.get(style, "%s")
        params: Any = {"since": since} if style == "named" else (since,)
        column = quote_identifier(self.incremental_field, _dbapi_dialect_name(self.connection))
        query = f"SELECT * FROM ({base}) AS _whoosh_changes WHERE {column} > {placeholder}"
        if isinstance(since, datetime) and type(self.connection).__module__.startswith("sqlite3"):
            # Same text as sqlite3's default adapter, deprecated since Python 3.12.
            params = (since.isoformat(" "),)
        cursor.execute(query, params)
        columns = self._cursor_columns(cursor)

        for row in cursor:
            yield dict(zip(columns, row, strict=True))

    def document_count(self) -> int:
        """Return total document count.

        Wraps the query in ``SELECT COUNT(*) FROM (...)``.

        Returns:
            The number of rows returned by the base query.
        """
        self._ensure_safe()
        cursor = self.connection.cursor()
        base = self.query.strip().rstrip(";")
        cursor.execute(f"SELECT COUNT(*) FROM ({base}) AS _whoosh_count")
        result = cursor.fetchone()
        return result[0] if result else 0

    def preview(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return the first rows of the query, never more than ``preview_limit``.

        Args:
            limit: Rows wanted; defaults to ``safety.preview_limit`` (100 when
                no safety settings are set) and is capped by it.

        Returns:
            Up to ``limit`` rows as documents.

        Raises:
            ValueError: If ``limit`` is lower than 1.
        """
        cap = self.safety.preview_limit if self.safety else DEFAULT_PREVIEW_LIMIT
        self._ensure_safe()
        count = cap if limit is None else min(limit, cap)
        if count < 1:
            raise ValueError("preview limit must be >= 1")
        base = self.query.strip().rstrip(";")
        cursor = self.connection.cursor()
        cursor.execute(f"SELECT * FROM ({base}) AS _whoosh_preview LIMIT {int(count)}")
        columns = self._cursor_columns(cursor)
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]

    async def adiscover_schema(self) -> Schema:
        """Async equivalent of :meth:`discover_schema` via ``asyncio.to_thread``.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            query's column metadata.
        """
        return await asyncio.to_thread(self.discover_schema)

    async def aiter_documents(self) -> AsyncIterator[Document]:
        """Stream documents from a worker thread, a chunk at a time.

        Yields:
            Document dictionaries, one per row in the result set.
        """
        async for doc in iter_in_thread(self.iter_documents()):
            yield doc

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this source.

        Returns:
            A dictionary with keys ``type``, ``query``,
            ``incremental_field``, ``id_field``, and ``pool_size``.
        """
        return {
            "type": "sql",
            "query": redact(self.query),
            "incremental_field": self.incremental_field,
            "id_field": self.id_field,
            "pool_size": self.pool_size,
        }

    def __repr__(self) -> str:
        """Return a representation without the query text or credentials.

        Returns:
            A string such as ``SQLSource(name='sql:ab12...')``.
        """
        return f"SQLSource(name={self.name!r}, incremental_field={self.incremental_field!r})"
