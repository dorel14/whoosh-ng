"""Backup destinations: where archives are stored.

``BackupDestination`` is a minimal streaming protocol (no whole-file ``bytes``
in memory), so a multi-gigabyte segment can go to a directory or, with an
adapter (BKP-4), to object storage. ``LocalDestination`` stores keys as files
under a directory; a write becomes visible only when it is complete.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable

from whoosh_modern._atomic import exclusive_lock
from whoosh_modern.backup.errors import DestinationError

__all__ = ["BackupDestination", "LocalDestination", "copy_and_hash"]

_CHUNK = 1024 * 1024


@runtime_checkable
class BackupDestination(Protocol):
    """Streaming key/value store holding backup archives.

    Keys are ``/``-separated relative paths such as ``<backup_id>/manifest.json``.
    """

    def open_write(self, key: str) -> AbstractContextManager[BinaryIO]:
        """Return a context manager yielding a writable stream for ``key``.

        The object must become visible only when the block exits normally;
        on an exception it must be discarded.
        """
        ...

    def open_read(self, key: str) -> BinaryIO:
        """Return a readable binary stream for ``key``.

        Raises:
            DestinationError: If the key does not exist.
        """
        ...

    def exists(self, key: str) -> bool:
        """Return whether ``key`` exists."""
        ...

    def list(self, prefix: str = "") -> list[str]:
        """Return the sorted keys starting with ``prefix``."""
        ...

    def delete(self, key: str) -> None:
        """Delete ``key``. Deleting a missing key is not an error."""
        ...

    def mtime(self, key: str) -> float:
        """Return the last modification time of ``key`` (epoch seconds)."""
        ...

    def lock(self, timeout: float = 30.0) -> AbstractContextManager[None]:
        """Return a context manager excluding other holders of the destination lock.

        Raises:
            DestinationError: On entering, if it stays held beyond ``timeout``.
        """
        ...


def copy_and_hash(src: BinaryIO, dst: BinaryIO) -> tuple[int, str]:
    """Copy ``src`` to ``dst`` in chunks and hash the bytes on the way.

    Args:
        src: Readable binary stream.
        dst: Writable binary stream.

    Returns:
        ``(size, sha256_hex)`` of the copied bytes.
    """
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = src.read(_CHUNK)
        if not chunk:
            break
        digest.update(chunk)
        dst.write(chunk)
        size += len(chunk)
    return size, digest.hexdigest()


class LocalDestination:
    """Store backups as files under a local directory.

    Args:
        root: Directory holding the archives. Created if missing.
    """

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        parts = key.split("/")
        if not key or key.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise DestinationError(f"Invalid destination key {key!r}")
        if any(("\\" in p or ":" in p) for p in parts):
            raise DestinationError(f"Invalid destination key {key!r}")
        return self.root.joinpath(*parts)

    @contextlib.contextmanager
    def open_write(self, key: str) -> Iterator[BinaryIO]:
        """Write ``key`` through a temporary file, renamed on success."""
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex}")
        try:
            with open(tmp, "wb") as fh:
                yield fh
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise

    def open_read(self, key: str) -> BinaryIO:
        """Open ``key`` for reading."""
        try:
            return open(self._path(key), "rb")
        except OSError as exc:
            raise DestinationError(f"Cannot read {key!r}: {exc}") from exc

    def exists(self, key: str) -> bool:
        """Return whether ``key`` exists."""
        return self._path(key).is_file()

    def list(self, prefix: str = "") -> list[str]:
        """Return the keys starting with ``prefix`` (temporary files excluded)."""
        keys = []
        for dirpath, _dirs, files in os.walk(self.root):
            for name in files:
                if name.startswith("."):
                    continue
                rel = Path(dirpath, name).relative_to(self.root).as_posix()
                if rel.startswith(prefix):
                    keys.append(rel)
        return sorted(keys)

    def delete(self, key: str) -> None:
        """Delete ``key`` and prune empty parent directories."""
        path = self._path(key)
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        parent = path.parent
        while parent != self.root:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    def mtime(self, key: str) -> float:
        """Return the modification time of ``key``."""
        try:
            return self._path(key).stat().st_mtime
        except OSError as exc:
            raise DestinationError(f"Cannot stat {key!r}: {exc}") from exc

    def lock(self, timeout: float = 30.0) -> AbstractContextManager[None]:
        """Lock the destination (``.lock`` file, stale after 60 s)."""
        return exclusive_lock(self.root / ".lock", timeout, DestinationError)

    def delete_tree(self, prefix: str) -> None:
        """Delete every key under the directory ``prefix`` (best effort)."""
        shutil.rmtree(self._path(prefix), ignore_errors=True)
