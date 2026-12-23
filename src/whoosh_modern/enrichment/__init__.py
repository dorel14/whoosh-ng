"""Asynchronous enrichment, core stores (preview).

Job vocabulary, the SQLite outbox and vector side store, the dispatchers and the
enriching batch writer.
No broker or worker lives here; stdlib only.

Author: dorel14
Version: 0.3.0
"""

from __future__ import annotations

from whoosh_modern.enrichment.backup import enrichment_state_store
from whoosh_modern.enrichment.dispatch import LocalDispatcher, NoOpDispatcher
from whoosh_modern.enrichment.metrics import EnrichmentMetrics
from whoosh_modern.enrichment.models import (
    EnrichmentDispatchResult,
    EnrichmentRequest,
    EnrichmentTask,
    IllegalTransitionError,
    JobAttempt,
    JobIdempotencyKey,
    JobLease,
    JobReport,
    JobStatus,
    QueueStatus,
    SparseRecord,
    VectorRecord,
)
from whoosh_modern.enrichment.profile import (
    EnrichmentProfile,
    KindSettings,
    profile_writer_factory,
    reenrich,
)
from whoosh_modern.enrichment.protocols import EnrichmentDispatcher, EnrichmentStore, VectorStore
from whoosh_modern.enrichment.runner import (
    EnrichmentRunner,
    PermanentEnrichmentError,
    SparseEnrichmentRunner,
    TransientEnrichmentError,
    default_is_retryable,
    embed_texts,
)
from whoosh_modern.enrichment.sqlite_store import (
    SqliteEnrichmentStore,
    SqliteSparseStore,
    SqliteVectorStore,
)
from whoosh_modern.enrichment.writer import EnrichingBatchWriter, content_hash

__all__ = [
    "EnrichingBatchWriter",
    "EnrichmentDispatchResult",
    "EnrichmentDispatcher",
    "EnrichmentMetrics",
    "EnrichmentRequest",
    "EnrichmentRunner",
    "EnrichmentStore",
    "EnrichmentTask",
    "EnrichmentProfile",
    "IllegalTransitionError",
    "JobAttempt",
    "JobIdempotencyKey",
    "JobLease",
    "JobReport",
    "JobStatus",
    "KindSettings",
    "LocalDispatcher",
    "NoOpDispatcher",
    "PermanentEnrichmentError",
    "QueueStatus",
    "SparseEnrichmentRunner",
    "SparseRecord",
    "SqliteEnrichmentStore",
    "SqliteSparseStore",
    "SqliteVectorStore",
    "TransientEnrichmentError",
    "VectorRecord",
    "VectorStore",
    "content_hash",
    "default_is_retryable",
    "embed_texts",
    "enrichment_state_store",
    "profile_writer_factory",
    "reenrich",
]
