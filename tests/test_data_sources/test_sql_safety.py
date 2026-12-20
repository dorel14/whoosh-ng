"""Tests for the SQL safety layer: SELECT validator, read-only sessions, timeouts."""

from __future__ import annotations

import builtins
import sqlite3
import warnings
from typing import Any

import pytest

from whoosh_modern.data_sources import sql_safety
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import DataSourceSecurityError, UnsafeQueryError
from whoosh_modern.data_sources.sql import SQLSource, open_connection
from whoosh_modern.data_sources.sql_safety import (
    SQLSafety,
    check_query,
    configure_connection,
    dbapi_dialect,
    normalize_dialect,
    validate_select_only,
)
from whoosh_modern.exceptions import DataSourceError

pytest.importorskip("sqlglot")

ATTACKS = [
    # several statements
    "SELECT 1; DROP TABLE t",
    "SELECT 1;\nDELETE FROM t",
    "SELECT 1; SELECT 2",
    "select 1 ;  insert into t values (1)",
    # not a SELECT
    "DELETE FROM t",
    "UPDATE t SET a = 1",
    "INSERT INTO t VALUES (1)",
    "DROP TABLE t",
    "CREATE TABLE x (a int)",
    "ALTER TABLE t ADD COLUMN b int",
    "TRUNCATE TABLE t",
    "ATTACH DATABASE 'x.db' AS x",
    "PRAGMA writable_schema = 1",
    "COPY t TO PROGRAM 'rm -rf /'",
    "COPY t FROM '/etc/passwd'",
    "SET default_transaction_read_only = off",
    "VACUUM",
    "EXPLAIN ANALYZE DELETE FROM t",
    "CALL do_things()",
    # modifying CTEs and subqueries
    "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d",
    "WITH i AS (INSERT INTO t VALUES (1) RETURNING *) SELECT * FROM i",
    "WITH u AS (UPDATE t SET a = 1 RETURNING *) SELECT * FROM u",
    "SELECT * FROM (SELECT 1) x; DROP TABLE t",
    # SELECT INTO / files
    "SELECT * INTO newt FROM t",
    "SELECT 1 INTO OUTFILE '/tmp/x'",
    "SELECT * FROM t INTO DUMPFILE '/tmp/x'",
    "SELECT * FROM t FOR UPDATE",
    # dangerous functions, with case and whitespace tricks
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT PG_READ_FILE ( '/etc/passwd' )",
    "SELECT pg_catalog.pg_read_file('/etc/passwd')",
    "SELECT PG_CATALOG.PG_READ_FILE('/etc/passwd')",
    "SELECT db.pg_catalog.pg_read_file('/etc/passwd')",
    'SELECT "pg_catalog"."pg_read_file"(\'/etc/passwd\')',
    "SELECT main.load_extension('x')",
    "SELECT pg_read_binary_file('/etc/passwd')",
    "SELECT pg_ls_dir('/')",
    "SELECT lo_import('/etc/passwd')",
    "SELECT lo_export(1, '/tmp/x')",
    "SELECT * FROM dblink('host=x', 'select 1') AS t(a int)",
    "SELECT query_to_xml('delete from t', true, true, '')",
    "SELECT pg_sleep(100)",
    "SELECT set_config('x', 'y', false)",
    "SELECT nextval('s')",
    "SELECT load_extension('evil')",
    "SELECT readfile('/etc/passwd')",
    "SELECT LOAD_FILE('/etc/passwd')",
    "SELECT SLEEP(10)",
    "SELECT BENCHMARK(100000000, MD5('x'))",
    "SELECT * FROM t WHERE a = (SELECT pg_read_file('x'))",
    "SELECT * FROM read_csv('/etc/passwd')",
    # comments hiding statements
    "SELECT 1 /* x */; /* y */ DROP TABLE t",
    "SELECT 1 -- ok\n; DROP TABLE t",
    "/* SELECT */ DELETE FROM t",
    "-- SELECT\nDELETE FROM t",
    # junk
    "",
    "   ",
    ";",
    "SELEC 1",
    "SELECT FROM WHERE",
]

VALID = [
    "SELECT 1",
    "VALUES (1)",
    "select * from t",
    "  SELECT a, b FROM t WHERE c = 'a;b'  ",
    "SELECT a FROM t;",
    "SELECT 1 /* ; DROP TABLE t */",
    "SELECT 1 -- ; DROP TABLE t",
    "SELECT 'DROP TABLE t; DELETE FROM x'",
    'SELECT a AS "into", b FROM t',
    "SELECT t.a, u.b FROM t JOIN u ON t.id = u.t_id LEFT JOIN v ON v.id = u.v_id",
    "SELECT * FROM t WHERE id IN (SELECT t_id FROM u WHERE x > 5)",
    "SELECT * FROM (SELECT a, COUNT(*) AS n FROM t GROUP BY a HAVING COUNT(*) > 1) s",
    "SELECT a, ROW_NUMBER() OVER (PARTITION BY b ORDER BY c DESC) AS rn FROM t",
    "SELECT a, SUM(x) OVER (ORDER BY d ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) FROM t",
    "WITH c AS (SELECT a FROM t) SELECT * FROM c",
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 10) SELECT n FROM r",
    "(SELECT 1) UNION (SELECT 2)",
    "SELECT a FROM t UNION ALL SELECT a FROM u ORDER BY 1 LIMIT 10",
    "SELECT CASE WHEN a > 1 THEN 'x' ELSE 'y' END, COALESCE(b, 0), UPPER(c) FROM t",
    "SELECT a FROM t WHERE EXISTS (SELECT 1 FROM u WHERE u.t_id = t.id)",
    "SELECT DISTINCT a FROM t ORDER BY a DESC LIMIT 5 OFFSET 10",
    "SELECT CAST(a AS INTEGER), strftime('%Y', d) FROM t",
]


@pytest.mark.parametrize("sql", ATTACKS)
@pytest.mark.parametrize("dialect", [None, "sqlite", "postgres", "mysql"])
def test_attacks_are_refused(sql: str, dialect: str | None) -> None:
    # Some statements only parse in some dialects; "refused" covers both a
    # parse failure and a policy refusal. Nothing may pass.
    with pytest.raises(UnsafeQueryError):
        validate_select_only(sql, dialect)


@pytest.mark.parametrize("sql", VALID)
@pytest.mark.parametrize("dialect", [None, "sqlite", "postgres", "mysql"])
def test_valid_selects_pass(sql: str, dialect: str | None) -> None:
    if dialect == "mysql" and ("strftime" in sql or '"into"' in sql or sql.startswith("VALUES")):
        pytest.skip("dialect specific quoting")
    validate_select_only(sql, dialect)


def test_error_has_stable_code() -> None:
    with pytest.raises(UnsafeQueryError) as info:
        validate_select_only("DROP TABLE t")
    assert info.value.code == "unsafe_sql"
    assert isinstance(info.value, DataSourceError)
    assert isinstance(info.value, DataSourceSecurityError)


def test_non_string_is_refused() -> None:
    with pytest.raises(UnsafeQueryError):
        validate_select_only(None)  # type: ignore[arg-type]


def test_old_prefix_check_bug_is_fixed() -> None:
    """The former check was ``startswith("SELECT")``: it rejected a CTE and let a stack through."""
    validate_select_only("WITH c AS (SELECT 1) SELECT * FROM c")
    with pytest.raises(UnsafeQueryError):
        validate_select_only("SELECT 1; DROP TABLE x")


def test_missing_sqlglot_gives_clear_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "sqlglot" or name.startswith("sqlglot."):
            raise ImportError("No module named 'sqlglot'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError, match=r"whoosh-ng\[sql\]"):
        validate_select_only("SELECT 1")
    # Explicit opt-in requires sqlglot; legacy mode only warns.
    with pytest.raises(ImportError):
        check_query("SELECT 1", allow_free_query=True)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        check_query("SELECT 1")
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)


def test_core_does_not_import_sqlglot_at_module_level() -> None:
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(sql_safety))
    top = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
    names = {a.name for n in top for a in n.names} | {getattr(n, "module", "") or "" for n in top}
    assert not any("sqlglot" in str(x) for x in names)


# --------------------------------------------------------------------------
# free query policy
# --------------------------------------------------------------------------


def test_legacy_free_query_warns_but_works() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.warns(DeprecationWarning, match="allow_free_query=True"):
        src = SQLSource(conn, "SELECT 1 AS a")
    assert list(src.iter_documents()) == [{"a": 1}]


def test_explicit_allow_does_not_warn() -> None:
    conn = sqlite3.connect(":memory:")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        SQLSource(conn, "SELECT 1 AS a", allow_free_query=True)


def test_free_query_refused_when_disabled() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.raises(DataSourceSecurityError) as info:
        SQLSource(conn, "SELECT 1", allow_free_query=False)
    assert info.value.code == "security_violation"


def test_unsafe_query_refused_at_construction() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.raises(UnsafeQueryError):
        SQLSource(conn, "SELECT 1; DROP TABLE t", allow_free_query=True)
    # Legacy mode (no policy) checks on first use, so validate() can still report.
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        legacy = SQLSource(conn, "DELETE FROM t")
    with pytest.raises(UnsafeQueryError):
        list(legacy.iter_documents())
    with pytest.raises(UnsafeQueryError):
        legacy.document_count()


def test_unparsable_legacy_query_fails_closed() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        src = SQLSource(conn, "SELECT FROM WHERE")
    with pytest.raises(UnsafeQueryError):
        list(src.iter_documents())
    # Checked once per source: a second call fails the same way, not silently.
    with pytest.raises(UnsafeQueryError):
        src.document_count()


def test_config_default_is_legacy_and_options_can_refuse(tmp_path: Any) -> None:
    db = tmp_path / "a.db"
    sqlite3.connect(db).close()
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        DataSourceConfig(type="sql", connection=str(db), query="SELECT 1 AS a").create().close()
    with pytest.raises(DataSourceSecurityError):
        DataSourceConfig(
            type="sql",
            connection=str(db),
            query="SELECT 1 AS a",
            options={"allow_free_query": False},
        ).create()


def test_validate_report_flags_unsafe_query() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        src = SQLSource(conn, "SELECT 1 AS a")
    src.query = "DELETE FROM t"
    report = src.validate()
    assert not report.ok


# --------------------------------------------------------------------------
# read-only sessions and timeouts on real SQLite
# --------------------------------------------------------------------------


@pytest.fixture
def db_file(tmp_path: Any) -> str:
    path = str(tmp_path / "safe.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany("INSERT INTO t VALUES (?, ?)", [(i, f"v{i}") for i in range(10)])
    conn.commit()
    conn.close()
    return path


def test_sqlite_read_only_refuses_writes(db_file: str) -> None:
    conn = open_connection(db_file, SQLSafety())
    try:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 10
        for stmt in ("INSERT INTO t VALUES (99, 'x')", "DELETE FROM t", "DROP TABLE t"):
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                conn.execute(stmt)
    finally:
        conn.close()


def test_sqlite_writable_when_not_read_only(db_file: str) -> None:
    conn = open_connection(db_file, SQLSafety(read_only=False))
    conn.execute("INSERT INTO t VALUES (99, 'x')")
    conn.commit()
    conn.close()


def test_sqlite_busy_timeout_is_set(db_file: str) -> None:
    conn = open_connection(db_file, SQLSafety(busy_timeout_ms=1234))
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 1234
    conn.close()


_SLOW = (
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 20000000) "
    "SELECT COUNT(*) FROM r"
)


def test_sqlite_statement_timeout_interrupts(db_file: str) -> None:
    import time

    conn = open_connection(db_file, SQLSafety(statement_timeout_ms=200))
    start = time.monotonic()
    with pytest.raises(sqlite3.OperationalError, match="interrupted"):
        conn.execute(_SLOW).fetchall()
    assert time.monotonic() - start < 2
    # The connection stays usable and the next statement gets a fresh budget.
    assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 10
    conn.close()


def test_sqlite_fast_statement_not_interrupted(db_file: str) -> None:
    conn = open_connection(db_file, SQLSafety(statement_timeout_ms=5000))
    assert len(conn.execute("SELECT * FROM t").fetchall()) == 10
    conn.close()


def test_source_from_config_is_read_only_and_limited(db_file: str) -> None:
    cfg = DataSourceConfig(
        type="sql",
        connection=db_file,
        query="SELECT * FROM t",
        id_field="id",
        options={"statement_timeout_ms": 5000, "allow_free_query": True, "preview_limit": 3},
    )
    source = cfg.create()
    try:
        assert source.document_count() == 10
        assert len(source.preview()) == 3
        assert len(source.preview(2)) == 2
        assert len(source.preview(50)) == 3
        with pytest.raises(ValueError, match="limit|must be"):
            source.preview(0)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            source.connection.execute("DELETE FROM t")
    finally:
        source.close()


def test_safety_on_caller_connection_is_opt_in(db_file: str) -> None:
    conn = sqlite3.connect(db_file)
    SQLSource(conn, "SELECT * FROM t", allow_free_query=True)
    conn.execute("INSERT INTO t VALUES (100, 'ok')")  # untouched by default
    SQLSource(conn, "SELECT * FROM t", allow_free_query=True, safety=SQLSafety())
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("INSERT INTO t VALUES (101, 'no')")
    conn.close()


def test_preview_default_limit() -> None:
    conn = sqlite3.connect(":memory:")
    src = SQLSource(
        conn,
        "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 500) "
        "SELECT n FROM r",
        allow_free_query=True,
    )
    assert len(src.preview()) == sql_safety.DEFAULT_PREVIEW_LIMIT


# --------------------------------------------------------------------------
# SafetY options, dialects, SQLAlchemy engines
# --------------------------------------------------------------------------


def test_safety_from_options() -> None:
    s = SQLSafety.from_options(
        {"read_only": False, "statement_timeout_ms": 10, "preview_limit": 5, "other": 1}
    )
    assert (s.read_only, s.statement_timeout_ms, s.preview_limit) == (False, 10, 5)
    assert SQLSafety.from_options(None) == SQLSafety()


@pytest.mark.parametrize(
    "kwargs", [{"statement_timeout_ms": 0}, {"busy_timeout_ms": -1}, {"preview_limit": 0}]
)
def test_safety_rejects_bad_values(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="limit|must be"):
        SQLSafety(**kwargs)


def test_normalize_dialect() -> None:
    assert normalize_dialect("postgresql+asyncpg") == "postgres"
    assert normalize_dialect("MariaDB") == "mysql"
    assert normalize_dialect("sqlite") == "sqlite"
    assert normalize_dialect(None) == ""
    assert normalize_dialect(type("D", (), {"name": "mysql"})()) == "mysql"


class _FakeCursor:
    def __init__(self, log: list[str], fail: set[str]) -> None:
        self.log, self.fail = log, fail

    def execute(self, sql: str) -> None:
        if any(f in sql for f in self.fail):
            raise RuntimeError("boom")
        self.log.append(sql)

    def close(self) -> None:
        pass


class _FakeConn:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.log: list[str] = []
        self.fail = fail or set()
        self.commits = 0

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.log, self.fail)

    def commit(self) -> None:
        self.commits += 1


def test_postgres_statements() -> None:
    conn = _FakeConn()
    configure_connection(conn, "postgresql", SQLSafety(statement_timeout_ms=1500))
    assert conn.log == [
        "SET default_transaction_read_only = on",
        "SET statement_timeout = 1500",
    ]
    assert conn.commits == 1


def test_mysql_statements() -> None:
    conn = _FakeConn()
    configure_connection(conn, "mysql", SQLSafety(statement_timeout_ms=1500))
    assert conn.log == [
        "SET SESSION TRANSACTION READ ONLY",
        "SET SESSION max_execution_time = 1500",
    ]


def test_mariadb_falls_back_to_max_statement_time() -> None:
    conn = _FakeConn(fail={"max_execution_time"})
    configure_connection(conn, "mariadb", SQLSafety(statement_timeout_ms=1500))
    assert "SET SESSION max_statement_time = 1.5" in conn.log


def test_mysql_timeout_failure_only_logs(caplog: pytest.LogCaptureFixture) -> None:
    conn = _FakeConn(fail={"max_execution_time", "max_statement_time"})
    with caplog.at_level("WARNING"):
        configure_connection(conn, "mysql", SQLSafety(statement_timeout_ms=10))
    assert "statement timeout" in caplog.text


def test_read_only_failure_is_an_error() -> None:
    with pytest.raises(DataSourceSecurityError):
        configure_connection(_FakeConn(fail={"READ ONLY"}), "mysql", SQLSafety())
    with pytest.raises(DataSourceSecurityError):
        configure_connection(_FakeConn(), "oracle", SQLSafety())
    configure_connection(_FakeConn(), "oracle", SQLSafety(read_only=False))


@pytest.mark.parametrize("value", [0.5, 1, 1.2, 250])
def test_timeout_never_rounds_down_to_zero(value: float) -> None:
    got = SQLSafety(statement_timeout_ms=value).statement_timeout_ms  # type: ignore[arg-type]
    assert isinstance(got, int)
    assert got >= 1


@pytest.mark.parametrize("value", [0, -5, True, "10"])
def test_timeout_rejects_bad_types(value: Any) -> None:
    with pytest.raises(ValueError, match="statement_timeout_ms"):
        SQLSafety(statement_timeout_ms=value)


def test_aiosqlite_module_is_recognised_as_sqlite() -> None:
    cls = type(
        "AsyncAdapt_aiosqlite_connection", (), {"__module__": "sqlalchemy.dialects.aiosqlite"}
    )
    assert dbapi_dialect(cls()) == "sqlite"


def test_sqlite_deadline_skipped_on_async_adapter(caplog: pytest.LogCaptureFixture) -> None:
    class Adapter:
        def cursor(self) -> Any:
            return _FakeCursor([], set())

    with caplog.at_level("WARNING"):
        configure_connection(Adapter(), "sqlite", SQLSafety(statement_timeout_ms=100))
    assert "not enforced" in caplog.text


def test_dbapi_dialect_guess(db_file: str) -> None:
    conn = sqlite3.connect(db_file)
    assert dbapi_dialect(conn) == "sqlite"
    assert dbapi_dialect(object()) == ""
    conn.close()


def test_sqlalchemy_engine_gets_read_only(db_file: str) -> None:
    sa = pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

    engine = sa.create_engine(f"sqlite:///{db_file}")
    src = SQLAlchemySource(
        engine, "SELECT * FROM t", allow_free_query=True, safety=SQLSafety(preview_limit=4)
    )
    assert len(src.preview()) == 4
    assert len(src.preview(2)) == 2
    with pytest.raises(ValueError, match="limit|must be"):
        src.preview(0)
    with engine.connect() as c, pytest.raises(sa.exc.OperationalError, match="readonly"):
        c.execute(sa.text("DELETE FROM t"))
    engine.dispose()


def test_sqlalchemy_source_free_query_policy() -> None:
    sa = pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

    engine = sa.create_engine("sqlite://")
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        SQLAlchemySource(engine, "SELECT 1")
    with pytest.raises(DataSourceSecurityError):
        SQLAlchemySource(engine, "SELECT 1", allow_free_query=False)
    with pytest.raises(UnsafeQueryError):
        SQLAlchemySource(engine, "SELECT 1; DROP TABLE t", allow_free_query=True)


@pytest.mark.asyncio
async def test_async_source_is_read_only_and_previews(db_file: str) -> None:
    pytest.importorskip("aiosqlite")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    async with AsyncSQLAlchemySource(
        f"sqlite+aiosqlite:///{db_file}",
        "SELECT * FROM t",
        allow_free_query=True,
        safety=SQLSafety(preview_limit=3),
    ) as src:
        assert len(await src.apreview()) == 3
        assert len(await src.apreview(2)) == 2
        with pytest.raises(ValueError, match="limit|must be"):
            await src.apreview(0)
        import sqlalchemy as sa

        async with src._get_engine().connect() as c:  # pyright: ignore[reportPrivateUsage]
            with pytest.raises(sa.exc.OperationalError, match="readonly"):
                await c.execute(sa.text("DELETE FROM t"))


@pytest.mark.asyncio
async def test_async_legacy_query_is_checked_on_first_use() -> None:
    pytest.importorskip("aiosqlite")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        src = AsyncSQLAlchemySource("sqlite+aiosqlite://", "DELETE FROM t")
    assert await src.ahealth_check() is True
    with pytest.raises(UnsafeQueryError):
        [d async for d in src.aiter_documents()]
    await src.aclose()


@pytest.mark.asyncio
async def test_async_sqlite_read_only_with_timeout_configured(db_file: str) -> None:
    pytest.importorskip("aiosqlite")
    import sqlalchemy as sa

    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    async with (
        AsyncSQLAlchemySource(
            f"sqlite+aiosqlite:///{db_file}",
            "SELECT * FROM t",
            allow_free_query=True,
            safety=SQLSafety(statement_timeout_ms=500),
        ) as src,
        src._get_engine().connect() as c,
    ):  # pyright: ignore[reportPrivateUsage]
        assert (await c.execute(sa.text("SELECT COUNT(*) FROM t"))).scalar() == 10
        with pytest.raises(sa.exc.OperationalError, match="readonly"):
            await c.execute(sa.text("DELETE FROM t"))


def test_async_source_free_query_policy() -> None:
    pytest.importorskip("aiosqlite")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    with pytest.raises(DataSourceSecurityError):
        AsyncSQLAlchemySource("sqlite+aiosqlite://", "SELECT 1", allow_free_query=False)
    with pytest.raises(UnsafeQueryError):
        AsyncSQLAlchemySource("sqlite+aiosqlite://", "DROP TABLE t", allow_free_query=True)
    with pytest.warns(DeprecationWarning, match="allow_free_query"):
        AsyncSQLAlchemySource("sqlite+aiosqlite://", "SELECT 1")


def test_config_engine_passes_safety_options(db_file: str) -> None:
    from whoosh_modern.config.engines.data_source import DataSourceEngine
    from whoosh_modern.config.models import DataSourceConfigModel

    model = DataSourceConfigModel(
        type="sql",
        connection=db_file,
        query="SELECT * FROM t",
        options={"allow_free_query": True, "preview_limit": 2, "read_only": True},
    )
    source = DataSourceEngine(None)._build_data_source(model)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    try:
        assert len(source.preview()) == 2
    finally:
        source.close()


def test_dbapi_dialect_does_not_recurse_through_mocks() -> None:
    from unittest.mock import MagicMock

    from whoosh_modern.data_sources.sql_safety import dbapi_dialect

    # Every attribute of a MagicMock is a new MagicMock: the proxy walk must stop.
    assert dbapi_dialect(MagicMock()) == ""


def test_dbapi_dialect_follows_a_pool_proxy() -> None:
    from whoosh_modern.data_sources.sql_safety import dbapi_dialect

    class _Proxy:
        def __init__(self, inner: object) -> None:
            self.dbapi_connection = inner

    raw = sqlite3.connect(":memory:")
    try:
        assert dbapi_dialect(_Proxy(_Proxy(raw))) == "sqlite"
    finally:
        raw.close()
