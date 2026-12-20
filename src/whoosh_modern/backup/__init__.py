"""Index backup and restore (EPIC 23, BKP-1).

``backup_index`` takes a consistent snapshot of the latest committed generation
(hard links under a brief write lock) and streams it, with a SHA-256 manifest,
to a :class:`BackupDestination`. ``restore_index`` verifies and swaps it in
atomically; ``verify_backup`` checks an archive without restoring it.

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
from whoosh_modern.backup.manifest import BackupManifest, ManifestFile
from whoosh_modern.backup.restore import load_manifest, restore_index, verify_backup
from whoosh_modern.backup.snapshot import Snapshot, backup_index, take_snapshot

__all__ = [
    "BackupDestination",
    "BackupError",
    "BackupManifest",
    "BackupNotFoundError",
    "DestinationError",
    "IndexLockedError",
    "IntegrityError",
    "LocalDestination",
    "ManifestError",
    "ManifestFile",
    "RestoreError",
    "SignatureError",
    "Snapshot",
    "SnapshotError",
    "TargetBusyError",
    "backup_index",
    "load_manifest",
    "restore_index",
    "take_snapshot",
    "verify_backup",
]
