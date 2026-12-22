"""Protocols of the enrichment layer.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Protocol

from whoosh_modern.enrichment.models import (
    EnrichmentDispatchResult,
    EnrichmentRequest,
    EnrichmentTask,
    JobIdempotencyKey,
    JobStatus,
    VectorRecord,
)

__all__ = ["EnrichmentDispatcher", "EnrichmentStore", "VectorStore"]


class EnrichmentStore(Protocol):
    """Durable outbox of enrichment jobs."""

    def enqueue_next(
        self,
        index_id: str,
        entries: Sequence[tuple[str, str, str]],
        model_revision: str = "",
        profile_version: str = "",
    ) -> list[int]:
        """Enqueue ``(doc_id, kind, content_hash)`` entries at their next generation."""
        ...

    def enqueue(self, key: JobIdempotencyKey, content_hash: str) -> EnrichmentTask:
        """Record a job as ``PENDING_COMMIT``; an existing key returns the existing task."""
        ...

    def reconcile(
        self, indexed_hash: Callable[[str, str], str | None], index_id: str | None = None
    ) -> dict[str, int]:
        """Resolve ``PENDING_COMMIT`` entries (of ``index_id``) against the index."""
        ...

    def record_delete(self, index_id: str, doc_id: str) -> int:
        """Write a tombstone, cancel the document's open jobs; return the deletion generation."""
        ...

    def claim(
        self,
        owner: str,
        limit: int = 1,
        lease_seconds: float = 60.0,
        *,
        max_attempts: int | None = None,
        kind: str | None = None,
    ) -> list[EnrichmentTask]:
        """Lease up to ``limit`` ready jobs, of ``kind`` if given (expired leases first)."""
        ...

    def complete(self, job_id: int, owner: str) -> bool:
        """Mark a leased job done; False when the lease or the document is gone."""
        ...

    def fail(
        self,
        job_id: int,
        owner: str,
        error: str,
        *,
        retry: bool = True,
        retry_after: float | None = None,
    ) -> bool:
        """Release a leased job as ``READY`` (retry) or ``FAILED``."""
        ...

    def get(self, job_id: int) -> EnrichmentTask | None:
        """Return a task, or None."""
        ...


class VectorStore(Protocol):
    """Side store of vectors with a monotonic change/delete sequence."""

    def put(
        self,
        index_id: str,
        doc_id: str,
        kind: str,
        generation: int,
        model_id: str,
        vector: Sequence[float],
    ) -> bool:
        """Store a vector; False when a newer generation or a tombstone refuses it."""
        ...

    def delete(self, index_id: str, doc_id: str, kind: str, generation: int) -> int:
        """Write a tombstone event and return its ``seq`` (0 if a newer generation refuses it)."""
        ...

    def current_seq(self) -> int:
        """Highest ``seq`` handed out so far (0 when empty)."""
        ...

    def iter_changes(self, since_seq: int = 0) -> Iterator[VectorRecord]:
        """Yield change and delete events with ``seq > since_seq``, in order."""
        ...


class EnrichmentDispatcher(Protocol):
    """Submits enrichment requests to an execution backend."""

    async def dispatch(self, request: EnrichmentRequest) -> EnrichmentDispatchResult:
        """Submit a request."""
        ...

    async def get_status(self, request_id: str) -> JobStatus | None:
        """Return the request's status, or None when unknown."""
        ...
