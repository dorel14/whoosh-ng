"""Coverage tests for the DB-API SQLSource and its helpers."""

import asyncio
import sqlite3
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from whoosh_modern.data_sources.errors import UnsafeQueryError
from whoosh_modern.data_sources.sql import (
    SQLSource,
    _ConnectionPool,  # pyright: ignore[reportPrivateUsage]
    _validate_identifier,  # pyright: ignore[reportPrivateUsage]
)
from whoosh_modern.data_sources.sql_safety import validate_select_only
from whoosh_modern.exceptions import DataSourceError, SchemaDiscoveryError


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:", check_same_thread=False)
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, title TEXT, updated INTEGER, gone INTEGER)")
    c.executemany(
        "INSERT INTO t VALUES (?, ?, ?, ?)",
        [(i, f"t{i}", i * 10, 1 if i == 4 else 0) for i in range(1, 5)],
    )
    c.commit()
    yield c
    c.close()


@pytest.mark.parametrize("bad", ["", 'a"b', "a b", "a;b", "a'b", "x OR y"])
def test_validate_identifier_rejects(bad):
    with pytest.raises(DataSourceError):
        _validate_identifier(bad)


def test_validate_identifier_ok():
    _validate_identifier("updated_at")


def test_validate_query_is_select():
    validate_select_only("  (SELECT 1)")
    with pytest.raises(UnsafeQueryError) as info:
        validate_select_only("DELETE FROM t")
    assert info.value.code == "unsafe_sql"


class TestPool:
    def test_acquire_release_close(self):
        c = MagicMock()
        pool = _ConnectionPool(c, max_size=1)
        got = pool.acquire()
        assert got is c
        # empty pool: new connection through connect()
        new = pool.acquire()
        assert new is c.connect.return_value
        pool.release(got)
        pool.release(new)  # at capacity: discarded
        pool.close_all()
        c.close.assert_called_once()

    def test_acquire_without_connect(self):
        class Plain:
            pass

        p = Plain()
        pool = _ConnectionPool(p)
        pool.acquire()
        assert pool.acquire() is p

    def test_close_all_without_close(self):
        pool = _ConnectionPool(object())
        pool.close_all()


class TestSQLSource:
    def test_basics(self, conn):
        s = SQLSource(conn, "SELECT * FROM t", allow_free_query=True)
        assert s.name == "sql:SELECT * FROM t"
        assert s.health_check() is True
        assert s.metadata()["type"] == "sql"
        assert s.document_count() == 4

    def test_health_check_failure(self):
        broken = MagicMock(cursor=MagicMock(side_effect=RuntimeError))
        assert SQLSource(broken, "SELECT 1", allow_free_query=True).health_check() is False

    def test_deleted_column_requires_id(self, conn):
        with pytest.raises(DataSourceError):
            SQLSource(conn, "SELECT * FROM t", deleted_column="gone", allow_free_query=True)

    def test_get_connection_pooling(self, conn):
        s = SQLSource(conn, "SELECT * FROM t", pool_size=2, allow_free_query=True)
        assert s._get_connection() is conn  # pyright: ignore[reportPrivateUsage]

    def test_compile_mapper_cached(self, conn):
        s = SQLSource(conn, "SELECT id, title FROM t", allow_free_query=True)
        m = s.compile_mapper()
        assert m((1, "a")) == {"id": 1, "title": "a"}
        assert s.compile_mapper() is m

    def test_get_columns_no_description(self):
        c = MagicMock()
        c.cursor.return_value.description = None
        assert SQLSource(c, "SELECT 1", allow_free_query=True)._get_columns() == []  # pyright: ignore[reportPrivateUsage]

    def test_discover_schema(self, conn):
        s = SQLSource(conn, "SELECT * FROM t;", incremental_field="updated", allow_free_query=True)
        assert "title" in s.discover_schema().names()

    def test_discover_schema_trailing_limit(self, conn):
        # An unparsable query (dangling LIMIT) fails closed before reaching the driver.
        with pytest.raises(UnsafeQueryError):
            SQLSource(conn, "SELECT * FROM t LIMIT", allow_free_query=True)

    def test_discover_schema_no_description(self):
        c = MagicMock()
        c.cursor.return_value.description = None
        assert SQLSource(c, "SELECT 1", allow_free_query=True).discover_schema().names() == []

    def test_discover_schema_duplicate_columns(self, conn):
        s = SQLSource(conn, "SELECT id, id FROM t", allow_free_query=True)
        with pytest.raises(SchemaDiscoveryError):
            s.discover_schema()

    def test_discover_schema_unknown_incremental(self, conn):
        s = SQLSource(conn, "SELECT id FROM t", incremental_field="updated", allow_free_query=True)
        with pytest.raises(DataSourceError):
            s.discover_schema()

    def test_discover_schema_invalid_incremental(self, conn):
        # Rejected at construction (fail fast), not at first use.
        with pytest.raises(DataSourceError):
            SQLSource(
                conn, 'SELECT id AS "a b" FROM t', incremental_field="a b", allow_free_query=True
            )

    def test_iter_documents_and_batches(self, conn):
        s = SQLSource(
            conn, "SELECT * FROM t", id_field="id", deleted_column="gone", allow_free_query=True
        )
        assert [d["id"] for d in s.iter_documents()] == [1, 2, 3]
        assert [len(b) for b in s.stream_batches(2)] == [2, 1]

    def test_stream_batches_all_deleted(self, conn):
        s = SQLSource(
            conn,
            "SELECT * FROM t WHERE gone = 1",
            id_field="id",
            deleted_column="gone",
            allow_free_query=True,
        )
        assert list(s.stream_batches(5)) == []

    def test_iter_changes_no_field(self, conn):
        assert list(SQLSource(conn, "SELECT * FROM t", allow_free_query=True).iter_changes(0)) == []  # type: ignore[arg-type]

    def test_iter_changes(self, conn):
        s = SQLSource(conn, "SELECT * FROM t", incremental_field="updated", allow_free_query=True)
        assert [d["id"] for d in s.iter_changes(20)] == [3, 4]  # type: ignore[arg-type]
        s2 = SQLSource(
            conn, "SELECT * FROM t WHERE id > 0", incremental_field="updated", allow_free_query=True
        )
        assert [d["id"] for d in s2.iter_changes(20)] == [3, 4]  # type: ignore[arg-type]

    def test_iter_changes_order_by_query(self, conn):
        # Regression: the filter was appended after ORDER BY, giving invalid SQL.
        s = SQLSource(
            conn,
            "SELECT * FROM t ORDER BY id DESC;",
            incremental_field="updated",
            allow_free_query=True,
        )
        assert [d["id"] for d in s.iter_changes(20)] == [4, 3]  # type: ignore[arg-type]

    def test_iter_changes_datetime(self, conn):
        conn.execute("CREATE TABLE d (id INTEGER, ts TEXT)")
        conn.execute("INSERT INTO d VALUES (1, '2024-01-02 00:00:00')")
        conn.execute("INSERT INTO d VALUES (2, '2023-01-02 00:00:00')")
        s = SQLSource(conn, "SELECT * FROM d", incremental_field="ts", allow_free_query=True)
        assert [d["id"] for d in s.iter_changes(datetime(2024, 1, 1))] == [1]

    def test_iter_changes_not_in_schema(self, conn):
        s = SQLSource(conn, "SELECT id FROM t", incremental_field="updated", allow_free_query=True)
        with pytest.raises(DataSourceError):
            list(s.iter_changes(datetime(2024, 1, 1)))

    def test_iter_changes_skips_deleted_and_events(self, conn):
        s = SQLSource(
            conn,
            "SELECT * FROM t",
            incremental_field="updated",
            id_field="id",
            deleted_column="gone",
            allow_free_query=True,
        )
        assert [d["id"] for d in s.iter_changes(0)] == [1, 2, 3]  # type: ignore[arg-type]
        assert len(list(s.iter_change_events(0))) == 4  # type: ignore[arg-type]

    def test_iter_change_events_plain(self, conn):
        s = SQLSource(
            conn,
            "SELECT * FROM t",
            incremental_field="updated",
            id_field="id",
            allow_free_query=True,
        )
        assert len(list(s.iter_change_events(20))) == 2  # type: ignore[arg-type]
        s2 = SQLSource(conn, "SELECT * FROM t", incremental_field="updated", allow_free_query=True)
        assert len(list(s2.iter_change_events(20))) == 2  # type: ignore[arg-type]

    def test_document_count_non_select(self, conn):
        with pytest.raises(DataSourceError):
            SQLSource(conn, "DELETE FROM t", allow_free_query=True).document_count()

    def test_document_count_no_row(self):
        c = MagicMock()
        c.cursor.return_value.fetchone.return_value = None
        assert SQLSource(c, "SELECT 1", allow_free_query=True).document_count() == 0

    def test_async_wrappers(self, conn):
        s = SQLSource(conn, "SELECT * FROM t", allow_free_query=True)

        async def run():
            return await s.adiscover_schema(), [d async for d in s.aiter_documents()]

        schema, docs = asyncio.run(run())
        assert "id" in schema.names()
        assert len(docs) == 4


def test_incremental_field_excluded_from_schema(conn):
    s = SQLSource(
        conn,
        "SELECT * FROM t",
        incremental_field="updated",
        exclude=["updated"],
        allow_free_query=True,
    )
    with pytest.raises(DataSourceError):
        list(s.iter_changes(datetime(2024, 1, 1)))


class _PyformatConn:
    """sqlite3 connection posing as a ``pyformat`` driver (psycopg, pymysql)."""

    __module__ = "fake_pyformat_driver"

    def __init__(self, inner):
        self.inner = inner
        self.queries = []

    def cursor(self):
        conn = self

        class _Cursor:
            def __init__(self):
                self._c = conn.inner.cursor()

            def execute(self, query, params=()):
                conn.queries.append(query)
                assert "?" not in query, "qmark sent to a pyformat driver"
                return self._c.execute(query.replace("%s", "?").replace("%%", "%"), params)

            def __getattr__(self, name):
                return getattr(self._c, name)

            def __iter__(self):
                return iter(self._c)

        return _Cursor()


def test_iter_changes_uses_driver_paramstyle(conn, monkeypatch):
    import sys
    import types

    driver = types.ModuleType("fake_pyformat_driver")
    driver.paramstyle = "pyformat"  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(sys.modules, "fake_pyformat_driver", driver)
    fake = _PyformatConn(conn)
    src = SQLSource(
        fake,
        "SELECT * FROM t WHERE title LIKE 't%'",
        incremental_field="updated",
        allow_free_query=True,
    )
    ids = [d["id"] for d in src.iter_changes(20)]  # pyright: ignore[reportArgumentType]
    assert ids == [3, 4]
    assert "%s" in fake.queries[-1]
    assert "LIKE 't%%'" in fake.queries[-1]


def test_document_count_aliases_subquery(conn):
    src = SQLSource(conn, "SELECT * FROM t;", allow_free_query=True)
    assert src.document_count() == 4
    # PostgreSQL and MySQL reject a FROM subquery without an alias.
    cursor = MagicMock()
    cursor.fetchone.return_value = (4,)
    SQLSource(
        MagicMock(cursor=MagicMock(return_value=cursor)), "SELECT * FROM t", allow_free_query=True
    ).document_count()
    assert "AS _whoosh_count" in cursor.execute.call_args[0][0]


def test_aiter_documents_streams_in_chunks(conn, monkeypatch):
    from whoosh_modern.data_sources import _async_bridge

    read = []

    def rows():
        for i in range(1200):
            read.append(i)
            yield {"id": i}

    async def first():
        gen = _async_bridge.iter_in_thread(rows(), chunk_size=500)
        item = await gen.__anext__()
        await gen.aclose()
        return item

    assert asyncio.run(first()) == {"id": 0}
    assert len(read) == 500  # not the whole iterable
