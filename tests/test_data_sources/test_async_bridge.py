"""Tests for AsyncBridge, SyncSourceAdapter, AsyncBatchIndexWriter and aindex."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("aiosqlite")
pytest.importorskip("greenlet")

from whoosh import fields  # noqa: E402
from whoosh.index import open_dir  # noqa: E402
from whoosh_modern.data_sources._async_bridge import AsyncBridge, SyncSourceAdapter  # noqa: E402
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource  # noqa: E402
from whoosh_modern.indexing.async_writer import (  # noqa: E402
    AsyncBatchIndexWriter,
    IndexReport,
    aindex,
)
from whoosh_modern.indexing.batch_writer import BatchIndexWriter  # noqa: E402
from whoosh_modern.views import SearchView  # noqa: E402

N = 50


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    import sqlite3

    path = tmp_path / "docs.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE docs (id INTEGER, title TEXT, updated_at TEXT)")
    conn.executemany(
        "INSERT INTO docs VALUES (?, ?, ?)",
        [(i, f"title {i}", f"2024-01-{(i % 28) + 1:02d}") for i in range(1, N + 1)],
    )
    conn.commit()
    conn.close()
    return f"sqlite+aiosqlite:///{path.as_posix()}"


def _source(url: str, **kw: Any) -> AsyncSQLAlchemySource:
    kw.setdefault("incremental_field", "updated_at")
    kw.setdefault("id_field", "id")
    return AsyncSQLAlchemySource(url, "SELECT * FROM docs ORDER BY id", **kw, allow_free_query=True)


def _index(tmp_path: Path, name: str = "ix", numeric: bool = False) -> Any:
    from whoosh.index import create_in

    path = tmp_path / name
    path.mkdir()
    schema = fields.Schema(
        id=fields.NUMERIC(stored=True, unique=True)
        if numeric
        else fields.ID(stored=True, unique=True),
        title=fields.TEXT(stored=True),
    )
    return create_in(str(path), schema)


class FakeSource:
    """Async source with controllable batches and failure."""

    def __init__(self, n: int, fail_after: int | None = None) -> None:
        self.n = n
        self.fail_after = fail_after
        self.produced = 0
        self.closed = False

    async def astream_batches(self, batch_size: int = 1000) -> AsyncIterator[list[dict[str, Any]]]:
        try:
            for start in range(0, self.n, batch_size):
                if self.fail_after is not None and self.produced >= self.fail_after:
                    raise ValueError("producer failed")
                self.produced += 1
                yield [
                    {"id": str(i), "title": f"t{i}"}
                    for i in range(start, min(start + batch_size, self.n))
                ]
                await asyncio.sleep(0)
        finally:
            self.closed = True


class TestBridge:
    def test_run_and_close(self) -> None:
        async def val() -> int:
            return 42

        with AsyncBridge() as bridge:
            assert bridge.run(val()) == 42
            thread = bridge._thread
            assert thread is not None
            assert thread.is_alive()
        assert not thread.is_alive()
        with pytest.raises(RuntimeError, match="closed"):
            bridge.run(val())

    def test_iterate_values_and_error(self) -> None:
        async def gen() -> AsyncIterator[int]:
            for i in range(10):
                yield i
            raise KeyError("bad")

        with AsyncBridge() as bridge:
            got: list[int] = []

            def consume() -> None:
                for item in bridge.iterate(gen, queue_size=2):
                    got.append(item)

            with pytest.raises(KeyError, match="bad"):
                consume()
            assert got == list(range(10))

    def test_early_break_closes_generator(self) -> None:
        state = {"closed": False, "yielded": 0}

        async def gen() -> AsyncIterator[int]:
            try:
                for i in range(1000):
                    state["yielded"] += 1
                    yield i
            finally:
                state["closed"] = True

        with AsyncBridge() as bridge:
            it = bridge.iterate(gen, queue_size=2)
            assert next(it) == 0
            it.close()
            assert state["closed"] is True
            assert state["yielded"] < 1000  # bounded by the queue, not drained

    @pytest.mark.asyncio
    async def test_refuses_running_loop(self) -> None:
        async def val() -> int:
            return 1

        bridge = AsyncBridge()
        with pytest.raises(RuntimeError, match="async API"):
            bridge.run(val())
        with pytest.raises(RuntimeError, match="async API"):
            bridge.iterate(lambda: FakeSource(1).astream_batches())
        adapter = SyncSourceAdapter(FakeSource(1), bridge=bridge)
        with pytest.raises(RuntimeError, match="async API"):
            adapter.stream_batches()
        bridge.close()


class TestAdapter:
    def test_reads(self, db_url: str) -> None:
        with SyncSourceAdapter(_source(db_url, fetch_size=7)) as src:
            assert src.document_count() == N
            assert src.health_check() is True
            assert "title" in src.discover_schema().names()
            docs = list(src.iter_documents())
            assert [d["id"] for d in docs] == list(range(1, N + 1))
            batches = list(src.stream_batches(20))
            assert [len(b) for b in batches] == [20, 20, 10]
            changes = list(src.iter_changes("2024-01-27"))
            assert changes
            assert all(d["updated_at"] > "2024-01-27" for d in changes)
            assert src.watermark is not None
            assert src.name.startswith("sqlalchemy_async")
            assert src.metadata()["owns_engine"] is True

    def test_missing_method_raises_attribute_error(self) -> None:
        with SyncSourceAdapter(FakeSource(3)) as src:
            with pytest.raises(AttributeError, match="aiter_changes"):
                src.iter_changes(0)
            with pytest.raises(AttributeError):
                src.document_count()

    def test_early_break_closes_generator(self) -> None:
        fake = FakeSource(100)
        with SyncSourceAdapter(fake, queue_size=1) as src:
            for batch in src.stream_batches(10):
                assert len(batch) == 10
                break
            else:  # pragma: no cover
                pytest.fail("no batch")
            # generator closed by refcount on break
            deadline = time.time() + 2
            while not fake.closed and time.time() < deadline:
                time.sleep(0.01)
            assert fake.closed
            assert fake.produced < 10

    def test_searchview_build_sync(self, db_url: str, tmp_path: Path) -> None:
        with SyncSourceAdapter(_source(db_url)) as src:
            view = SearchView("v", src, incremental_field="updated_at")
            view.build(str(tmp_path / "view"))
            assert open_dir(str(tmp_path / "view")).doc_count() == N
            assert view.reindex() == N


@pytest.mark.asyncio
class TestAsyncWriter:
    async def test_roundtrip_and_threads(self, tmp_path: Path) -> None:
        import threading

        ix = _index(tmp_path)
        seen: set[int] = set()
        orig = BatchIndexWriter.add_batch

        def spy(self: Any, docs: Any) -> int:
            seen.add(threading.get_ident())
            return orig(self, docs)

        BatchIndexWriter.add_batch = spy  # type: ignore[method-assign]
        try:
            async with AsyncBatchIndexWriter(ix, unique_field="id") as w:
                await w.aadd_batch([{"id": "1", "title": "a"}, {"id": "2", "title": "b"}])
                await w.aadd_batch([{"id": "3", "title": "c"}])
                assert w.doc_count == 3
                assert w.batch_count == 2
        finally:
            BatchIndexWriter.add_batch = orig  # type: ignore[method-assign]
        assert len(seen) == 1
        assert threading.get_ident() not in seen
        assert ix.doc_count() == 3

    async def test_update_delete_changes(self, tmp_path: Path) -> None:
        from whoosh_modern.indexing.changes import Change

        ix = _index(tmp_path)
        async with AsyncBatchIndexWriter(ix) as w:
            await w.aadd_batch([{"id": "1", "title": "a"}, {"id": "2", "title": "b"}])
        async with AsyncBatchIndexWriter(ix) as w:
            assert await w.aupdate_batch([{"id": "1", "title": "z"}]) == 1
            assert await w.adelete_batch(["2"]) == 1
            stats = await w.aapply_changes([Change(op="add", doc={"id": "9", "title": "n"})])
            assert stats.added == 1
        assert ix.doc_count() == 2

    async def test_exception_cancels(self, tmp_path: Path) -> None:
        ix = _index(tmp_path)

        async def body() -> None:
            async with w:
                await w.aadd_batch([{"id": "1", "title": "a"}])
                raise RuntimeError("x")

        w = AsyncBatchIndexWriter(ix)
        with pytest.raises(RuntimeError, match="x"):
            await body()
        assert ix.doc_count() == 0
        await w.acancel()  # idempotent

    async def test_failed_commit_cancels_writer(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ix = _index(tmp_path)
        cancelled: list[bool] = []
        orig_cancel = BatchIndexWriter.cancel

        def boom(self: Any) -> int:
            raise OSError("disk full")

        def spy(self: Any) -> None:
            cancelled.append(True)
            orig_cancel(self)

        monkeypatch.setattr(BatchIndexWriter, "close", boom)
        monkeypatch.setattr(BatchIndexWriter, "cancel", spy)
        w = AsyncBatchIndexWriter(ix)
        await w.aadd_batch([{"id": "1", "title": "a"}])
        with pytest.raises(OSError, match="disk full"):
            await w.aclose()
        assert cancelled == [True]
        monkeypatch.undo()
        # Lock released: a new writer can commit.
        async with AsyncBatchIndexWriter(ix) as w2:
            await w2.aadd_batch([{"id": "2", "title": "b"}])
        assert ix.doc_count() == 1


@pytest.mark.asyncio
class TestAindex:
    async def test_full_index(self, db_url: str, tmp_path: Path) -> None:
        ix = _index(tmp_path, numeric=True)
        reports: list[int] = []
        async with _source(db_url) as src:
            report = await aindex(
                src, ix, batch_size=8, callback=lambda r: reports.append(r.documents)
            )
        assert isinstance(report, IndexReport)
        assert report.documents == N
        assert report.batches == 7
        assert report.elapsed_seconds > 0
        assert reports == [8, 16, 24, 32, 40, 48, 50]
        assert open_dir(ix.storage.folder).doc_count() == N

    async def test_fallback_to_aiter_documents(self, db_url: str, tmp_path: Path) -> None:
        class DocsOnly:
            def __init__(self, inner: AsyncSQLAlchemySource) -> None:
                self.aiter_documents = inner.aiter_documents

        ix = _index(tmp_path, numeric=True)
        async with _source(db_url) as src:
            report = await aindex(DocsOnly(src), ix, batch_size=20)
        assert (report.documents, report.batches) == (N, 3)

    async def test_backpressure(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        ix = _index(tmp_path)
        source = FakeSource(40)
        written = 0
        max_gap = 0
        orig = BatchIndexWriter.add_batch

        def slow(self: Any, docs: Any) -> int:
            nonlocal written
            time.sleep(0.03)
            written += 1
            return orig(self, docs)

        monkeypatch.setattr(BatchIndexWriter, "add_batch", slow)

        def watch(_: IndexReport) -> None:
            nonlocal max_gap
            max_gap = max(max_gap, source.produced - written)

        report = await aindex(source, ix, batch_size=2, queue_size=2, callback=watch)
        assert report.documents == 40
        # queue_size buffered + one blocked in put + one being written
        assert max_gap <= 2 + 2
        assert max_gap >= 2  # producer really ran ahead until blocked

    async def test_producer_error(self, tmp_path: Path) -> None:
        ix = _index(tmp_path)
        source = FakeSource(100, fail_after=3)
        with pytest.raises(ValueError, match="producer failed"):
            await aindex(source, ix, batch_size=10)
        assert source.closed
        assert ix.doc_count() == 0
        with BatchIndexWriter(ix) as w:  # writer lock released
            w.add_batch([{"id": "x", "title": "y"}])

    async def test_producer_error_keeps_committed(self, tmp_path: Path) -> None:
        ix = _index(tmp_path)
        source = FakeSource(100, fail_after=3)
        with pytest.raises(ValueError, match="producer failed"):
            await aindex(source, ix, batch_size=10, commit_every=1)
        assert ix.doc_count() == 30

    async def test_cancellation(self, db_url: str, tmp_path: Path) -> None:
        ix = _index(tmp_path, numeric=True)
        src = _source(db_url, fetch_size=5)
        started = asyncio.Event()

        def cb(_: IndexReport) -> None:
            started.set()

        task = asyncio.create_task(
            aindex(src, ix, batch_size=5, commit_every=1, queue_size=1, callback=cb)
        )
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        pool = src._get_engine().pool
        assert pool.checkedout() == 0
        reopened = open_dir(ix.storage.folder)
        assert reopened.doc_count() % 5 == 0
        assert reopened.doc_count() <= N
        with BatchIndexWriter(reopened) as w:  # still writable
            w.add_batch([{"id": 999, "title": "n"}])
        await src.aclose()

    async def test_cancel_without_commits_leaves_empty_index(self, tmp_path: Path) -> None:
        ix = _index(tmp_path)
        source = FakeSource(1000)
        started = asyncio.Event()
        task = asyncio.create_task(
            aindex(source, ix, batch_size=1, callback=lambda _: started.set())
        )
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert source.closed
        assert open_dir(ix.storage.folder).doc_count() == 0
