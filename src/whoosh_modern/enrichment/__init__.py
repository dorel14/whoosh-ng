"""Asynchronous enrichment, core stores (preview).

Job vocabulary, the SQLite outbox and vector side store, the dispatchers and the
enriching batch writer.
No broker or worker lives here; stdlib only.

Author: dorel14
Version: 0.2.0
"""

from __future__ import annotations

from whoosh_modern.enrichment.backup import enrichment_state_store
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
    SparseRecord,
    VectorRecord,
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
    "EnrichmentRequest",
    "EnrichmentRunner",
    "EnrichmentStore",
    "EnrichmentTask",
    "IllegalTransitionError",
    "JobAttempt",
    "JobIdempotencyKey",
    "JobLease",
    "JobStatus",
    "LocalDispatcher",
    "NoOpDispatcher",
    "PermanentEnrichmentError",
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
]
