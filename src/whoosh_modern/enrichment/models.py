"""Job vocabulary and enrichment records.

Generic job types (:class:`JobStatus`, :class:`JobLease`, :class:`JobAttempt`,
:class:`JobIdempotencyKey`) carry no vector wording, so they can move to a
shared ``whoosh_modern/jobs`` package when a second client needs them. The
enrichment records (:class:`EnrichmentTask`, :class:`VectorRecord`) add the
document id, the ``content_hash`` of the indexed content and the deletion
generation used by outbox reconciliation.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

__all__ = [
    "EnrichmentDispatchResult",
    "EnrichmentRequest",
    "EnrichmentTask",
    "IllegalTransitionError",
    "JobAttempt",
    "JobIdempotencyKey",
    "JobLease",
    "JobReport",
    "JobStatus",
    "QueueStatus",
    "SparseRecord",
    "VectorRecord",
]


class JobStatus(StrEnum):
    """Lifecycle of a job. Only the transitions of :data:`TRANSITIONS` are legal."""

    PENDING_COMMIT = "pending_commit"  # recorded before the index commit
    READY = "ready"  # content confirmed in the index, waiting for a worker
    LEASED = "leased"  # claimed by a worker until the lease expires
    DONE = "done"
    FAILED = "failed"  # explicit retry moves it back to READY
    DISCARDED = "discarded"  # indexed content differs from the recorded hash
    CANCELLED = "cancelled"  # the document was deleted

    @property
    def terminal(self) -> bool:
        """True when no transition leaves this status."""
        return not TRANSITIONS[self]

    def can_become(self, new: JobStatus) -> bool:
        """True when ``self -> new`` is a legal transition."""
        return new in TRANSITIONS[self]


TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.PENDING_COMMIT: frozenset(
        {JobStatus.READY, JobStatus.DISCARDED, JobStatus.CANCELLED}
    ),
    JobStatus.READY: frozenset({JobStatus.LEASED, JobStatus.DISCARDED, JobStatus.CANCELLED}),
    JobStatus.LEASED: frozenset(
        {
            JobStatus.DONE,
            JobStatus.FAILED,
            JobStatus.READY,
            JobStatus.DISCARDED,
            JobStatus.CANCELLED,
        }
    ),
    JobStatus.FAILED: frozenset({JobStatus.READY, JobStatus.CANCELLED}),
    JobStatus.DONE: frozenset(),
    JobStatus.DISCARDED: frozenset(),
    JobStatus.CANCELLED: frozenset(),
}


class IllegalTransitionError(ValueError):
    """Raised for a status change outside :data:`TRANSITIONS`."""


@dataclass(frozen=True)
class JobLease:
    """Exclusive claim of a job by a worker, valid until ``expires_at`` (epoch seconds)."""

    job_id: int
    owner: str
    expires_at: float

    def expired(self, now: float) -> bool:
        """True when the lease no longer protects the job at ``now``."""
        return now >= self.expires_at


@dataclass(frozen=True)
class JobAttempt:
    """One execution attempt of a job."""

    job_id: int
    attempt: int
    owner: str
    started_at: float
    finished_at: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class JobIdempotencyKey:
    """Identity of a unit of work: delivering it twice must do it once."""

    index_id: str
    doc_id: str
    generation: int
    kind: str
    model_revision: str = ""
    profile_version: str = ""

    def __str__(self) -> str:
        parts = (
            self.index_id,
            self.doc_id,
            str(self.generation),
            self.kind,
            self.model_revision,
            self.profile_version,
        )
        return "\x1f".join(parts)


@dataclass(frozen=True)
class EnrichmentTask:
    """An outbox entry. ``content_hash`` is the hash of the content that was indexed."""

    job_id: int
    key: JobIdempotencyKey
    content_hash: str
    deletion_generation: int
    status: JobStatus
    attempts: int = 0
    lease: JobLease | None = None
    last_error: str | None = None
    not_before: float | None = None  # retry backoff: not claimable before this time


@dataclass(frozen=True)
class VectorRecord:
    """A change or a deletion event of the vector store; ``vector`` is None for a tombstone."""

    seq: int
    index_id: str
    doc_id: str
    kind: str
    generation: int
    model_id: str
    vector: tuple[float, ...] | None

    @property
    def deleted(self) -> bool:
        """True for a tombstone."""
        return self.vector is None


@dataclass(frozen=True)
class SparseRecord:
    """A sparse vector (``{term: weight}``) or its tombstone (``vector`` is None)."""

    index_id: str
    doc_id: str
    kind: str
    generation: int
    model_id: str
    vector: dict[str, float] | None

    @property
    def deleted(self) -> bool:
        """True for a tombstone."""
        return self.vector is None


@dataclass(frozen=True)
class EnrichmentRequest:
    """Dispatch message: stable ids only, never document content or vectors."""

    index_id: str
    document_ids: tuple[str, ...]
    kind: str
    profile_id: str = ""
    schema_version: int = 1
    correlation_id: str = ""
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EnrichmentDispatchResult:
    """Outcome of :meth:`EnrichmentDispatcher.dispatch`."""

    request_id: str
    accepted: bool


@dataclass(frozen=True)
class JobReport:
    """Generic job status any job client (enrichment, sync, backup) can publish.

    Attributes:
        type: Job family, e.g. ``"enrichment.dense"``.
        target: What the job works on, e.g. the index id.
        state: ``idle``, ``running``, ``paused`` or ``failed``.
        progress: Completed fraction in ``[0, 1]``.
        errors: A few recent error messages.
    """

    type: str
    target: str
    state: str
    progress: float
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form."""
        return {
            "type": self.type,
            "target": self.target,
            "state": self.state,
            "progress": self.progress,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class QueueStatus:
    """Outbox state of one index and kind.

    Attributes:
        counts: Jobs per :class:`JobStatus` value (only non-empty ones).
        depth: Jobs waiting for a worker (``ready``).
        oldest_ready_age: Seconds since the oldest ``ready`` job was created
            (backlog age), None when none is waiting.
        failed: Dead-lettered jobs, see ``requeue_failed``.
        progress: ``done / total``, 1.0 for an empty queue.
        paused: True when runners do not claim this queue.
        errors: ``last_error`` of the most recent failed jobs (at most 5).
    """

    index_id: str
    kind: str
    counts: dict[str, int]
    depth: int
    oldest_ready_age: float | None
    failed: int
    progress: float
    paused: bool
    errors: tuple[str, ...] = ()

    @property
    def total(self) -> int:
        """All jobs ever queued for this index and kind."""
        return sum(self.counts.values())

    def report(self) -> JobReport:
        """The generic :class:`JobReport` view."""
        active = self.depth + self.counts.get("leased", 0) + self.counts.get("pending_commit", 0)
        state = (
            "paused"
            if self.paused
            else "running"
            if active
            else "failed"
            if self.failed
            else "idle"
        )
        return JobReport(
            f"enrichment.{self.kind}", self.index_id, state, self.progress, self.errors
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form."""
        return {
            "index_id": self.index_id,
            "kind": self.kind,
            "counts": dict(self.counts),
            "total": self.total,
            "depth": self.depth,
            "oldest_ready_age": self.oldest_ready_age,
            "failed": self.failed,
            "progress": self.progress,
            "paused": self.paused,
            "errors": list(self.errors),
        }
