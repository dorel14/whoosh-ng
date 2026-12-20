"""Verified, atomic restore of an index backup, and backup verification.

Restore never writes into the target until everything checks out:

1. the manifest (and HMAC, if a key is given) is verified;
2. files are copied to a temporary directory next to the target, hashing each
   one against the manifest;
3. the restored TOC is read with Whoosh's allow-listed safe unpickler and every
   segment is validated;
4. the target directory is swapped for the verified one.

Any failure before step 4 leaves the target untouched. If the target index is
write-locked or its files cannot be replaced (on Windows, open readers/mmap),
restore refuses with :class:`TargetBusyError`: closing readers first is the
caller's job (``SearchApplication`` does it in a later sprint).

Security: archives are trusted input because an index stores pickled schemas
and codecs. Use ``hmac_key`` to detect any tampering with an archive that went
through an untrusted medium.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from pathlib import Path

from whoosh.filedb.filestore import FileStorage
from whoosh.index import TOC
from whoosh_modern.backup.destinations import BackupDestination, copy_and_hash
from whoosh_modern.backup.errors import (
    BackupNotFoundError,
    IntegrityError,
    ManifestError,
    RestoreError,
    TargetBusyError,
)
from whoosh_modern.backup.manifest import BackupManifest, ManifestFile, verify_signature
from whoosh_modern.backup.snapshot import latest_generation
from whoosh_modern.schema_discovery import schema_fingerprint

__all__ = ["load_manifest", "restore_index", "verify_backup"]

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _latest_backup_id(destination: BackupDestination) -> str:
    ids = sorted({k.split("/", 1)[0] for k in destination.list() if k.endswith("/manifest.json")})
    if not ids:
        raise BackupNotFoundError("No complete backup found in the destination")
    return ids[-1]


def load_manifest(
    destination: BackupDestination, backup_id: str | None = None, *, hmac_key: bytes | None = None
) -> BackupManifest:
    """Read and check a backup manifest.

    Args:
        destination: Where the backup lives.
        backup_id: Backup to read; the most recent complete one if ``None``.
        hmac_key: If given, the signature must be present and valid.

    Raises:
        BackupNotFoundError: If there is no manifest (absent or partial backup).
        ManifestError: If the manifest is malformed.
        SignatureError: If the signature check fails.
    """
    if backup_id is None:
        backup_id = _latest_backup_id(destination)
    key = f"{backup_id}/manifest.json"
    if not destination.exists(key):
        raise BackupNotFoundError(f"Backup {backup_id!r} not found or incomplete (no manifest)")
    with destination.open_read(key) as fh:
        data = fh.read()
    if hmac_key is not None:
        sig_key = f"{backup_id}/manifest.sig"
        signature = None
        if destination.exists(sig_key):
            with destination.open_read(sig_key) as fh:
                signature = fh.read().decode("ascii", "replace")
        verify_signature(data, signature, hmac_key)
    manifest = BackupManifest.from_bytes(data)
    if manifest.backup_id != backup_id:
        raise ManifestError(f"Manifest id {manifest.backup_id!r} does not match {backup_id!r}")
    for f in manifest.files:
        _check_path(f)
    return manifest


def _check_path(f: ManifestFile) -> str:
    """Return the bare file name of an ``index/<name>`` entry, rejecting traversal."""
    prefix, _, name = f.path.partition("/")
    if prefix != "index" or not _SAFE_NAME.match(name) or name in (".", ".."):
        raise ManifestError(f"Unsafe file path in manifest: {f.path!r}")
    return name


def _fetch(
    destination: BackupDestination, manifest: BackupManifest, f: ManifestFile, out: Path | None
) -> None:
    """Stream one file, check size and digest, optionally writing it to ``out``."""
    key = f"{manifest.backup_id}/{f.path}"
    if not destination.exists(key):
        raise IntegrityError(f"Backup file missing: {f.path}")
    digest = hashlib.sha256()
    size = 0
    with destination.open_read(key) as src:
        if out is not None:
            with open(out, "wb") as dst:
                size, hexd = copy_and_hash(src, dst)
        else:
            while chunk := src.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
            hexd = digest.hexdigest()
    if size != f.size or hexd != f.sha256:
        raise IntegrityError(f"Backup file corrupted: {f.path} (size or SHA-256 mismatch)")


def verify_backup(
    destination: BackupDestination,
    backup_id: str | None = None,
    *,
    hmac_key: bytes | None = None,
) -> BackupManifest:
    """Check a backup end to end without restoring it.

    Args:
        destination: Where the backup lives.
        backup_id: Backup to check; the most recent if ``None``.
        hmac_key: If given, the HMAC signature is verified too.

    Returns:
        The verified manifest.

    Raises:
        BackupError: (a subclass) on any missing file, size/digest mismatch,
            bad signature or malformed manifest.
    """
    manifest = load_manifest(destination, backup_id, hmac_key=hmac_key)
    for f in manifest.files:
        _fetch(destination, manifest, f, None)
    return manifest


def _validate_restored(tmp: Path, manifest: BackupManifest) -> None:
    """Read the restored TOC with the safe unpickler and validate its segments."""
    storage = FileStorage(str(tmp))
    try:
        toc = TOC.read(storage, manifest.index_name, gen=manifest.generation)
    except Exception as exc:
        raise RestoreError(f"Restored index TOC is invalid: {exc!r}") from exc
    if schema_fingerprint(toc.schema) != manifest.schema_fingerprint:
        raise RestoreError("Restored schema does not match the manifest fingerprint")
    for seg in toc.segments:
        try:
            seg.validate(storage)
        except Exception as exc:
            raise RestoreError(f"Restored segment {seg.segment_id()} is invalid: {exc!r}") from exc


def _check_target(target: Path, indexname: str) -> None:
    """Refuse a busy target, or a directory that is not an index of this name."""
    if not target.exists():
        return
    if not target.is_dir():
        raise RestoreError(f"Target {target} is not a directory")
    entries = os.listdir(target)
    if not entries:
        return
    storage = FileStorage(str(target))
    if latest_generation(storage, indexname) < 0:
        raise RestoreError(
            f"Target {target} is not empty and holds no index {indexname!r}: refusing to replace it"
        )
    lock = storage.lock(f"{indexname}_WRITELOCK")
    if not lock.acquire():
        raise TargetBusyError(f"Target index {target} is locked by a writer")
    lock.release()


def restore_index(
    destination: BackupDestination,
    backup_id: str | None,
    target_dir: str | os.PathLike[str],
    *,
    hmac_key: bytes | None = None,
    verify: bool = True,
) -> BackupManifest:
    """Restore a backup into ``target_dir``, replacing the index there.

    ``target_dir`` is replaced as a whole: it must not exist, be empty, or hold
    the index being replaced. Close every reader and writer on it first.

    Args:
        destination: Where the backup lives.
        backup_id: Backup to restore; the most recent if ``None``.
        target_dir: Index directory to create or replace.
        hmac_key: If given, the manifest signature must be valid.
        verify: Check each file's size and SHA-256 against the manifest
            (default). The restored TOC and segments are always validated.

    Returns:
        The restored manifest.

    Raises:
        SignatureError: Missing or wrong signature.
        IntegrityError: A file does not match the manifest.
        TargetBusyError: The target is locked or its files cannot be replaced.
        RestoreError: Any other failure; the target is left untouched,
            except when the swap and its rollback both fail: the target is
            then absent and the message names the ``.old-*`` directory that
            keeps the original index (move it back by hand).
    """
    manifest = load_manifest(destination, backup_id, hmac_key=hmac_key)
    target = Path(target_dir).absolute()
    _check_target(target, manifest.index_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    tag = uuid.uuid4().hex
    tmp = target.with_name(f".{target.name}.restore-{tag}")
    old = target.with_name(f".{target.name}.old-{tag}")
    tmp.mkdir()
    try:
        for f in manifest.files:
            out = tmp / _check_path(f)
            if verify:
                _fetch(destination, manifest, f, out)
            else:
                key = f"{manifest.backup_id}/{f.path}"
                with destination.open_read(key) as src, open(out, "wb") as dst:
                    copy_and_hash(src, dst)
        _validate_restored(tmp, manifest)
        had_old = target.exists()
        try:
            if had_old:
                os.rename(target, old)
            try:
                os.rename(tmp, target)
            except OSError:
                if had_old:
                    try:
                        os.rename(old, target)
                    except OSError as rollback_exc:
                        # Never delete ``old``: it holds the original index.
                        raise RestoreError(
                            f"Restore of {target} failed and the rollback failed too; "
                            f"the original index is kept at {old}: {rollback_exc}"
                        ) from rollback_exc
                raise
        except OSError as exc:
            raise TargetBusyError(
                f"Cannot replace {target} (files in use? close readers first): {exc}"
            ) from exc
        if had_old:
            shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return manifest
