"""Tests for SearchView.abuild / arefresh / areindex."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("aiosqlite")
pytest.importorskip("greenlet")

from whoosh.fields import ID, NUMERIC, TEXT, Schema  # noqa: E402
from whoosh.index import open_dir  # noqa: E402
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource  # noqa: E402
from whoosh_modern.exceptions import ValidationError  # noqa: E402
from whoosh_modern.views import SearchView  # noqa: E402

ROWS = [(i, f"title {i}", f"2024-01-{i:02d}") for i in range(1, 6)]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "docs.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE docs (id INTEGER, title TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO docs VALUES (?, ?, ?)", ROWS)
    conn.commit()
    conn.close()
    return path


def _source(path: Path) -> AsyncSQLAlchemySource:
    return AsyncSQLAlchemySource(
        f"sqlite+aiosqlite:///{path.as_posix()}",
        "SELECT * FROM docs ORDER BY id",
        incremental_field="updated_at",
        id_field="id",
        allow_free_query=True,
    )


def _add_row(path: Path, row: tuple[Any, ...]) -> None:
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO docs VALUES (?, ?, ?)", row)
    conn.commit()
    conn.close()


@pytest.mark.asyncio
class TestAsyncSource:
    async def test_abuild(self, db_path: Path, tmp_path: Path) -> None:
        async with _source(db_path) as src:
            view = SearchView("v", src, incremental_field="updated_at")
            ix = await view.abuild(str(tmp_path / "ix"))
            assert ix.doc_count() == 5
            assert len(view._validation_results) == 4
        assert (tmp_path / "ix" / "schema_metadata.json").exists()
        assert open_dir(str(tmp_path / "ix")).doc_count() == 5

    async def test_refresh_incremental_and_watermark(self, db_path: Path, tmp_path: Path) -> None:
        async with _source(db_path) as src:
            view = SearchView(
                "v",
                src,
                incremental_field="updated_at",
                fields={"id": ID(stored=True, unique=True)},
            )
            await view.abuild(str(tmp_path / "ix"))
            assert await view.arefresh() == 5  # first refresh from datetime.min: all rows
            assert view._last_sync_value == "2024-01-05"
            assert await view.arefresh() == 0
            _add_row(db_path, (6, "title 6", "2024-01-06"))
            _add_row(db_path, (7, "title 7", "2024-01-07"))
            assert await view.arefresh() == 2
            assert view._last_sync_value == "2024-01-07"
            assert await view.arefresh() == 0
        ix = open_dir(str(tmp_path / "ix"))
        assert ix.doc_count() == 7  # updates replaced, new rows added

    async def test_refresh_before_build_and_without_field(
        self, db_path: Path, tmp_path: Path
    ) -> None:
        async with _source(db_path) as src:
            view = SearchView("v", src, incremental_field="updated_at")
            with pytest.raises(RuntimeError, match="not built"):
                await view.arefresh()
            plain = SearchView("p", src)
            await plain.abuild(str(tmp_path / "ix"))
            assert await plain.arefresh() == 0

    async def test_areindex(self, db_path: Path, tmp_path: Path) -> None:
        async with _source(db_path) as src:
            view = SearchView("v", src)
            with pytest.raises(RuntimeError, match="not built"):
                await view.areindex()
            await view.abuild(str(tmp_path / "ix"))
            assert await view.areindex() == 5
        # a full reindex replaces the documents: no duplicate
        assert open_dir(str(tmp_path / "ix")).doc_count() == 5

    async def test_strict_validation_failure(self, tmp_path: Path) -> None:
        class BadValues:
            async def adiscover_schema(self) -> Any:
                return Schema(n=NUMERIC(stored=True))

            async def aiter_documents(self) -> Any:
                yield {"n": "not a number"}

        strict = SearchView("s", BadValues(), strict=True)
        with pytest.raises(ValidationError):
            await strict.abuild(str(tmp_path / "strict"))
        assert any(not r.passed for r in strict._validation_results)

    async def test_strict_validation_failure_reading_error(self, tmp_path: Path) -> None:
        class Broken:
            async def adiscover_schema(self) -> Any:
                return Schema(id=ID(stored=True), title=TEXT(stored=True))

            async def aiter_documents(self) -> Any:
                yield {"id": "1", "title": "a"}
                raise OSError("read failed")

        view = SearchView("s", Broken(), strict=True)
        with pytest.raises(ValidationError):
            await view.abuild(str(tmp_path / "ix"))
        assert any("read failed" in e for r in view._validation_results for e in r.errors)


class SyncOnly:
    """Plain synchronous source (no async methods)."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def discover_schema(self) -> Any:
        return Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True))

    def iter_documents(self) -> Any:
        return iter(self.rows)

    def iter_changes(self, since: Any) -> Any:
        return iter([r for r in self.rows if r["ts"] > since])


@pytest.mark.asyncio
class TestSyncSourceFallback:
    async def test_to_thread_path(self, tmp_path: Path) -> None:
        rows = [{"id": str(i), "title": f"t{i}", "ts": i} for i in range(1, 4)]
        view = SearchView("v", SyncOnly(rows), incremental_field="ts")
        ix = await view.abuild(str(tmp_path / "ix"))
        assert ix.doc_count() == 3
        assert await view.areindex() == 3
        view._last_sync_value = 1
        assert await view.arefresh() == 2  # rows with ts > 1
        assert view._last_sync_value == 3


class StreamOnly:
    """Async source exposing only adiscover_schema and astream_batches."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.closed = 0

    async def adiscover_schema(self) -> Schema:
        return Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True))

    async def astream_batches(self, batch_size: int = 1000) -> Any:
        try:
            for start in range(0, len(self.rows), batch_size):
                yield self.rows[start : start + batch_size]
        finally:
            self.closed += 1


@pytest.mark.asyncio
async def test_abuild_with_astream_batches_only(tmp_path: Path) -> None:
    rows = [{"id": str(i), "title": f"t{i}"} for i in range(1, 251)]
    source = StreamOnly(rows)
    ix = await SearchView("v", source).abuild(str(tmp_path / "ix"))
    assert ix.doc_count() == 250
    assert source.closed == 2  # validation sample and indexing both closed their stream


class _PlainAsyncIterator:
    """Hand-written async iterator without ``aclose()``."""

    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    def __aiter__(self) -> _PlainAsyncIterator:
        return self

    async def __anext__(self) -> Any:
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


class PlainIteratorSource:
    """Async source whose methods return iterators lacking ``aclose()``."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    async def adiscover_schema(self) -> Schema:
        return Schema(
            id=ID(stored=True, unique=True), title=TEXT(stored=True), ts=NUMERIC(stored=True)
        )

    def astream_batches(self, batch_size: int = 1000) -> _PlainAsyncIterator:
        return _PlainAsyncIterator(
            [self.rows[i : i + batch_size] for i in range(0, len(self.rows), batch_size)]
        )

    def aiter_documents(self) -> _PlainAsyncIterator:
        return _PlainAsyncIterator(self.rows)

    def aiter_changes(self, since: Any) -> _PlainAsyncIterator:
        return _PlainAsyncIterator([r for r in self.rows if r["ts"] > since])


@pytest.mark.asyncio
async def test_iterators_without_aclose(tmp_path: Path) -> None:
    from whoosh_modern.data_sources._async_bridge import iter_async_batches

    rows = [{"id": str(i), "title": f"t{i}", "ts": i} for i in range(1, 6)]
    source = PlainIteratorSource(rows)
    batches = [b async for b in iter_async_batches(source, 2)]
    assert [len(b) for b in batches] == [2, 2, 1]
    view = SearchView("v", source, incremental_field="ts")
    ix = await view.abuild(str(tmp_path / "ix"))
    assert ix.doc_count() == 5
    view._last_sync_value = 3
    assert await view.arefresh() == 2
