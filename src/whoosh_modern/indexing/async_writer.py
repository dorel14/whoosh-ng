"""Asynchronous batch indexing.

:class:`AsyncBatchIndexWriter` runs a
:class:`~whoosh_modern.indexing.batch_writer.BatchIndexWriter` on one
dedicated thread so the event loop is never blocked and the (thread-bound)
core writer is always used from the same thread. :func:`aindex` streams an
async source into an index with bounded memory.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Any, TypeVar

from whoosh.index import Index
from whoosh.query import Query
from whoosh_modern.data_sources._async_bridge import iter_async_batches
from whoosh_modern.indexing.batch_writer import BatchIndexWriter
from whoosh_modern.indexing.changes import Change, ChangeStats

__all__ = ["AsyncBatchIndexWriter", "IndexReport", "aindex"]

T = TypeVar("T")

_DONE = object()


class AsyncBatchIndexWriter:
    """Async wrapper around :class:`BatchIndexWriter`.

    Every writer call runs on one dedicated thread
    (``ThreadPoolExecutor(max_workers=1)``), in call order.

    Example::

        async with AsyncBatchIndexWriter(index, commit_every=10) as writer:
            await writer.aadd_batch(docs)
            await writer.aupdate_document(id="1", title="New title")
            await writer.acommit()  # visible now, writer still open
    """

    def __init__(self, index: Index, **batch_writer_kwargs: Any) -> None:
        """Create the writer.

        Args:
            index: Index to write into.
            **batch_writer_kwargs: Forwarded to :class:`BatchIndexWriter`.
        """
        self._writer = BatchIndexWriter(index, **batch_writer_kwargs)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whoosh-writer")
        self._finished = False

    async def _call(self, fn: Callable[..., T], *args: Any) -> T:
        """Run a writer call on the writer thread.

        Args:
            fn: Callable to run.
            *args: Positional arguments.

        Returns:
            The call result.
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, partial(fn, *args))

    async def aadd_batch(self, docs: list[dict[str, Any]]) -> int:
        """Add documents.

        Args:
            docs: Documents to add.

        Returns:
            Number of documents added.
        """
        return await self._call(self._writer.add_batch, docs)

    async def aupdate_batch(self, docs: list[dict[str, Any]]) -> int:
        """Upsert documents by unique field.

        Args:
            docs: Documents to upsert.

        Returns:
            Number of documents written.
        """
        return await self._call(self._writer.update_batch, docs)

    async def adelete_batch(self, ids: Iterable[str]) -> int:
        """Delete documents by unique field value.

        Args:
            ids: Values of the unique field.

        Returns:
            Number of delete operations issued.
        """
        return await self._call(self._writer.delete_batch, list(ids))

    async def adelete_by_term(self, field: str, value: Any) -> int:
        """Delete documents holding ``value`` as a term of ``field``.

        Args:
            field: An indexed field of the schema.
            value: The term text.

        Returns:
            Number of documents deleted.
        """
        return await self._call(self._writer.delete_by_term, field, value)

    async def adelete_by_query(self, query: Query | str) -> int:
        """Delete documents matching a query.

        Args:
            query: A ``Query``, or a query string parsed against the schema.

        Returns:
            Number of documents deleted.
        """
        return await self._call(self._writer.delete_by_query, query)

    async def aapply_changes(self, changes: Iterable[Change]) -> ChangeStats:
        """Apply add/update/delete changes.

        Args:
            changes: Change records.

        Returns:
            Counts of applied operations.
        """
        return await self._call(self._writer.apply_changes, list(changes))

    async def aadd_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Add one document, buffered until a full batch (see ``add_document``).

        Args:
            doc: The document as a dict. Mutually exclusive with ``fields``.
            **fields: The document as keyword arguments.

        Raises:
            TypeError: If both ``doc`` and keyword fields are given, or neither.
        """
        await self._call(partial(self._writer.add_document, doc, **fields))

    async def aupdate_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Upsert one document by unique field.

        Args:
            doc: The document as a dict. Mutually exclusive with ``fields``.
            **fields: The document as keyword arguments.

        Raises:
            TypeError: If both ``doc`` and keyword fields are given, or neither.
            ValueError: If no valid unique field is available.
        """
        await self._call(partial(self._writer.update_document, doc, **fields))

    async def adelete_document(self, doc_id: str) -> None:
        """Delete one document by unique field value.

        Args:
            doc_id: Value of the unique field.

        Raises:
            ValueError: If no valid unique field is available.
        """
        await self._call(self._writer.delete_document, doc_id)

    async def acommit(self) -> None:
        """Commit everything written so far; the writer stays usable.

        Committed documents are visible to new searchers and survive a later
        :meth:`acancel`.
        """
        await self._call(self._writer.commit)

    async def aclose(self) -> int:
        """Commit pending documents and release the writer thread.

        Returns:
            Number of documents added since the last close.
        """
        if self._finished:
            return 0
        try:
            return await self._call(self._writer.close)
        except BaseException:
            # A failed commit leaves the core writer open: cancel it so its
            # index lock is released.
            with contextlib.suppress(Exception):
                await asyncio.shield(self._call(self._writer.cancel))
            raise
        finally:
            self._finished = True
            self._executor.shutdown(wait=False)

    async def acancel(self) -> None:
        """Drop uncommitted documents and release the writer thread.

        Queued after any call still running, so it never races the writer.
        Safe to call more than once.
        """
        if self._finished:
            return
        self._finished = True
        try:
            await asyncio.shield(self._call(self._writer.cancel))
        finally:
            self._executor.shutdown(wait=False)

    async def __aenter__(self) -> AsyncBatchIndexWriter:
        """Return this writer.

        Returns:
            The writer.
        """
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: Any
    ) -> None:
        """Commit on success, cancel on any exception (including cancellation).

        Args:
            exc_type: Exception type, if any.
            exc: Exception instance, if any.
            tb: Traceback, if any.
        """
        if exc_type is None:
            await self.aclose()
        else:
            await self.acancel()

    @property
    def doc_count(self) -> int:
        """int: Documents added so far."""
        return self._writer.doc_count

    @property
    def batch_count(self) -> int:
        """int: Batches added so far."""
        return self._writer.batch_count


@dataclass
class IndexReport:
    """Progress and final result of :func:`aindex`.

    Attributes:
        documents: Documents written so far.
        batches: Batches written so far.
        elapsed_seconds: Seconds since the run started.
    """

    documents: int = 0
    batches: int = 0
    elapsed_seconds: float = 0.0


class _Failure:
    """Producer exception carried through the queue."""

    def __init__(self, exc: BaseException) -> None:
        self.exc = exc


async def aindex(
    source: Any,
    index: Index,
    *,
    batch_size: int = 1000,
    commit_every: int | None = None,
    queue_size: int = 4,
    callback: Callable[[IndexReport], None] | None = None,
    **writer_kwargs: Any,
) -> IndexReport:
    """Stream an async source into an index.

    A producer task reads ``source.astream_batches(batch_size)`` (or chunks
    ``aiter_documents()``) into a bounded queue; the consumer writes through
    :class:`AsyncBatchIndexWriter`. On any error or cancellation the producer
    is cancelled and its generator closed (connections go back to the pool),
    the writer is cancelled and the exception is re-raised. The index stays
    valid and holds only committed documents.

    Args:
        source: Async source.
        index: Target index.
        batch_size: Documents per batch.
        commit_every: Commit every N batches; ``None`` commits once at the end.
        queue_size: Maximum batches buffered between reader and writer.
        callback: Called with the progress report after each batch.
        **writer_kwargs: Forwarded to :class:`BatchIndexWriter`.

    Returns:
        The final :class:`IndexReport`.

    Raises:
        ValueError: If ``queue_size`` or ``batch_size`` is below 1.
    """
    if queue_size < 1:
        raise ValueError(f"queue_size must be >= 1, got {queue_size}")
    started = time.perf_counter()
    report = IndexReport()
    queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=queue_size)
    batches = iter_async_batches(source, batch_size)

    async def produce() -> None:
        try:
            async for batch in batches:
                await queue.put(batch)
            await queue.put(_DONE)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:
            await queue.put(_Failure(exc))
        finally:
            await batches.aclose()

    writer = AsyncBatchIndexWriter(
        index, batch_size=batch_size, commit_every=commit_every, **writer_kwargs
    )
    producer = asyncio.ensure_future(produce())
    try:
        while True:
            item = await queue.get()
            if item is _DONE:
                break
            if isinstance(item, _Failure):
                raise item.exc
            await writer.aadd_batch(item)
            report.documents += len(item)
            report.batches += 1
            report.elapsed_seconds = time.perf_counter() - started
            if callback is not None:
                callback(report)
        await writer.aclose()
    except BaseException:
        producer.cancel()
        with contextlib.suppress(BaseException):
            await asyncio.gather(producer, return_exceptions=True)
        await writer.acancel()
        raise
    report.elapsed_seconds = time.perf_counter() - started
    return report
