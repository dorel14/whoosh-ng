"""Concurrency-safety tests for locks, writers, hooks, event bus and plugins.

Covers P0-7: ``AsyncLock`` reuse across event loops and threads, prompt
``LockError`` when the index is already locked, thread-safe hook registry and
event bus, and a thread-safe ``PluginManager.default`` singleton. All tests use
``threading.Barrier`` for synchronisation instead of sleeps.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields, hooks
from whoosh.async_writer import AsyncWriter
from whoosh.event_bus import DocumentIndexed, EventBus
from whoosh.index import LockError, create_in
from whoosh.locking import AsyncLock
from whoosh.plugins.manager import PluginManager


def _run_threads(target: Any, count: int) -> list[BaseException]:
    """Run ``target(i)`` in ``count`` threads released together; collect errors."""
    barrier = threading.Barrier(count)
    errors: list[BaseException] = []

    def wrapper(i: int) -> None:
        try:
            barrier.wait(timeout=5)
            target(i)
        except BaseException as exc:  # noqa: BLE001 - surfaced to the test
            errors.append(exc)

    threads = [threading.Thread(target=wrapper, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    return errors


# --- AsyncLock ---------------------------------------------------------------


def test_async_lock_across_event_loops() -> None:
    lock = AsyncLock()

    async def use() -> bool:
        async with lock:
            return lock.locked

    assert asyncio.run(use()) is True
    assert asyncio.run(use()) is True
    assert not lock.locked


def test_async_lock_from_thread_loop() -> None:
    lock = AsyncLock()
    asyncio.run(lock.acquire())  # first bound to a loop that is now closed
    lock.release()
    result: list[bool] = []

    def worker() -> None:
        async def go() -> bool:
            ok = await lock.acquire(timeout=2)
            lock.release()
            return ok

        result.append(asyncio.run(go()))

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=5)
    assert result == [True]


def test_async_lock_timeout_when_held() -> None:
    lock = AsyncLock()

    async def go() -> tuple[bool, bool]:
        assert await lock.acquire()
        return await lock.acquire(timeout=0.05), await lock.acquire_nowait()

    assert asyncio.run(go()) == (False, False)


# --- AsyncWriter / LockError ---------------------------------------------------


def _make_index(path: Path) -> Any:
    schema = fields.Schema(id=fields.ID(stored=True), text=fields.TEXT)
    return create_in(str(path), schema)


def test_second_sync_writer_gets_lockerror_promptly(tmp_path: Path) -> None:
    ix = _make_index(tmp_path)
    holder = ix.writer()
    try:
        start = time.monotonic()
        with pytest.raises(LockError):
            ix.writer()
        assert time.monotonic() - start < 2
    finally:
        holder.cancel()


@pytest.mark.asyncio
async def test_async_writer_commit_timeout_raises_lockerror(tmp_path: Path) -> None:
    ix = _make_index(tmp_path)
    holder = ix.writer()
    try:
        w = AsyncWriter(ix, delay=0.02)
        w.add_document(id="1", text="hello")
        start = time.monotonic()
        with pytest.raises(LockError):
            await w.commit(timeout=0.2)
        assert time.monotonic() - start < 3
    finally:
        holder.cancel()


def test_async_writer_concurrent_buffering(tmp_path: Path) -> None:
    ix = _make_index(tmp_path)
    holder = ix.writer()  # forces buffering mode
    try:
        w = AsyncWriter(ix)
        assert w._writer is None
        errors = _run_threads(
            lambda i: [w.add_document(id=f"{i}-{n}", text="x") for n in range(50)], 8
        )
        assert errors == []
        assert len(w.events) == 8 * 50
    finally:
        holder.cancel()



@pytest.mark.asyncio
async def test_async_writer_event_recorded_during_commit_is_not_lost(tmp_path: Path) -> None:
    """A write recorded after the replay but before commit reaches the index.

    Before the fix the background writer was never published, so such a write
    was buffered after the replay snapshot and silently dropped.
    """
    ix = _make_index(tmp_path)
    holder = ix.writer()  # force buffering mode
    w = AsyncWriter(ix, delay=0.02)
    w.add_document(id="1", text="hello")

    real_writer = ix.writer

    def writer_with_late_event(**kwargs: Any) -> Any:
        inner = real_writer(**kwargs)
        real_commit = inner.commit

        def commit(*a: Any, **k: Any) -> None:
            w.add_document(id="2", text="late")
            real_commit(*a, **k)

        inner.commit = commit
        return inner

    ix.writer = writer_with_late_event  # type: ignore[method-assign]
    holder.cancel()
    await w.commit(timeout=5)
    assert w.events == []
    with ix.searcher() as s:
        assert sorted(d["id"] for d in s.documents()) == ["1", "2"]


# --- hooks / event bus ---------------------------------------------------------


def test_hooks_concurrent_register_and_get() -> None:
    hooks.clear_hooks("concurrency")
    per_thread = 200

    def target(i: int) -> None:
        for _ in range(per_thread):
            hooks.register_hook("concurrency", hooks.hookimpl(lambda: None))
            snapshot = hooks.get_hooks("concurrency")
            assert isinstance(snapshot, list)

    try:
        assert _run_threads(target, 8) == []
        assert len(hooks.get_hooks("concurrency")) == 8 * per_thread
        # Mutating the returned snapshot must not affect the registry.
        hooks.get_hooks("concurrency").clear()
        assert len(hooks.get_hooks("concurrency")) == 8 * per_thread
    finally:
        hooks.clear_hooks("concurrency")


def test_event_bus_concurrent_subscribe_publish() -> None:
    bus = EventBus()
    per_thread = 200

    def target(i: int) -> None:
        for n in range(per_thread):
            if i % 2 == 0:
                bus.subscribe(DocumentIndexed)(lambda e: None)  # type: ignore[arg-type,return-value]
            else:
                bus.publish(DocumentIndexed(document_id=str(n)))

    assert _run_threads(target, 8) == []
    assert len(bus._listeners[DocumentIndexed]) == 4 * per_thread


# --- PluginManager -------------------------------------------------------------


def test_plugin_manager_default_is_singleton_under_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(PluginManager, "default", None)
    monkeypatch.setattr(PluginManager, "_load", lambda self, group, strict=False: None)
    seen: list[PluginManager | None] = []

    def target(i: int) -> None:
        PluginManager.load_plugins()
        seen.append(PluginManager.default)

    assert _run_threads(target, 16) == []
    assert len(seen) == 16
    assert all(m is seen[0] for m in seen)
    assert seen[0] is not None
