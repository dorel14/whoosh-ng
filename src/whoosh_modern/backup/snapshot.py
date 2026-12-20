"""Consistent index snapshots and ``backup_index``.

Whoosh deletes the previous TOC and the merged-away segments right after each
commit (``clean_files``), so copying a live index file by file can fail or
produce a mix of generations. The snapshot therefore:

1. takes the index ``WRITELOCK`` briefly (nobody commits or cleans meanwhile);
2. reads the latest TOC generation and the exact files it references;
3. hard-links those files into a hidden staging directory, then releases the
   lock. Links survive a later ``clean_files`` (only a name disappears);
4. hashes and uploads from the links.

If hard links are impossible (FAT, network share, cross-device), the files are
copied while the lock is still held (slower, writers wait). Readers are never
blocked: they hold no lock.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from whoosh.filedb.filestore import FileStorage
from whoosh.index import TOC
from whoosh.util.filelock import try_for
from whoosh_modern.backup.destinations import BackupDestination, copy_and_hash
from whoosh_modern.backup.errors import IndexLockedError, SnapshotError
from whoosh_modern.backup.manifest import BackupManifest, ManifestFile, sign
from whoosh_modern.schema_discovery import schema_fingerprint

__all__ = ["Snapshot", "backup_index", "take_snapshot"]

DEFAULT_INDEX_NAME = "MAIN"
"""Whoosh's default index name."""

_STAGING_PREFIX = ".bkp-staging-"


@dataclass
class Snapshot:
    """A staged, immutable copy of one index generation.

    Attributes:
        directory: Staging directory holding the files.
        index_name: Index name.
        generation: Pinned TOC generation.
        toc_version: Whoosh version stored in the TOC.
        schema_fingerprint: Fingerprint of the schema.
        files: File names (relative to ``directory``), TOC first.
        linked: True if hard links were used, False if files were copied.
    """

    directory: Path
    index_name: str
    generation: int
    toc_version: Any
    schema_fingerprint: str
    files: list[str]
    linked: bool

    def cleanup(self) -> None:
        """Remove the staging directory."""
        shutil.rmtree(self.directory, ignore_errors=True)


def latest_generation(storage: FileStorage, indexname: str) -> int:
    """Return the newest TOC generation on disk, or -1 if the index is absent."""
    return TOC._latest_generation(storage, indexname)  # pyright: ignore[reportPrivateUsage]


def toc_filename(indexname: str, gen: int) -> str:
    """Return the TOC file name of a generation."""
    return TOC._filename(indexname, gen)  # pyright: ignore[reportPrivateUsage]


def _resolve(index_or_dir: Any, indexname: str | None) -> tuple[FileStorage, str]:
    if isinstance(index_or_dir, str | os.PathLike):
        name = indexname or DEFAULT_INDEX_NAME
        return FileStorage(os.fspath(index_or_dir)), name
    storage = getattr(index_or_dir, "storage", None)
    if not isinstance(storage, FileStorage):
        raise SnapshotError("Only file-based indexes can be backed up")
    return storage, indexname or index_or_dir.indexname


def take_snapshot(
    index_or_dir: Any, *, indexname: str | None = None, lock_timeout: float = 30.0
) -> Snapshot:
    """Stage a consistent copy of the latest generation of an index.

    Args:
        index_or_dir: A ``FileIndex`` or the index directory.
        indexname: Index name (default: the index's own, or ``MAIN``).
        lock_timeout: Seconds to wait for the write lock.

    Returns:
        The snapshot. Call :meth:`Snapshot.cleanup` when done.

    Raises:
        IndexLockedError: If a writer keeps the lock longer than ``lock_timeout``.
        SnapshotError: If the index is missing or unreadable.
    """
    storage, name = _resolve(index_or_dir, indexname)
    folder = Path(storage.folder)
    if not folder.is_dir():
        raise SnapshotError(f"Index directory not found: {folder}")
    lock = storage.lock(f"{name}_WRITELOCK")
    if not try_for(lock.acquire, timeout=lock_timeout, delay=0.02):
        raise IndexLockedError(f"Index {name!r} write lock not acquired within {lock_timeout}s")
    staging = folder / f"{_STAGING_PREFIX}{uuid.uuid4().hex}"
    try:
        try:
            gen = latest_generation(storage, name)
            if gen < 0:
                raise SnapshotError(f"No index named {name!r} in {folder}")
            toc = TOC.read(storage, name, gen=gen)
        except SnapshotError:
            raise
        except Exception as exc:
            raise SnapshotError(f"Cannot read index TOC: {exc!r}") from exc
        names = [toc_filename(name, gen)]
        for seg in toc.segments:
            names.extend(sorted(seg.list_files(storage)))
        staging.mkdir()
        linked = True
        missing = [fname for fname in names if not (folder / fname).is_file()]
        if missing:
            raise SnapshotError(f"Index files listed by the TOC are missing: {missing}")
        try:
            for fname in names:
                os.link(folder / fname, staging / fname)
        except OSError:
            # Hard links unsupported here (other volume, FAT, share...):
            # copy under the lock instead.
            linked = False
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir()
            try:
                for fname in names:
                    shutil.copyfile(folder / fname, staging / fname)
            except OSError as exc:
                raise SnapshotError(f"Cannot copy index file: {exc}") from exc
        return Snapshot(
            directory=staging,
            index_name=name,
            generation=gen,
            toc_version=getattr(toc, "version", None),
            schema_fingerprint=schema_fingerprint(toc.schema),
            files=names,
            linked=linked,
        )
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        lock.release()


def _version() -> str:
    try:
        from importlib.metadata import version

        return version("whoosh-ng")
    except Exception:
        return "unknown"


def backup_index(
    index_or_dir: Any,
    destination: BackupDestination,
    *,
    indexname: str | None = None,
    hmac_key: bytes | None = None,
    lock_timeout: float = 30.0,
) -> BackupManifest:
    """Back up the latest committed generation of an index.

    Files go to ``<backup_id>/index/<file>``, then ``manifest.sig`` (if a key is
    given), and ``manifest.json`` last: a backup without a manifest is partial
    and is removed on a best-effort basis.

    Args:
        index_or_dir: A ``FileIndex`` or the index directory.
        destination: Where to store the archive.
        indexname: Index name (default: the index's own, or ``MAIN``).
        hmac_key: Optional key; signs the manifest with HMAC-SHA256.
        lock_timeout: Seconds to wait for the index write lock.

    Returns:
        The manifest of the new backup.

    Raises:
        IndexLockedError: If the write lock is not acquired in time.
        SnapshotError: If the index cannot be read.
    """
    snap = take_snapshot(index_or_dir, indexname=indexname, lock_timeout=lock_timeout)
    now = datetime.now(UTC)
    backup_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-g{snap.generation}-{uuid.uuid4().hex}"
    written: list[str] = []
    try:
        files: list[ManifestFile] = []
        for fname in snap.files:
            key = f"{backup_id}/index/{fname}"
            with open(snap.directory / fname, "rb") as src, destination.open_write(key) as dst:
                size, digest = copy_and_hash(src, dst)
            written.append(key)
            files.append(ManifestFile(f"index/{fname}", size, digest))
        manifest = BackupManifest(
            backup_id=backup_id,
            created_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            whoosh_ng_version=_version(),
            index_name=snap.index_name,
            generation=snap.generation,
            toc_version=snap.toc_version,
            schema_fingerprint=snap.schema_fingerprint,
            files=tuple(files),
            signed=hmac_key is not None,
        )
        data = manifest.to_bytes()
        if hmac_key is not None:
            key = f"{backup_id}/manifest.sig"
            with destination.open_write(key) as dst:
                dst.write(sign(data, hmac_key).encode("ascii"))
            written.append(key)
        key = f"{backup_id}/manifest.json"
        with destination.open_write(key) as dst:
            dst.write(data)
        return manifest
    except BaseException:
        for key in written:
            with contextlib.suppress(Exception):
                destination.delete(key)
        raise
    finally:
        snap.cleanup()
