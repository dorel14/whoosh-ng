"""Tests for AsyncSQLAlchemySource on aiosqlite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("aiosqlite")
pytest.importorskip("greenlet")

from whoosh.fields import NUMERIC, TEXT  # noqa: E402
from whoosh_modern.data_sources.config import DataSourceConfig  # noqa: E402
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource  # noqa: E402
from whoosh_modern.exceptions import DataSourceError  # noqa: E402

ROWS = [
    (1, "alpha", "2024-01-01", 10),
    (2, "beta", "2024-01-02", 20),
    (3, "gamma", "2024-01-02", None),
    (4, "delta", "2024-01-03", 40),
    (5, "epsilon", "2024-01-03", 50),
]


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    import sqlite3

    path = tmp_path / "docs.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE docs (id INTEGER, title TEXT, updated_at TEXT, score INTEGER)")
    conn.executemany("INSERT INTO docs VALUES (?, ?, ?, ?)", ROWS)
    conn.commit()
    conn.close()
    return f"sqlite+aiosqlite:///{path.as_posix()}"


def _source(url: str, **kwargs: Any) -> AsyncSQLAlchemySource:
    kwargs.setdefault("incremental_field", "updated_at")
    kwargs.setdefault("id_field", "id")
    return AsyncSQLAlchemySource(
        url, "SELECT * FROM docs ORDER BY id", **kwargs, allow_free_query=True
    )


class TestConstruction:
    def test_rejects_empty_query(self) -> None:
        with pytest.raises(DataSourceError, match="query"):
            AsyncSQLAlchemySource("sqlite+aiosqlite://", "  ", allow_free_query=True)

    def test_rejects_bad_identifier(self) -> None:
        with pytest.raises(DataSourceError):
            AsyncSQLAlchemySource(
                "sqlite+aiosqlite://", "SELECT 1", id_field="id; DROP", allow_free_query=True
            )

    def test_rejects_bad_fetch_size(self) -> None:
        with pytest.raises(ValueError, match="fetch_size"):
            AsyncSQLAlchemySource(
                "sqlite+aiosqlite://", "SELECT 1", fetch_size=0, allow_free_query=True
            )

    @pytest.mark.parametrize("size", [0, -1])
    def test_rejects_bad_sample_size(self, size: int) -> None:
        with pytest.raises(ValueError, match="sample_size"):
            AsyncSQLAlchemySource(
                "sqlite+aiosqlite://", "SELECT 1", sample_size=size, allow_free_query=True
            )

    @pytest.mark.parametrize("column", ["a/**/b", "a)--", "t.col", "1col"])
    def test_rejects_non_plain_column(self, column: str) -> None:
        with pytest.raises(DataSourceError):
            AsyncSQLAlchemySource(
                "sqlite+aiosqlite://", "SELECT 1", incremental_field=column, allow_free_query=True
            )

    def test_metadata_and_name(self) -> None:
        source = AsyncSQLAlchemySource(
            "sqlite+aiosqlite://", "SELECT 1;", fetch_size=7, allow_free_query=True
        )
        assert source.name == "sqlalchemy_async:SELECT 1"
        assert source.metadata()["fetch_size"] == 7
        assert source.owns_engine is True

    def test_config_factory(self) -> None:
        source = DataSourceConfig(
            type="sqlalchemy_async",
            connection="sqlite+aiosqlite://",
            query="SELECT 1",
            options={"allow_free_query": True},
        ).create()
        assert isinstance(source, AsyncSQLAlchemySource)
        with pytest.raises(ValueError, match="connection"):
            DataSourceConfig(type="sqlalchemy_async", query="SELECT 1").create()


@pytest.mark.asyncio
class TestReading:
    async def test_aiter_documents(self, db_url: str) -> None:
        async with _source(db_url, fetch_size=2) as source:
            docs = [d async for d in source.aiter_documents()]
        assert [d["id"] for d in docs] == [1, 2, 3, 4, 5]
        assert docs[0] == {"id": 1, "title": "alpha", "updated_at": "2024-01-01", "score": 10}

    async def test_astream_batches(self, db_url: str) -> None:
        async with _source(db_url) as source:
            batches = [[d["id"] for d in b] async for b in source.astream_batches(2)]
            with pytest.raises(ValueError, match="batch_size"):
                [b async for b in source.astream_batches(0)]
        assert batches == [[1, 2], [3, 4], [5]]

    async def test_params(self, db_url: str) -> None:
        source = AsyncSQLAlchemySource(
            db_url,
            "SELECT * FROM docs WHERE score >= :min",
            params={"min": 40},
            allow_free_query=True,
        )
        try:
            assert [d["id"] async for d in source.aiter_documents()] == [4, 5]
            assert await source.adocument_count() == 2
        finally:
            await source.aclose()

    async def test_document_count_and_health(self, db_url: str) -> None:
        async with _source(db_url) as source:
            assert await source.adocument_count() == 5
            assert await source.ahealth_check() is True

    async def test_health_check_failure(self, tmp_path: Path) -> None:
        bad = f"sqlite+aiosqlite:///{(tmp_path / 'missing' / 'x.db').as_posix()}"
        async with AsyncSQLAlchemySource(bad, "SELECT 1", allow_free_query=True) as source:
            assert await source.ahealth_check() is False

    async def test_discover_schema(self, db_url: str) -> None:
        async with _source(
            db_url, overrides={"title": "keyword"}, exclude=["updated_at"]
        ) as source:
            schema = await source.adiscover_schema()
            assert await source.adiscover_schema() is schema  # cached
        assert sorted(schema.names()) == ["id", "score", "title"]
        assert isinstance(schema["score"], NUMERIC)
        assert type(schema["title"]).__name__ == "KEYWORD"

    async def test_discover_schema_empty_result(self, db_url: str) -> None:
        async with AsyncSQLAlchemySource(
            db_url, "SELECT * FROM docs WHERE id < 0", allow_free_query=True
        ) as source:
            schema = await source.adiscover_schema()
        assert sorted(schema.names()) == ["id", "score", "title", "updated_at"]
        assert all(isinstance(schema[n], TEXT) for n in schema.names())

    async def test_discover_schema_keeps_all_null_columns(self, db_url: str) -> None:
        query = "SELECT id, NULL AS note FROM docs"
        async with AsyncSQLAlchemySource(
            db_url, query, sample_size=2, allow_free_query=True
        ) as source:
            schema = await source.adiscover_schema()
        assert "note" in schema.names()


@pytest.mark.asyncio
class TestChanges:
    async def test_requires_incremental_field(self, db_url: str) -> None:
        async with AsyncSQLAlchemySource(
            db_url, "SELECT * FROM docs", allow_free_query=True
        ) as source:
            with pytest.raises(DataSourceError, match="incremental_field"):
                [d async for d in source.aiter_changes("2024-01-01")]
        source = AsyncSQLAlchemySource(
            db_url, "SELECT * FROM docs", incremental_field="updated_at", allow_free_query=True
        )
        with pytest.raises(DataSourceError, match="id_field"):
            [d async for d in source.aiter_changes("2024-01-01", since_id=1)]

    async def test_changes_in_keyset_order(self, db_url: str) -> None:
        async with _source(db_url) as source:
            ids = [d["id"] async for d in source.aiter_changes("2024-01-01")]
            assert ids == [2, 3, 4, 5]
            assert source.watermark == ("2024-01-03", 5)

    async def test_watermark_ignores_column_name_case(self, db_url: str) -> None:
        """Databases fold identifier case; the watermark still finds the columns."""
        async with _source(db_url, incremental_field="UPDATED_AT", id_field="ID") as source:
            ids = [d["id"] async for d in source.aiter_changes("2024-01-01")]
            assert ids == [2, 3, 4, 5]
            assert source.watermark == ("2024-01-03", 5)

    async def test_resume_with_equal_timestamps(self, db_url: str) -> None:
        """Stopping between two rows sharing a timestamp loses and repeats nothing."""
        async with _source(db_url, fetch_size=1) as source:
            seen: list[int] = []
            async for doc in source.aiter_changes("2024-01-01"):
                seen.append(doc["id"])
                if doc["id"] == 2:  # 3 shares 2024-01-02 with 2
                    break
            assert source.watermark == ("2024-01-02", 2)
            since, since_id = source.watermark
            seen += [d["id"] async for d in source.aiter_changes(since, since_id)]
        assert seen == [2, 3, 4, 5]


@pytest.mark.asyncio
async def test_caller_engine_is_not_disposed(db_url: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(db_url)
    try:
        async with AsyncSQLAlchemySource(
            engine, "SELECT * FROM docs", allow_free_query=True
        ) as source:
            assert source.owns_engine is False
            assert await source.adocument_count() == 5
        # still usable after the source closed
        async with AsyncSQLAlchemySource(
            engine, "SELECT * FROM docs", allow_free_query=True
        ) as again:
            assert await again.adocument_count() == 5
    finally:
        await engine.dispose()
