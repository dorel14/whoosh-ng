"""Integration tests for AsyncSQLAlchemySource on PostgreSQL through asyncpg.

Skipped unless ``WHOOSH_NG_POSTGRES_URL`` is set, for example
``postgresql+asyncpg://postgres:pw@localhost:5432/whoosh``. The tests create
and drop their own uniquely named tables.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

PG_URL = os.environ.get("WHOOSH_NG_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not PG_URL, reason="WHOOSH_NG_POSTGRES_URL is not set")

pytest.importorskip("asyncpg")
pytest.importorskip("greenlet")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from whoosh.fields import BOOLEAN, DATETIME, ID, NUMERIC, TEXT  # noqa: E402
from whoosh.index import create_in, open_dir  # noqa: E402
from whoosh.qparser import QueryParser  # noqa: E402
from whoosh.query import NumericRange  # noqa: E402
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource  # noqa: E402
from whoosh_modern.indexing.async_writer import aindex  # noqa: E402
from whoosh_modern.views.search import SearchView  # noqa: E402

N = 25
T0 = datetime(2024, 1, 1, tzinfo=UTC)


@pytest_asyncio.fixture
async def table() -> AsyncIterator[str]:
    """Create a table of ``N`` rows; rows 2k and 2k+1 share a timestamp."""
    assert PG_URL is not None
    name = f"whoosh_t_{uuid.uuid4().hex[:10]}"
    engine = create_async_engine(PG_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                f"CREATE TABLE {name} ("
                "id integer PRIMARY KEY, big bigint, price numeric(10, 2), body text, "
                "title varchar(40), active boolean, created timestamp, "
                "updated timestamptz, born date, uid uuid, meta jsonb)"
            )
        )
        for i in range(N):
            await conn.execute(
                text(
                    f"INSERT INTO {name} VALUES (:id, :big, :price, :body, :title, :active, "
                    ":created, :updated, :born, :uid, CAST(:meta AS jsonb))"
                ),
                {
                    "id": i,
                    "big": 10_000_000_000 + i,
                    "price": Decimal(i) + Decimal("0.50"),
                    "body": f"document number {i} about {'cats' if i % 2 else 'dogs'}",
                    "title": f"title {i}",
                    "active": i % 2 == 0,
                    "created": (T0 + timedelta(days=i // 2)).replace(tzinfo=None),
                    "updated": T0 + timedelta(days=i // 2),
                    "born": date(2000, 1, 1) + timedelta(days=i),
                    "uid": uuid.UUID(int=i + 1),
                    "meta": f'{{"k": {i}}}',
                },
            )
    try:
        yield name
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
        await engine.dispose()


def _source(table: str, **kwargs: Any) -> AsyncSQLAlchemySource:
    assert PG_URL is not None
    kwargs.setdefault("incremental_field", "updated")
    kwargs.setdefault("id_field", "id")
    return AsyncSQLAlchemySource(
        PG_URL, f"SELECT * FROM {table} ORDER BY id", **kwargs, allow_free_query=True
    )


@pytest.mark.asyncio
class TestSchemaAndReading:
    async def test_schema_discovery_from_pg_types(self, table: str) -> None:
        async with _source(table) as source:
            schema = await source.adiscover_schema()
        assert sorted(schema.names()) == sorted(
            [
                "id",
                "big",
                "price",
                "body",
                "title",
                "active",
                "created",
                "updated",
                "born",
                "uid",
                "meta",
            ]
        )
        assert isinstance(schema["id"], NUMERIC)
        assert isinstance(schema["big"], NUMERIC)
        assert isinstance(schema["price"], NUMERIC)
        assert schema["price"].numtype is float  # numeric(10, 2) keeps its fraction
        assert isinstance(schema["active"], BOOLEAN)
        assert isinstance(schema["created"], DATETIME)
        assert isinstance(schema["updated"], DATETIME)
        assert isinstance(schema["body"], TEXT)
        assert isinstance(schema["title"], TEXT)

    async def test_values_keep_pg_python_types(self, table: str) -> None:
        async with _source(table, fetch_size=7) as source:
            docs = [d async for d in source.aiter_documents()]
        assert len(docs) == N
        first = docs[1]
        assert first["big"] == 10_000_000_001
        assert first["price"] == Decimal("1.50")
        assert first["active"] is False
        assert first["updated"] == T0
        assert first["born"] == date(2000, 1, 2)
        assert first["uid"] == uuid.UUID(int=2)
        assert first["meta"] == {"k": 1}

    async def test_streaming_partitions(self, table: str) -> None:
        async with _source(table) as source:
            batches = [len(b) async for b in source.astream_batches(10)]
        assert batches == [10, 10, 5]

    async def test_keyset_pagination_with_equal_timestamps(self, table: str) -> None:
        """Walk the table with a tiny fetch size, resuming from the watermark."""
        seen: list[int] = []
        async with _source(table, fetch_size=3) as source:
            since: Any = T0 - timedelta(days=1)
            since_id: Any = None
            while True:
                got = 0
                async for doc in source.aiter_changes(since, since_id):
                    seen.append(doc["id"])
                    got += 1
                    if got == 4:  # stop mid-way, between rows sharing a timestamp
                        break
                if got == 0:
                    break
                assert source.watermark is not None
                since, since_id = source.watermark
        assert seen == list(range(N))

    async def test_params_and_count(self, table: str) -> None:
        assert PG_URL is not None
        source = AsyncSQLAlchemySource(
            PG_URL,
            f"SELECT * FROM {table} WHERE id >= :low AND active = :flag",
            params={"low": 10, "flag": True},
            allow_free_query=True,
        )
        async with source:
            assert await source.adocument_count() == 8  # even ids 10..24
            assert [d["id"] async for d in source.aiter_documents()] == list(range(10, 25, 2))

    async def test_document_count_and_health(self, table: str) -> None:
        async with _source(table) as source:
            assert await source.adocument_count() == N
            assert await source.ahealth_check() is True

    async def test_health_check_times_out(self) -> None:
        assert PG_URL is not None
        async with AsyncSQLAlchemySource(PG_URL, "SELECT 1", allow_free_query=True) as source:
            ok = await source.ahealth_check(timeout=0.2)
        assert ok is True  # SELECT 1 is fast: the timeout only trips on a slow server
        async with AsyncSQLAlchemySource(
            "postgresql+asyncpg://postgres:x@10.255.255.1:5432/none",
            "SELECT 1",
            allow_free_query=True,
        ) as unreachable:
            assert await unreachable.ahealth_check(timeout=0.3) is False

    async def test_statement_timeout_surfaces(self, table: str) -> None:
        assert PG_URL is not None
        source = AsyncSQLAlchemySource(
            PG_URL,
            "SELECT count(*) FROM generate_series(1, 2000000000)",
            engine_options={"connect_args": {"server_settings": {"statement_timeout": "200"}}},
            allow_free_query=True,
        )
        async with source:
            with pytest.raises(Exception, match="statement timeout|canceling"):
                [d async for d in source.aiter_documents()]


@pytest.mark.asyncio
class TestChanges:
    async def test_incremental_with_watermark(self, table: str) -> None:
        assert PG_URL is not None
        async with _source(table) as source:
            first = [d["id"] async for d in source.aiter_changes(T0 - timedelta(days=1))]
            assert first == list(range(N))
            assert source.watermark == (T0 + timedelta(days=12), N - 1)
            assert [d["id"] async for d in source.aiter_changes(*source.watermark)] == []

            engine = create_async_engine(PG_URL)
            try:
                async with engine.begin() as conn:
                    await conn.execute(
                        text(
                            f"UPDATE {table} SET updated = :u, title = 'edited' WHERE id IN (3, 4)"
                        ),
                        {"u": T0 + timedelta(days=30)},
                    )
            finally:
                await engine.dispose()
            since, since_id = source.watermark
            changed = [d async for d in source.aiter_changes(since, since_id)]
        assert [d["id"] for d in changed] == [3, 4]
        assert all(d["title"] == "edited" for d in changed)


@pytest.mark.asyncio
class TestEndToEnd:
    async def test_aindex_then_search(self, table: str, tmp_path: Path) -> None:
        # aindex writes raw values (SearchView coerces): cast numeric and jsonb in SQL.
        columns = (
            "id, big, price::float8 AS price, body, title, active, created, updated, born, "
            "uid::text AS uid"
        )
        async with AsyncSQLAlchemySource(
            PG_URL or "",
            f"SELECT {columns}, meta::text AS meta FROM {table} ORDER BY id",
            fetch_size=6,
            allow_free_query=True,
        ) as source:
            schema = await source.adiscover_schema()
            ix = create_in(str(_mkdir(tmp_path / "ix")), schema)
            report = await aindex(source, ix, batch_size=8, commit_every=1)
        assert report.documents == N
        _assert_search(str(tmp_path / "ix"))

    async def test_searchview_abuild_arefresh(self, table: str, tmp_path: Path) -> None:
        assert PG_URL is not None
        async with _source(table) as source:
            # update_document needs a unique key to replace a changed row.
            view = SearchView(
                "pg",
                source,
                incremental_field="updated",
                fields={"id": ID(unique=True, stored=True)},
            )
            ix = await view.abuild(str(tmp_path / "view"))
            assert ix.doc_count() == N
            _assert_search(str(tmp_path / "view"))
            with ix.searcher() as searcher:
                # price is numeric(10, 2): 1.50 must not be truncated to 1.
                hits = searcher.search(NumericRange("price", 1.4, 1.6))
                assert [h["id"] for h in hits] == ["1"]

            engine = create_async_engine(PG_URL)
            try:
                async with engine.begin() as conn:
                    await conn.execute(
                        text(f"UPDATE {table} SET body = 'rare zebra', updated = :u WHERE id = 5"),
                        {"u": T0 + timedelta(days=40)},
                    )
            finally:
                await engine.dispose()
            assert await view.arefresh() >= 1
        with open_dir(str(tmp_path / "view")).searcher() as searcher:
            hits = searcher.search(QueryParser("body", searcher.schema).parse("zebra"))
            assert [h["id"] for h in hits] == ["5"]
            assert searcher.doc_count() == N


def _mkdir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _assert_search(path: str) -> None:
    with open_dir(path).searcher() as searcher:
        assert searcher.doc_count() == N
        hits = searcher.search(QueryParser("body", searcher.schema).parse("cats"), limit=None)
        assert len(hits) == N // 2  # odd ids talk about cats
