"""Asynchronous enrichment, core stores (preview).

Job vocabulary, the SQLite outbox and vector side store, and the dispatchers.
No broker or worker lives here; stdlib only.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

from whoosh_modern.enrichment.dispatch import LocalDispatcher, NoOpDispatcher
from whoosh_modern.enrichment.models import (
    EnrichmentDispatchResult,
    EnrichmentRequest,
    EnrichmentTask,
    IllegalTransitionError,
    JobAttempt,
    JobIdempotencyKey,
    JobLease,
    JobStatus,
    VectorRecord,
)
from whoosh_modern.enrichment.protocols import EnrichmentDispatcher, EnrichmentStore, VectorStore
from whoosh_modern.enrichment.sqlite_store import SqliteEnrichmentStore, SqliteVectorStore

__all__ = [
    "EnrichmentDispatchResult",
    "EnrichmentDispatcher",
    "EnrichmentRequest",
    "EnrichmentStore",
    "EnrichmentTask",
    "IllegalTransitionError",
    "JobAttempt",
    "JobIdempotencyKey",
    "JobLease",
    "JobStatus",
    "LocalDispatcher",
    "NoOpDispatcher",
    "SqliteEnrichmentStore",
    "SqliteVectorStore",
    "VectorRecord",
    "VectorStore",
]
