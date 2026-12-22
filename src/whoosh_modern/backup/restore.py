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
caller's job (``SearchApplication.restore`` does it for an application).

Security: archives are trusted input because an index stores pickled schemas
and codecs. Use ``hmac_key`` to detect any tampering with an archive that went
through an untrusted medium.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from whoosh.filedb.filestore import FileStorage
from whoosh.index import TOC
from whoosh_modern.backup.destinations import BackupDestination, copy_and_hash
from whoosh_modern.backup.errors import (
    BackupError,
    BackupNotFoundError,
    IntegrityError,
    ManifestError,
    RestoreError,
    TargetBusyError,
)
from whoosh_modern.backup.manifest import BackupManifest, ManifestFile, verify_signature
from whoosh_modern.backup.snapshot import latest_generation
from whoosh_modern.backup.stores import StateStore
from whoosh_modern.schema_discovery import schema_fingerprint

__all__ = ["load_config", "load_manifest", "restore_index", "verify_backup"]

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
    """Return the path of a manifest entry, rejecting traversal.

    Accepted layouts: ``index/<name>``, ``app/<name>`` and
    ``stores/<store>/<relative path>``; every segment must be a plain name.
    """
    parts = f.path.split("/")
    prefix, rest = parts[0], parts[1:]
    depth_ok = {"index": len(rest) == 1, "app": len(rest) == 1, "stores": len(rest) >= 2}
    if not depth_ok.get(prefix, False) or any(
        not _SAFE_NAME.match(p) or p in (".", "..") for p in rest
    ):
        raise ManifestError(f"Unsafe file path in manifest: {f.path!r}")
    return "/".join(rest)


def _fetch(
    destination: BackupDestination, manifest: BackupManifest, f: ManifestFile, out: Path | None
) -> None:
    """Stream one file, check size and digest, optionally writing it to ``out``."""
    key = manifest.key_of(f)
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


def load_config(
    destination: BackupDestination, backup_id: str | None = None, *, hmac_key: bytes | None = None
) -> dict[str, Any] | None:
    """Return the secret-free configuration stored in a backup, if any."""
    manifest = load_manifest(destination, backup_id, hmac_key=hmac_key)
    if manifest.config_path is None:
        return None
    f = next((f for f in manifest.files if f.path == manifest.config_path), None)
    if f is None:
        raise RestoreError(f"Config file {manifest.config_path!r} is not listed in the manifest")
    with destination.open_read(manifest.key_of(f)) as fh:
        doc = json.loads(fh.read().decode("utf-8"))
    return doc if isinstance(doc, dict) else None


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
    try:
        generation = latest_generation(storage, indexname)
    except Exception as exc:
        raise RestoreError(f"Target {target} holds unreadable index files: {exc!r}") from exc
    if generation < 0:
        raise RestoreError(
            f"Target {target} is not empty and holds no index {indexname!r}: refusing to replace it"
        )
    lock = storage.lock(f"{indexname}_WRITELOCK")
    if not lock.acquire():
        raise TargetBusyError(f"Target index {target} is locked by a writer")
    lock.release()


def _unique_stores(stores: Sequence[StateStore]) -> dict[str, StateStore]:
    by_name = {st.name: st for st in stores}
    if len(by_name) != len(stores):
        raise RestoreError("Duplicate state store names")
    return by_name


def _swap_all(target: Path, tmp: Path, old: Path, stores: list[StateStore]) -> None:
    """Swap the index, then each store; undo everything if one swap fails.

    Previous versions stay as ``.old-*`` until all swaps succeeded. If a
    rollback fails too, nothing is deleted and the error names the kept paths.
    """
    had_old = target.exists()
    try:
        if had_old:
            os.rename(target, old)
        os.rename(tmp, target)
    except OSError as exc:
        if had_old and not target.exists():
            try:
                os.rename(old, target)
            except OSError as rollback_exc:
                # Never delete ``old``: it holds the original index.
                raise RestoreError(
                    f"Restore of {target} failed and the rollback failed too; "
                    f"the original index is kept at {old}: {rollback_exc}"
                ) from rollback_exc
        raise TargetBusyError(
            f"Cannot replace {target} (files in use? close readers first): {exc}"
        ) from exc
    done: list[StateStore] = []
    try:
        for st in stores:
            st.swap()
            done.append(st)
    except BaseException as exc:
        problems: list[str] = []
        for st in reversed(done):
            try:
                st.rollback()
            except RestoreError as rb:
                problems.append(str(rb))
        try:
            os.rename(target, tmp)
            if had_old:
                os.rename(old, target)
            shutil.rmtree(tmp, ignore_errors=True)
        except OSError as rb_exc:
            problems.append(
                f"Rollback of the index {target} failed; the original index is kept at "
                f"{old if had_old else '(none)'}: {rb_exc}"
            )
        if problems:
            raise RestoreError(
                "Restore failed and the rollback was incomplete: " + " | ".join(problems)
            ) from exc
        if isinstance(exc, BackupError):
            raise
        raise RestoreError(f"Restore rolled back: {exc}") from exc
    if had_old:
        shutil.rmtree(old, ignore_errors=True)
    for st in stores:
        st.commit()


def restore_index(
    destination: BackupDestination,
    backup_id: str | None,
    target_dir: str | os.PathLike[str],
    *,
    hmac_key: bytes | None = None,
    verify: bool = True,
    stores: Sequence[StateStore] = (),
) -> BackupManifest:
    """Restore a backup into ``target_dir``, replacing the index there.

    ``target_dir`` is replaced as a whole: it must not exist, be empty, or hold
    the index being replaced. Close every reader and writer on it first.

    State stores given in ``stores`` are restored from the stores of the same
    name in the backup (a backup store without a matching object is skipped; a
    given store absent from the backup is left alone). Everything is fetched,
    verified and checked first (including each store's
    :meth:`~whoosh_modern.backup.stores.StateStore.verify_restored` hook, run
    against the restored index); only then is the index swapped, then the
    stores. A failure before the swap leaves everything untouched. The swaps
    are all-or-nothing: the previous index and stores are kept as ``.old-*``
    until every swap succeeded; if one fails, everything already swapped is
    moved back (reverse order) and :class:`RestoreError` is raised. If a
    rollback fails too, nothing is deleted and the message names the kept paths.

    Args:
        destination: Where the backup lives.
        backup_id: Backup to restore; the most recent if ``None``.
        target_dir: Index directory to create or replace.
        hmac_key: If given, the manifest signature must be valid.
        verify: Check each file's size and SHA-256 against the manifest
            (default). The restored TOC and segments are always validated.
        stores: State stores to restore with the index.

    Returns:
        The restored manifest.

    Raises:
        SignatureError: Missing or wrong signature.
        IntegrityError: A file does not match the manifest.
        TargetBusyError: The target is locked or its files cannot be replaced.
        RestoreError: Any other failure (including a refused consistency
            check); the target is left untouched, except when the swap and
            its rollback both fail: the target is then absent and the message
            names the ``.old-*`` directory that keeps the original index (move
            it back by hand).
    """
    manifest = load_manifest(destination, backup_id, hmac_key=hmac_key)
    by_name = _unique_stores(stores)
    target = Path(target_dir).absolute()
    _check_target(target, manifest.index_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    tag = uuid.uuid4().hex
    tmp = target.with_name(f".{target.name}.restore-{tag}")
    old = target.with_name(f".{target.name}.old-{tag}")
    state_tmp = Path(tempfile.mkdtemp(prefix="whoosh-restore-state-"))
    tmp.mkdir()
    try:
        for f in manifest.files:
            if f.path.startswith("index/"):
                out = tmp / _check_path(f)
            else:
                rel = _check_path(f)
                if not f.path.startswith("stores/") or rel.split("/", 1)[0] not in by_name:
                    continue
                out = state_tmp / rel
                out.parent.mkdir(parents=True, exist_ok=True)
            if verify:
                _fetch(destination, manifest, f, out)
            else:
                with destination.open_read(manifest.key_of(f)) as src, open(out, "wb") as dst:
                    copy_and_hash(src, dst)
        _validate_restored(tmp, manifest)
        to_install = [
            (by_name[e.name], state_tmp / e.name) for e in manifest.stores if e.name in by_name
        ]
        for store, files_dir in to_install:
            files_dir.mkdir(parents=True, exist_ok=True)
            try:
                store.verify_restored(tmp, files_dir, manifest)
            except BackupError:
                raise
            except Exception as exc:
                raise RestoreError(
                    f"Consistency check of store {store.name!r} refused the restore: {exc}"
                ) from exc
        prepared = [s for s, files_dir in to_install if s.prepare(files_dir)]
        try:
            _swap_all(target, tmp, old, prepared)
        finally:
            for st in prepared:
                st.discard()
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(state_tmp, ignore_errors=True)
    return manifest
