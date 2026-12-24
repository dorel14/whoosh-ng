"""Coverage tests for AsyncSQLAlchemySource (aiosqlite, temporary files only)."""

import asyncio

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("aiosqlite")
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

from whoosh_modern.data_sources.sqlalchemy_async_ds import (
    AsyncSQLAlchemySource,
    _column_key,  # pyright: ignore[reportPrivateUsage]
)
from whoosh_modern.exceptions import DataSourceError


@pytest.fixture
def url(tmp_path):
    path = tmp_path / "a.db"
    eng = create_engine(f"sqlite:///{path}")
    with eng.begin() as conn:
        conn.execute(
            text("CREATE TABLE t (id INTEGER PRIMARY KEY, title TEXT, n TEXT, ts INTEGER)")
        )
        for i, ts in [(1, 10), (2, 20), (3, 20), (4, 30)]:
            conn.execute(
                text("INSERT INTO t (id, title, n, ts) VALUES (:i, :t, NULL, :ts)"),
                {"i": i, "t": f"t{i}", "ts": ts},
            )
    eng.dispose()
    return f"sqlite+aiosqlite:///{path}"


def run(coro):
    return asyncio.run(coro)


def test_column_key():
    assert _column_key({"A": 1}, "A") == "A"
    assert _column_key({"A": 1}, "a") == "A"
    assert _column_key({"A": 1}, "b") is None


def test_init_validation(url):
    with pytest.raises(DataSourceError):
        AsyncSQLAlchemySource(url, "  ", allow_free_query=True)
    with pytest.raises(ValueError, match="fetch_size"):
        AsyncSQLAlchemySource(url, "SELECT 1", fetch_size=0, allow_free_query=True)
    with pytest.raises(ValueError, match="sample_size"):
        AsyncSQLAlchemySource(url, "SELECT 1", sample_size=0, allow_free_query=True)
    with pytest.raises(DataSourceError):
        AsyncSQLAlchemySource(url, "SELECT 1", incremental_field="a-b", allow_free_query=True)


def test_external_engine_not_disposed(url):
    async def go():
        eng = create_async_engine(url)
        src = AsyncSQLAlchemySource(eng, "SELECT * FROM t;", allow_free_query=True)
        assert not src.owns_engine
        assert src.query == "SELECT * FROM t"
        assert src.metadata()["owns_engine"] is False
        assert await src.adocument_count() == 4
        await src.aclose()
        assert await src.adocument_count() == 4
        await eng.dispose()

    run(go())


def test_owned_engine_lifecycle(url):
    async def go():
        async with AsyncSQLAlchemySource(
            url, "SELECT * FROM t", fetch_size=3, allow_free_query=True
        ) as src:
            assert src.owns_engine
            assert src.name.startswith("sqlalchemy_async:")
            docs = [d async for d in src.aiter_documents()]
            assert len(docs) == 4
            assert await src.ahealth_check() is True
        assert src._engine is None  # pyright: ignore[reportPrivateUsage]

    run(go())


def test_batches(url):
    async def go():
        async with AsyncSQLAlchemySource(url, "SELECT * FROM t", allow_free_query=True) as src:
            assert [len(b) async for b in src.astream_batches(3)] == [3, 1]
            with pytest.raises(ValueError, match="batch_size"):
                [b async for b in src.astream_batches(0)]

    run(go())


def test_changes_keyset(url):
    async def go():
        async with AsyncSQLAlchemySource(
            url,
            "SELECT * FROM t",
            incremental_field="ts",
            id_field="id",
            allow_free_query=True,
        ) as src:
            rows = [r async for r in src.aiter_changes(10)]
            assert [r["id"] for r in rows] == [2, 3, 4]
            assert src.watermark == (30, 4)
            rows = [r async for r in src.aiter_changes(20, since_id=2)]
            assert [r["id"] for r in rows] == [3, 4]

    run(go())


def test_changes_errors(url):
    async def go():
        async with AsyncSQLAlchemySource(url, "SELECT * FROM t", allow_free_query=True) as src:
            with pytest.raises(DataSourceError):
                [r async for r in src.aiter_changes(0)]
        async with AsyncSQLAlchemySource(
            url, "SELECT * FROM t", incremental_field="ts", allow_free_query=True
        ) as src:
            with pytest.raises(DataSourceError):
                [r async for r in src.aiter_changes(0, since_id=1)]
            # no id_field: watermark id is None
            [r async for r in src.aiter_changes(0)]
            assert src.watermark == (30, None)

    run(go())


def test_discover_schema_null_column_and_cache(url):
    async def go():
        async with AsyncSQLAlchemySource(url, "SELECT * FROM t", allow_free_query=True) as src:
            schema = await src.adiscover_schema()
            assert "n" in schema.names()
            assert await src.adiscover_schema() is schema

    run(go())


def test_discover_schema_empty_result(url):
    async def go():
        async with AsyncSQLAlchemySource(
            url, "SELECT * FROM t WHERE id < 0", exclude=["n"], allow_free_query=True
        ) as src:
            schema = await src.adiscover_schema()
            assert "title" in schema.names()
            assert "n" not in schema.names()

    run(go())


def test_health_check_fails(tmp_path):
    async def go():
        bad = f"sqlite+aiosqlite:///{tmp_path / 'missing' / 'x.db'}"
        async with AsyncSQLAlchemySource(bad, "SELECT 1", allow_free_query=True) as src:
            assert await src.ahealth_check(timeout=2) is False

    run(go())


def test_params_and_metadata(url):
    async def go():
        async with AsyncSQLAlchemySource(
            url,
            "SELECT * FROM t WHERE id > :m",
            params={"m": 2},
            allow_free_query=True,
        ) as src:
            assert await src.adocument_count() == 2
            assert src.metadata()["fetch_size"] == 1000

    run(go())
