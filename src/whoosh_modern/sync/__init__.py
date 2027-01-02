"""Synchronization manager (DSM-7): full, incremental, manual and scheduled runs.

``SyncManager`` reads a dataset's source, maps it and writes it through
``BatchIndexWriter.apply_changes``, keeping a persistent checkpoint and a run
history. See :mod:`whoosh_modern.sync.manager` for the guarantees.
"""

from whoosh_modern.sync.bridge import DocumentMapper, RowRejectedError, to_index_change
from whoosh_modern.sync.jobs import (
    RunStatus,
    SyncCounters,
    SyncError,
    SyncJob,
    SyncMode,
    SyncRun,
    SyncTrigger,
)
from whoosh_modern.sync.manager import SyncManager, open_source
from whoosh_modern.sync.store import FileJobStore, JobStore

__all__ = [
    "DocumentMapper",
    "FileJobStore",
    "JobStore",
    "RowRejectedError",
    "RunStatus",
    "SyncCounters",
    "SyncError",
    "SyncJob",
    "SyncManager",
    "SyncMode",
    "SyncRun",
    "SyncTrigger",
    "open_source",
    "to_index_change",
]
