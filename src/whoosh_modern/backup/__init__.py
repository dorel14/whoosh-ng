"""Index and application backup and restore (EPIC 23, BKP-1 to BKP-3).

``backup_index`` takes a consistent snapshot of the latest committed generation
(hard links under a brief write lock) and streams it, with a SHA-256 manifest,
to a :class:`BackupDestination`. ``restore_index`` verifies and swaps it in
atomically; ``verify_backup`` checks an archive without restoring it.

State stores (``DirectoryStore``, ``SQLiteStore``, ``FileStore``) are captured
in the same backup as the index, and ``SearchApplication.backup`` / ``restore``
drive the whole thing.

Files are stored as content-addressed objects shared between backups, so a
second backup only uploads what changed; ``apply_retention`` prunes old backups
and sweeps unreferenced objects.

Archives are trusted input (indexes contain pickled schemas): sign them with
``hmac_key`` when they travel through an untrusted medium.
"""

from whoosh_modern.backup.destinations import BackupDestination, LocalDestination
from whoosh_modern.backup.errors import (
    BackupError,
    BackupNotFoundError,
    DestinationError,
    IndexLockedError,
    IntegrityError,
    ManifestError,
    RestoreError,
    SignatureError,
    SnapshotError,
    TargetBusyError,
)
from whoosh_modern.backup.manifest import BackupManifest, ManifestFile, StoreEntry
from whoosh_modern.backup.restore import load_config, load_manifest, restore_index, verify_backup
from whoosh_modern.backup.retention import apply_retention, collect_garbage, list_backups
from whoosh_modern.backup.s3 import S3Destination
from whoosh_modern.backup.snapshot import Snapshot, backup_index, sweep_staging, take_snapshot
from whoosh_modern.backup.stores import DirectoryStore, FileStore, SQLiteStore, StateStore

__all__ = [
    "BackupDestination",
    "BackupError",
    "BackupManifest",
    "BackupNotFoundError",
    "DestinationError",
    "DirectoryStore",
    "FileStore",
    "IndexLockedError",
    "IntegrityError",
    "LocalDestination",
    "ManifestError",
    "ManifestFile",
    "RestoreError",
    "S3Destination",
    "SQLiteStore",
    "SignatureError",
    "Snapshot",
    "StateStore",
    "StoreEntry",
    "SnapshotError",
    "TargetBusyError",
    "apply_retention",
    "backup_index",
    "collect_garbage",
    "list_backups",
    "load_config",
    "load_manifest",
    "restore_index",
    "sweep_staging",
    "take_snapshot",
    "verify_backup",
]
