"""SQL safety for data sources: SELECT-only validation, read-only sessions, timeouts.

A SQL query typed into a user interface or an API is untrusted input. This
module provides three layers of defence, each useful on its own:

1. :func:`validate_select_only` parses the text with ``sqlglot`` (never with a
   regular expression) and accepts exactly one ``SELECT`` or
   ``WITH ... SELECT`` statement, with no data-modifying node anywhere and no
   call to a dangerous function (file reads, extension loading, ...).
2. Read-only sessions: :func:`configure_connection` and
   :func:`install_engine_safety` put SQLite, PostgreSQL and MySQL sessions in
   read-only mode, so a query that slipped through still cannot write.
3. Timeouts: ``busy_timeout`` plus a progress handler on SQLite,
   ``statement_timeout`` on PostgreSQL, ``max_execution_time`` on MySQL.

``sqlglot`` is an optional dependency (the ``sql`` extra) and is imported only
when a query is validated. The Whoosh core never imports it.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import logging
import math
import threading
import time
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from whoosh_modern.data_sources.errors import DataSourceSecurityError, UnsafeQueryError

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_PREVIEW_LIMIT",
    "FORBIDDEN_FUNCTIONS",
    "SQLSafety",
    "check_query",
    "configure_connection",
    "dbapi_dialect",
    "install_engine_safety",
    "normalize_dialect",
    "validate_select_only",
    "warn_free_query",
]

DEFAULT_PREVIEW_LIMIT = 100

_SQLGLOT_HINT = "SQL query validation needs sqlglot: pip install 'whoosh-ng[sql]'"

#: Functions refused anywhere in a query: file system access, code or
#: extension loading, queries run from strings, locks, and deliberate stalls.
FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        # SQLite
        "load_extension",
        "readfile",
        "writefile",
        "edit",
        "fts3_tokenizer",
        # PostgreSQL
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_ls_logdir",
        "pg_ls_waldir",
        "pg_stat_file",
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "set_config",
        "nextval",
        "setval",
        "lo_import",
        "lo_export",
        "lo_get",
        "lo_put",
        "lo_from_bytea",
        "lo_create",
        "lo_creat",
        "lo_open",
        "lo_unlink",
        "loread",
        "lowrite",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "dblink_connect_u",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "query_to_xmlschema",
        "cursor_to_xml",
        "table_to_xml",
        "schema_to_xml",
        "database_to_xml",
        # MySQL / MariaDB
        "load_file",
        "sleep",
        "benchmark",
        "get_lock",
        "release_lock",
        "release_all_locks",
        "sys_exec",
        "sys_eval",
        # SQL Server / DuckDB style table functions
        "xp_cmdshell",
        "openrowset",
        "opendatasource",
        "openquery",
        "read_csv",
        "read_csv_auto",
        "read_parquet",
        "read_json",
        "read_text",
        "glob",
    }
)

# Node class names refused anywhere in the tree. Looked up by name so that a
# sqlglot version lacking one of them does not break the import.
_FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Merge",
    "Create",
    "Drop",
    "Alter",
    "AlterColumn",
    "AlterRename",
    "Command",
    "Copy",
    "Attach",
    "Detach",
    "Pragma",
    "Set",
    "SetItem",
    "Use",
    "Grant",
    "Revoke",
    "TruncateTable",
    "Into",
    "Lock",
    "Transaction",
    "Commit",
    "Rollback",
    "Analyze",
    "LoadData",
    "Kill",
    "Refresh",
    "Describe",
    "Show",
    "Declare",
    "Call",
    "Execute",
)

# Tokens that mean file output or writing, kept as a second line of defence
# in case a dialect parses them into something unexpected.
_FORBIDDEN_TOKENS = frozenset({"OUTFILE", "DUMPFILE", "INTO"})
# Token types whose text is data (a string or a quoted name), not a keyword.
_LITERAL_TOKEN_TYPES = frozenset(
    {
        "STRING",
        "NATIONAL_STRING",
        "BIT_STRING",
        "HEX_STRING",
        "BYTE_STRING",
        "RAW_STRING",
        "IDENTIFIER",
    }
)

_DIALECT_ALIASES = {
    "": "",
    "sqlite": "sqlite",
    "sqlite3": "sqlite",
    "postgres": "postgres",
    "postgresql": "postgres",
    "psycopg": "postgres",
    "psycopg2": "postgres",
    "asyncpg": "postgres",
    "mysql": "mysql",
    "mariadb": "mysql",
}


def normalize_dialect(name: Any) -> str:
    """Map a dialect name or SQLAlchemy dialect to ``sqlite``/``postgres``/``mysql``.

    Args:
        name: A name such as ``"postgresql"``, a SQLAlchemy dialect object, or
            ``None``.

    Returns:
        The canonical name, or ``""`` when it is unknown (generic SQL).
    """
    raw = name if isinstance(name, str) else getattr(name, "name", "") or ""
    return _DIALECT_ALIASES.get(str(raw).lower().split("+")[0], "")


_MAX_PROXY_DEPTH = 4
"""Levels of ``dbapi_connection`` wrappers followed by :func:`dbapi_dialect`."""


def dbapi_dialect(connection: Any) -> str:
    """Guess the dialect of a DB-API connection from its driver module.

    Args:
        connection: A DB-API connection (or a pool proxy around one).

    Returns:
        ``"sqlite"``, ``"postgres"``, ``"mysql"`` or ``""`` if unknown.
    """
    # Pool proxies wrap the driver connection in ``dbapi_connection``. Follow
    # at most a few levels: a mock or a proxy that builds a new object on
    # every attribute access would otherwise recurse forever.
    seen: set[int] = set()
    current = connection
    for _ in range(_MAX_PROXY_DEPTH):
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        module = type(current).__module__.lower()
        if "sqlite" in module:
            return "sqlite"
        if any(m in module for m in ("psycopg", "asyncpg", "pg8000")):
            return "postgres"
        if any(m in module for m in ("mysql", "mariadb")):
            return "mysql"
        current = getattr(current, "dbapi_connection", None)
    return ""


def _load_sqlglot() -> Any:
    """Import sqlglot or raise an ImportError with the install hint."""
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError as exc:
        raise ImportError(_SQLGLOT_HINT) from exc
    return sqlglot, exp


def _forbidden_classes(exp: Any) -> tuple[type, ...]:
    """Resolve ``_FORBIDDEN_NODE_NAMES`` against the installed sqlglot."""
    return tuple(c for n in _FORBIDDEN_NODE_NAMES if isinstance(c := getattr(exp, n, None), type))


def validate_select_only(sql: str, dialect: Any = None) -> None:
    """Check that ``sql`` is one read-only ``SELECT`` statement.

    The text is parsed with sqlglot (comments and string literals are handled
    by the parser, so ``'a;b'`` and ``/* ; DROP */`` are not mistaken for
    statements). Accepted: a single ``SELECT``, ``WITH ... SELECT`` or set
    operation (``UNION``, ...) of selects. Refused: several statements, any
    other root, any DML/DDL/``SELECT INTO``/``COPY``/``ATTACH``/``PRAGMA``
    node anywhere (also inside a CTE or a subquery), ``FOR UPDATE`` locks, and
    any call to a function of :data:`FORBIDDEN_FUNCTIONS`.

    Args:
        sql: The SQL text.
        dialect: ``"sqlite"``, ``"postgres"``, ``"mysql"``, a SQLAlchemy
            dialect, or ``None`` for generic SQL.

    Raises:
        ImportError: If sqlglot (the ``sql`` extra) is not installed.
        UnsafeQueryError: If the query is not a safe single SELECT, or cannot
            be parsed. Its ``code`` is ``"unsafe_sql"``.
    """
    sqlglot, exp = _load_sqlglot()
    if not isinstance(sql, str) or not sql.strip():
        raise UnsafeQueryError("The SQL query is empty")
    name = normalize_dialect(dialect) or None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            statements = [s for s in sqlglot.parse(sql, read=name) if s is not None]
            tokens = sqlglot.tokenize(sql, read=name)
    except Exception as exc:
        raise UnsafeQueryError(f"The SQL query cannot be parsed: {str(exc)[:200]}") from exc
    if not statements:
        raise UnsafeQueryError("The SQL query contains no statement")
    if len(statements) > 1:
        raise UnsafeQueryError(
            f"Exactly one SQL statement is allowed, got {len(statements)}",
        )
    root = statements[0]
    while isinstance(root, exp.Subquery | exp.Paren):
        root = root.this
    set_op = getattr(exp, "SetOperation", None) or exp.Union
    if not isinstance(root, exp.Select | exp.Values | set_op):
        raise UnsafeQueryError(
            f"Only SELECT queries are allowed, got {type(root).__name__.upper()}",
        )

    forbidden = _forbidden_classes(exp)
    for node in statements[0].walk():
        if isinstance(node, forbidden):
            raise UnsafeQueryError(
                f"{type(node).__name__.upper()} is not allowed in a read-only query",
            )
        if isinstance(node, exp.Func):
            fname = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            # Last component of a qualified name, case-folded: pg_catalog.PG_READ_FILE.
            fname = str(fname).rsplit(".", 1)[-1].strip('"`[] ').casefold()
            if fname in FORBIDDEN_FUNCTIONS:
                raise UnsafeQueryError(f"The function {fname}() is not allowed")
    for token in tokens:
        if (
            token.text.upper() in _FORBIDDEN_TOKENS
            and token.token_type.name not in _LITERAL_TOKEN_TYPES
        ):
            raise UnsafeQueryError(f"{token.text.upper()} is not allowed in a read-only query")


@dataclass(frozen=True)
class SQLSafety:
    """Safety settings for the connections a SQL source opens.

    Build one from ``DataSourceConfig.options`` (or the ``options`` of the
    YAML/JSON configuration) with :meth:`from_options`.

    Attributes:
        read_only: Put each session in read-only mode.
        statement_timeout_ms: Longest time one statement may run, in
            milliseconds; ``None`` means no limit.
        busy_timeout_ms: SQLite only: how long to wait for a locked database.
        preview_limit: Row cap of ``preview()``.
        allow_free_query: Policy for free SQL text. ``None`` (the legacy
            default of direct Python use) allows it with a
            ``DeprecationWarning``; ``True`` allows it explicitly; ``False``
            refuses it (the setting for Studio and API paths).
    """

    read_only: bool = True
    statement_timeout_ms: int | None = None
    busy_timeout_ms: int = 5000
    preview_limit: int = DEFAULT_PREVIEW_LIMIT
    allow_free_query: bool | None = None

    def __post_init__(self) -> None:
        """Validate the numeric settings.

        Raises:
            ValueError: If a duration is negative or ``preview_limit`` is lower than 1.
        """
        timeout = self.statement_timeout_ms
        if timeout is not None:
            if isinstance(timeout, bool) or not isinstance(timeout, int | float):
                raise ValueError("statement_timeout_ms must be a number (or None for no limit)")
            if timeout <= 0:
                raise ValueError("statement_timeout_ms must be positive (or None for no limit)")
            # Round up: 0.5 must never become 0, which means "no limit".
            object.__setattr__(self, "statement_timeout_ms", math.ceil(timeout))
        if self.busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be >= 0")
        if self.preview_limit < 1:
            raise ValueError("preview_limit must be >= 1")

    @classmethod
    def from_options(cls, options: Mapping[str, Any] | None) -> SQLSafety:
        """Read the safety keys of a free-form ``options`` mapping.

        Unknown keys are ignored (the mapping is shared with other settings).

        Args:
            options: ``DataSourceConfig.options`` or similar; may be ``None``.

        Returns:
            The settings, with defaults for missing keys.
        """
        opts = options or {}
        kwargs: dict[str, Any] = {}
        for key in ("read_only", "statement_timeout_ms", "busy_timeout_ms", "preview_limit"):
            if opts.get(key) is not None:
                kwargs[key] = opts[key]
        if "allow_free_query" in opts:
            kwargs["allow_free_query"] = opts["allow_free_query"]
        return cls(**kwargs)


def warn_free_query(stacklevel: int = 3) -> None:
    """Warn that a free SQL query will need ``allow_free_query=True``.

    Args:
        stacklevel: Frames to skip so the warning points at the caller's code.
    """
    warnings.warn(
        "Passing a free SQL query will require allow_free_query=True in a "
        "future minor version; table mode is the recommended path.",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


def check_query(
    query: str,
    dialect: Any = None,
    *,
    allow_free_query: bool | None = None,
    source: str | None = None,
    warn: bool = True,
) -> None:
    """Apply the free-query policy and validate the query.

    * ``allow_free_query=False``: refuse (the table mode is the normal path).
    * ``True``: validate; a missing sqlglot raises ``ImportError``.
    * ``None`` (legacy direct use): warn with ``DeprecationWarning`` (unless
      ``warn`` is false) that free queries will need ``allow_free_query=True``.
      The query is validated and fails closed: anything unsafe, empty or that
      cannot be parsed raises. The one leniency is a missing sqlglot, which
      only logs, so existing installs without the ``sql`` extra keep working.

    Args:
        query: The SQL text.
        dialect: Dialect name or SQLAlchemy dialect.
        allow_free_query: The policy.
        source: Source name for the messages.
        warn: Emit the deprecation warning in legacy mode.

    Raises:
        DataSourceSecurityError: If free queries are refused.
        UnsafeQueryError: If the query is not a safe SELECT.
        ImportError: If ``allow_free_query`` is ``True`` and sqlglot is missing.
    """
    if allow_free_query is False:
        raise DataSourceSecurityError(
            "Free SQL queries are disabled (allow_free_query=False); use table mode",
            source=source,
        )
    if allow_free_query is None:
        if warn:
            warn_free_query(stacklevel=3)
        try:
            validate_select_only(query, dialect)
        except ImportError:
            # The only legacy leniency: without sqlglot nothing can be checked.
            logger.warning("%s; the query was not validated", _SQLGLOT_HINT)
        return
    validate_select_only(query, dialect)


def _execute(connection: Any, statement: str) -> None:
    """Run one statement on a DB-API connection and close the cursor."""
    cursor = connection.cursor()
    try:
        cursor.execute(statement)
    finally:
        close = getattr(cursor, "close", None)
        if callable(close):
            close()


def _install_sqlite_deadline(connection: Any, timeout_ms: int) -> None:
    """Abort SQLite statements that run for more than ``timeout_ms``.

    A trace callback marks the start of each statement and a progress handler
    interrupts it once the budget is spent. Time spent waiting for the caller
    between two fetches is not counted (gaps over a second are ignored).
    """
    if not hasattr(connection, "set_progress_handler"):
        # Async adapters (aiosqlite) cannot run the handler in their worker thread.
        logger.warning("SQLite statement timeout is not enforced on %s", type(connection).__name__)
        return
    budget = timeout_ms / 1000.0
    # Per thread: the connection is shared (check_same_thread=False) and the
    # async bridge runs statements in worker threads, so two threads can
    # execute on it at once. Both callbacks run in the executing thread.
    local = threading.local()

    def on_statement(_sql: str) -> None:
        local.spent = 0.0
        local.last = time.monotonic()

    def on_progress() -> int:
        now = time.monotonic()
        gap = now - getattr(local, "last", now)
        local.last = now
        if gap < 1.0:
            local.spent = getattr(local, "spent", 0.0) + gap
        return 1 if getattr(local, "spent", 0.0) > budget else 0

    connection.set_trace_callback(on_statement)
    connection.set_progress_handler(on_progress, 1000)


def configure_connection(connection: Any, dialect: Any, safety: SQLSafety) -> None:
    """Apply read-only mode and timeouts to one DB-API connection.

    * SQLite: ``PRAGMA query_only=ON``, ``busy_timeout``, and a progress
      handler for the statement time limit.
    * PostgreSQL: ``default_transaction_read_only`` and ``statement_timeout``.
    * MySQL/MariaDB: ``SET SESSION TRANSACTION READ ONLY`` and
      ``max_execution_time`` (``max_statement_time`` on MariaDB).

    A failure to switch read-only mode is an error (it is a security
    setting); a failure to set a timeout is logged only, because old servers
    lack some of them.

    Args:
        connection: A DB-API connection.
        dialect: Dialect name, SQLAlchemy dialect, or ``""`` to guess from the
            driver.
        safety: The settings to apply.

    Raises:
        DataSourceSecurityError: If read-only mode could not be set.
    """
    name = normalize_dialect(dialect) or dbapi_dialect(connection)
    timeout = safety.statement_timeout_ms
    try:
        if name == "sqlite":
            _execute(connection, f"PRAGMA busy_timeout = {int(safety.busy_timeout_ms)}")
            if safety.read_only:
                _execute(connection, "PRAGMA query_only = ON")
            if timeout is not None:
                _install_sqlite_deadline(connection, timeout)
        elif name == "postgres":
            if safety.read_only:
                _execute(connection, "SET default_transaction_read_only = on")
            if timeout is not None:
                _execute(connection, f"SET statement_timeout = {int(timeout)}")
            _commit(connection)
        elif name == "mysql":
            if safety.read_only:
                _execute(connection, "SET SESSION TRANSACTION READ ONLY")
            if timeout is not None:
                _mysql_timeout(connection, int(timeout))
        elif safety.read_only:
            raise DataSourceSecurityError(
                f"Cannot enforce read-only mode: unknown database dialect {name or '?'!r}"
            )
    except DataSourceSecurityError:
        raise
    except Exception as exc:
        if safety.read_only and name in {"sqlite", "postgres", "mysql"}:
            raise DataSourceSecurityError(
                f"Could not configure the {name} session safely: {exc}"
            ) from exc
        logger.warning("Could not apply %s session limits: %s", name, exc)


def _commit(connection: Any) -> None:
    """Commit so that a later rollback does not undo session settings."""
    commit = getattr(connection, "commit", None)
    if callable(commit):
        commit()


def _mysql_timeout(connection: Any, timeout_ms: int) -> None:
    """Set the MySQL statement limit, falling back to MariaDB's variable."""
    try:
        _execute(connection, f"SET SESSION max_execution_time = {timeout_ms}")
    except Exception:
        try:
            _execute(connection, f"SET SESSION max_statement_time = {timeout_ms / 1000.0}")
        except Exception as exc:
            logger.warning("Could not set a MySQL statement timeout: %s", exc)


def install_engine_safety(engine: Any, safety: SQLSafety) -> None:
    """Configure every future connection of a SQLAlchemy engine.

    Registers a ``connect`` event, so connections opened after this call are
    read-only and limited. Connections already in the pool are not changed:
    install before the first use, or call ``engine.dispose()``. Accepts a
    sync ``Engine`` or an ``AsyncEngine``.

    Args:
        engine: The SQLAlchemy engine.
        safety: The settings to apply.
    """
    from sqlalchemy import event

    sync_engine = getattr(engine, "sync_engine", engine)
    dialect = sync_engine.dialect

    def on_connect(dbapi_connection: Any, _record: Any) -> None:
        configure_connection(dbapi_connection, dialect, safety)

    event.listen(sync_engine, "connect", on_connect)
