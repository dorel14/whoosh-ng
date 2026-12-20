"""Exceptions raised by the backup and restore API (EPIC 23)."""

from __future__ import annotations

__all__ = [
    "BackupError",
    "BackupNotFoundError",
    "DestinationError",
    "IndexLockedError",
    "IntegrityError",
    "ManifestError",
    "RestoreError",
    "SignatureError",
    "SnapshotError",
    "TargetBusyError",
]


class BackupError(Exception):
    """Base class of every backup or restore failure."""


class DestinationError(BackupError):
    """A destination key is invalid or the destination failed an operation."""


class BackupNotFoundError(BackupError):
    """The requested backup does not exist (or has no manifest: partial backup)."""


class ManifestError(BackupError):
    """The manifest is missing, malformed or of an unsupported format."""


class SignatureError(BackupError):
    """The HMAC signature is missing or does not match the manifest."""


class IntegrityError(BackupError):
    """A backed-up file has a wrong size or SHA-256 digest."""


class SnapshotError(BackupError):
    """The index could not be snapshotted."""


class IndexLockedError(SnapshotError):
    """The index write lock could not be acquired in time."""


class RestoreError(BackupError):
    """The backup could not be restored.

    The target is left untouched, except when the swap and its rollback both
    fail: the target is then absent and the message names the ``.old-*``
    directory that keeps the original index.
    """


class TargetBusyError(RestoreError):
    """The target index is locked, or its files cannot be replaced (open readers)."""
