"""Bridge between async data sources and synchronous callers.

:class:`AsyncBridge` runs coroutines and async generators on a private event
loop living in a daemon thread. :class:`SyncSourceAdapter` uses it to give an
async source (for example
:class:`~whoosh_modern.data_sources.sqlalchemy_async_ds.AsyncSQLAlchemySource`)
the synchronous ``DataSource`` interface, so it works with the sync
``SearchView.build`` and friends.

Loop affinity: connections and engines created on one loop must not be used
on another loop at the same time. Prefer giving the async source a URL: it
then creates its own engine lazily on the bridge loop. An ``AsyncEngine``
supplied by the caller is bound to the loop where it is used first.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Callable,
    Coroutine,
    Iterable,
    Iterator,
)
from typing import Any, TypeVar

from whoosh.fields import Schema

__all__ = ["AsyncBridge", "SyncSourceAdapter", "iter_async_batches", "iter_in_thread"]

T = TypeVar("T")

_DONE = object()


class _Failure:
    """Wrapper carrying a producer exception through the hand-off queue."""

    def __init__(self, exc: BaseException) -> None:
        self.exc = exc


def _check_no_running_loop(what: str) -> None:
    """Refuse to block a thread that runs an event loop.

    Args:
        what: Name of the blocking call, used in the message.

    Raises:
        RuntimeError: If the calling thread has a running event loop.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise RuntimeError(
        f"{what} blocks the calling thread and cannot be used inside a running event "
        "loop. Use the async API instead (e.g. aiter_documents, SearchView.abuild)."
    )


async def close_async_iterator(iterator: Any) -> None:
    """Close an async iterator when it supports ``aclose()``.

    Async generators have ``aclose()``; a hand-written async iterator
    returned by a source may not, and then there is nothing to release.

    Args:
        iterator: The async iterator to close.
    """
    aclose = getattr(iterator, "aclose", None)
    if aclose is not None:
        await aclose()


async def iter_in_thread(iterable: Iterable[T], chunk_size: int = 500) -> AsyncGenerator[T, None]:
    """Yield the items of a blocking iterable without blocking the event loop.

    Items are read ``chunk_size`` at a time in one dedicated thread, so
    memory stays bounded and a thread-bound driver connection (sqlite3)
    always sees the same thread. The iterator is closed when the consumer
    stops early, which releases its cursor.

    Args:
        iterable: A blocking iterable, such as ``source.iter_documents()``.
        chunk_size: Items read per thread hop.

    Yields:
        The items of ``iterable``, in order.
    """
    from concurrent.futures import ThreadPoolExecutor
    from itertools import islice

    iterator = iter(iterable)
    loop = asyncio.get_running_loop()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whoosh-aiter")
    try:
        while chunk := await loop.run_in_executor(
            executor, lambda: list(islice(iterator, chunk_size))
        ):
            for item in chunk:
                yield item
    finally:
        close = getattr(iterator, "close", None)
        if close is not None:
            await loop.run_in_executor(executor, close)
        executor.shutdown(wait=False)


async def iter_async_batches(
    source: Any, batch_size: int
) -> AsyncGenerator[list[dict[str, Any]], None]:
    """Yield document batches from an async source.

    Uses ``astream_batches`` when the source has it, otherwise chunks
    ``aiter_documents``. The underlying generator is always closed, even
    when the consumer stops early, so database connections are released.

    Args:
        source: Async source with ``astream_batches`` or ``aiter_documents``.
        batch_size: Documents per batch.

    Yields:
        Lists of documents.

    Raises:
        ValueError: If ``batch_size`` is below 1.
        TypeError: If the source has neither method.
    """
    if batch_size < 1:
        raise ValueError(f"batch_size must be >= 1, got {batch_size}")
    if hasattr(source, "astream_batches"):
        inner: Any = source.astream_batches(batch_size)
        try:
            async for batch in inner:
                yield batch
        finally:
            await close_async_iterator(inner)
        return
    if not hasattr(source, "aiter_documents"):
        raise TypeError("source has neither astream_batches nor aiter_documents")
    docs: Any = source.aiter_documents()
    try:
        chunk: list[dict[str, Any]] = []
        async for doc in docs:
            chunk.append(doc)
            if len(chunk) >= batch_size:
                yield chunk
                chunk = []
        if chunk:
            yield chunk
    finally:
        await close_async_iterator(docs)


class AsyncBridge:
    """Run coroutines and async generators from synchronous code.

    Owns one daemon thread running its own event loop, started lazily.
    Every public blocking method raises ``RuntimeError`` when called from a
    thread that already runs an event loop.

    Example::

        with AsyncBridge() as bridge:
            value = bridge.run(some_coroutine())
            for item in bridge.iterate(lambda: some_async_generator()):
                ...
    """

    def __init__(self) -> None:
        """Create a bridge; the thread starts on first use."""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._closed = False

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        """Start the loop thread if needed and return the loop.

        Returns:
            The bridge event loop.

        Raises:
            RuntimeError: If the bridge is closed.
        """
        with self._lock:
            if self._closed:
                raise RuntimeError("AsyncBridge is closed")
            if self._loop is None:
                loop = asyncio.new_event_loop()
                started = threading.Event()

                def runner() -> None:
                    asyncio.set_event_loop(loop)
                    loop.call_soon(started.set)
                    loop.run_forever()

                thread = threading.Thread(target=runner, name="whoosh-async-bridge", daemon=True)
                thread.start()
                started.wait()
                self._loop = loop
                self._thread = thread
            return self._loop

    def _run(self, coro: Coroutine[Any, Any, T]) -> T:
        """Run a coroutine on the bridge loop and wait for it (no loop check).

        Args:
            coro: Coroutine to run.

        Returns:
            The coroutine result.
        """
        try:
            loop = self._ensure_loop()
        except BaseException:
            coro.close()
            raise
        return asyncio.run_coroutine_threadsafe(coro, loop).result()

    def run(self, coro: Coroutine[Any, Any, T]) -> T:
        """Run a coroutine on the bridge loop and wait for its result.

        Args:
            coro: Coroutine to run.

        Returns:
            The coroutine result.

        Raises:
            RuntimeError: If called from a thread with a running event loop,
                or if the bridge is closed.
        """
        try:
            _check_no_running_loop("AsyncBridge.run")
        except RuntimeError:
            coro.close()
            raise
        return self._run(coro)

    def iterate(
        self, agen_factory: Callable[[], AsyncIterator[T]], queue_size: int = 4
    ) -> Iterator[T]:
        """Iterate an async generator from synchronous code.

        The generator runs on the bridge loop and pushes items into a bounded
        queue of ``queue_size`` items, so a slow consumer holds the producer
        back. Producer exceptions are re-raised in the consumer. If the
        consumer stops early (``break``, ``close()``), the producer is
        cancelled and the async generator closed.

        Args:
            agen_factory: Callable creating the async generator; called on the
                bridge loop.
            queue_size: Maximum items buffered between producer and consumer.

        Returns:
            A synchronous iterator over the items.

        Raises:
            RuntimeError: If called from a thread with a running event loop.
            ValueError: If ``queue_size`` is below 1.
        """
        _check_no_running_loop("AsyncBridge.iterate")
        if queue_size < 1:
            raise ValueError(f"queue_size must be >= 1, got {queue_size}")
        return self._iterate(agen_factory, queue_size)

    def _iterate(
        self, agen_factory: Callable[[], AsyncIterator[T]], queue_size: int
    ) -> Iterator[T]:
        """Generator behind :meth:`iterate`.

        Args:
            agen_factory: Callable creating the async generator.
            queue_size: Maximum items buffered.

        Yields:
            Items of the async generator.
        """

        async def setup() -> tuple[asyncio.Queue[Any], asyncio.Task[None]]:
            q: asyncio.Queue[Any] = asyncio.Queue(maxsize=queue_size)

            async def produce() -> None:
                agen: Any = None
                try:
                    agen = agen_factory()
                    async for item in agen:
                        await q.put(item)
                    await q.put(_DONE)
                except asyncio.CancelledError:
                    raise
                except BaseException as exc:
                    await q.put(_Failure(exc))
                finally:
                    if agen is not None and hasattr(agen, "aclose"):
                        await agen.aclose()

            return q, asyncio.ensure_future(produce())

        async def stop(task: asyncio.Task[None]) -> None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        q, task = self._run(setup())
        try:
            while True:
                item = self._run(q.get())
                if item is _DONE:
                    return
                if isinstance(item, _Failure):
                    raise item.exc
                yield item
        finally:
            with contextlib.suppress(RuntimeError):
                self._run(stop(task))

    def close(self) -> None:
        """Stop the loop and join the thread. Safe to call twice."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            loop, thread = self._loop, self._thread
            self._loop = None
            self._thread = None
        if loop is None or thread is None:
            return
        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(loop.shutdown_asyncgens(), loop).result(timeout=5)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=5)
        if not thread.is_alive():
            loop.close()

    def __enter__(self) -> AsyncBridge:
        """Return this bridge.

        Returns:
            The bridge.
        """
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the bridge.

        Args:
            *exc_info: Ignored exception information.
        """
        self.close()


class SyncSourceAdapter:
    """Synchronous ``DataSource`` facade over an async source.

    Each method delegates to the async counterpart of the wrapped source
    (``discover_schema`` to ``adiscover_schema``, ``iter_documents`` to
    ``aiter_documents`` and so on). A method whose async counterpart is
    missing raises ``AttributeError`` when called.

    Loop affinity: the wrapped source runs on the bridge loop. Give it a
    URL rather than an ``AsyncEngine`` you also use elsewhere, because an
    engine must not be used on two loops at the same time.

    Example::

        with SyncSourceAdapter(AsyncSQLAlchemySource(url, "SELECT * FROM docs")) as src:
            view = SearchView("docs", src)
            view.build("index_dir")
    """

    def __init__(
        self, async_source: Any, bridge: AsyncBridge | None = None, queue_size: int = 4
    ) -> None:
        """Wrap an async source.

        Args:
            async_source: Source exposing the async methods.
            bridge: Bridge to use. When omitted the adapter creates and owns
                one, closed by :meth:`close`.
            queue_size: Items buffered between the async producer and the
                synchronous consumer.
        """
        self._source = async_source
        self._owns_bridge = bridge is None
        self._bridge = bridge if bridge is not None else AsyncBridge()
        self._queue_size = queue_size

    @property
    def name(self) -> str:
        """str: Name of the wrapped source."""
        return str(getattr(self._source, "name", type(self._source).__name__))

    @property
    def watermark(self) -> Any:
        """Any: ``watermark`` of the wrapped source (``AttributeError`` if none)."""
        return self._source.watermark

    def _need(self, method: str) -> Any:
        """Return an async method of the wrapped source.

        Args:
            method: Method name.

        Returns:
            The bound method.

        Raises:
            AttributeError: If the source lacks the method.
        """
        fn = getattr(self._source, method, None)
        if fn is None:
            raise AttributeError(f"{type(self._source).__name__} has no {method}()")
        return fn

    def discover_schema(self) -> Schema:
        """Discover the schema.

        Returns:
            The Whoosh schema.
        """
        return self._bridge.run(self._need("adiscover_schema")())

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        """Iterate all documents.

        Returns:
            Iterator over documents; closing it closes the async generator.
        """
        _check_no_running_loop("SyncSourceAdapter.iter_documents")
        fn = self._need("aiter_documents")
        return self._bridge.iterate(fn, self._queue_size)

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        """Iterate documents in batches.

        Args:
            batch_size: Documents per batch.

        Returns:
            Iterator over lists of documents.
        """
        _check_no_running_loop("SyncSourceAdapter.stream_batches")
        if not hasattr(self._source, "astream_batches"):
            self._need("aiter_documents")
        return self._bridge.iterate(
            lambda: iter_async_batches(self._source, batch_size), self._queue_size
        )

    def iter_changes(self, since: Any, since_id: Any = None) -> Iterator[dict[str, Any]]:
        """Iterate documents changed after a watermark.

        Args:
            since: Last incremental value already processed.
            since_id: Last id already processed for ``since``; forwarded only
                when not ``None``.

        Returns:
            Iterator over changed documents.
        """
        _check_no_running_loop("SyncSourceAdapter.iter_changes")
        fn = self._need("aiter_changes")
        if since_id is None:
            return self._bridge.iterate(lambda: fn(since), self._queue_size)
        return self._bridge.iterate(lambda: fn(since, since_id), self._queue_size)

    def document_count(self) -> int:
        """Count documents.

        Returns:
            Number of documents.
        """
        return self._bridge.run(self._need("adocument_count")())

    def health_check(self, timeout: float = 5.0) -> bool:
        """Check the source is reachable.

        Args:
            timeout: Seconds to wait.

        Returns:
            True when healthy.
        """
        return self._bridge.run(self._need("ahealth_check")(timeout))

    def metadata(self) -> dict[str, Any]:
        """Return the wrapped source metadata.

        Returns:
            Metadata dict.
        """
        fn = self._need("metadata")
        return fn()

    def close(self) -> None:
        """Close the wrapped source, then the bridge when owned."""
        try:
            aclose = getattr(self._source, "aclose", None)
            if aclose is not None:
                self._bridge.run(aclose())
        finally:
            if self._owns_bridge:
                self._bridge.close()

    def __enter__(self) -> SyncSourceAdapter:
        """Return this adapter.

        Returns:
            The adapter.
        """
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the adapter.

        Args:
            *exc_info: Ignored exception information.
        """
        self.close()
