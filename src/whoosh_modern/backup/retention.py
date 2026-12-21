"""Listing backups, retention policy and garbage collection of shared objects.

Backups share content-addressed objects (``objects/<2 hex>/<sha256>``), so
deleting a backup only removes its manifest; :func:`collect_garbage` then
deletes the objects no remaining manifest references (mark and sweep) while
holding the destination lock.

Concurrency with a running backup: a backup writes its objects first and its
manifest last, so for a while its objects are unreferenced. The sweep never
deletes an object younger than ``grace`` seconds (default one hour), which
covers any backup that finishes within that time. Residual risk: a backup that
reuses an old *orphaned* object (left by a crash) at the very moment the sweep
deletes it; retry the backup if ``verify_backup`` reports a missing object.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import time
from datetime import datetime

from whoosh_modern.backup.destinations import BackupDestination
from whoosh_modern.backup.manifest import BackupManifest, object_key

__all__ = ["apply_retention", "collect_garbage", "list_backups"]

_DEFAULT_GRACE = 3600.0


def _age(m: BackupManifest) -> tuple[str, int, str]:
    # created_at has 1 s resolution: break ties by generation, then id.
    return (m.created_at, m.generation, m.backup_id)


def list_backups(destination: BackupDestination) -> list[BackupManifest]:
    """Return the manifests of every complete backup, oldest first.

    Raises:
        BackupError: (a subclass) if a manifest is malformed.
    """
    from whoosh_modern.backup.restore import load_manifest

    ids = sorted({k.split("/", 1)[0] for k in destination.list() if k.endswith("/manifest.json")})
    return sorted((load_manifest(destination, i) for i in ids), key=_age)


def collect_garbage(
    destination: BackupDestination, *, grace: float = _DEFAULT_GRACE, lock_timeout: float = 30.0
) -> list[str]:
    """Delete the objects no backup references and older than ``grace`` seconds.

    Returns:
        The deleted object keys.
    """
    with destination.lock(lock_timeout):
        used = {
            object_key(f.sha256)
            for m in list_backups(destination)
            if m.format >= 3
            for f in m.files
        }
        limit = time.time() - grace
        deleted = [
            k
            for k in destination.list("objects/")
            if k not in used and destination.mtime(k) <= limit
        ]
        for key in deleted:
            destination.delete(key)
        return deleted


def _select(
    manifests: list[BackupManifest],
    keep_last: int | None,
    keep_daily: int | None,
    keep_weekly: int | None,
) -> set[str]:
    newest_first = sorted(manifests, key=_age, reverse=True)
    keep = {m.backup_id for m in newest_first[: keep_last or 0]}
    for count, bucket in (
        (keep_daily, lambda d: d.date()),
        (keep_weekly, lambda d: d.isocalendar()[:2]),
    ):
        seen: dict[object, str] = {}
        for m in newest_first:  # first seen in a bucket is its newest backup
            seen.setdefault(
                bucket(datetime.fromisoformat(m.created_at.replace("Z", "+00:00"))), m.backup_id
            )
        keep.update(list(seen.values())[: count or 0])
    return keep


def apply_retention(
    destination: BackupDestination,
    *,
    keep_last: int | None = None,
    keep_daily: int | None = None,
    keep_weekly: int | None = None,
    grace: float = _DEFAULT_GRACE,
) -> list[str]:
    """Delete the backups outside the policy, then sweep unreferenced objects.

    A backup is kept if it is among the ``keep_last`` newest, or the newest of
    one of the ``keep_daily`` most recent days, or the newest of one of the
    ``keep_weekly`` most recent ISO weeks (UTC, from ``created_at``).

    Args:
        destination: Where the backups live.
        keep_last: Number of newest backups to keep.
        keep_daily: Number of days with a kept backup.
        keep_weekly: Number of weeks with a kept backup.
        grace: Minimum age in seconds of an unreferenced object for its deletion.

    Returns:
        The ids of the deleted backups.

    Raises:
        ValueError: If no ``keep_*`` rule is given (it would delete everything).
    """
    if keep_last is None and keep_daily is None and keep_weekly is None:
        raise ValueError("apply_retention needs keep_last, keep_daily or keep_weekly")
    manifests = list_backups(destination)
    keep = _select(manifests, keep_last, keep_daily, keep_weekly)
    deleted = [m.backup_id for m in manifests if m.backup_id not in keep]
    for backup_id in deleted:
        # Manifest first: the backup becomes invisible before its files go.
        destination.delete(f"{backup_id}/manifest.json")
        for key in destination.list(f"{backup_id}/"):
            destination.delete(key)
    collect_garbage(destination, grace=grace)
    return deleted
