"""Persistence of :class:`~whoosh_modern.datasets.dataset.Dataset` definitions.

:class:`FileDatasetStore` keeps one JSON file per dataset and replaces it
atomically (temporary file then :func:`os.replace`). Writes use optimistic
concurrency: a save only succeeds when the stored version is the one the caller
read. JSON only, never pickle.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

from whoosh_modern.datasets.dataset import Dataset, DatasetError, validate_name

__all__ = ["DatasetStore", "DatasetConflictError", "FileDatasetStore"]


class DatasetConflictError(DatasetError):
    """The stored dataset changed (or exists) since the caller read it."""


@runtime_checkable
class DatasetStore(Protocol):
    """Where datasets are kept."""

    def get(self, name: str) -> Dataset | None:
        """Return the dataset called ``name`` or ``None``."""
        ...

    def list(self) -> list[Dataset]:
        """Return every dataset, sorted by name."""
        ...

    def save(self, dataset: Dataset) -> Dataset:
        """Store ``dataset`` and return it with its new version."""
        ...

    def delete(self, name: str) -> bool:
        """Delete ``name``; return whether it existed."""
        ...


_STALE_LOCK_SECONDS = 60.0
"""A lock file older than this is left over from a crashed writer."""


@contextlib.contextmanager
def _exclusive_lock(lock: Path, timeout: float) -> Iterator[None]:
    """Hold ``lock`` (created with ``O_EXCL``) for the duration of the block.

    Raises:
        DatasetError: If the lock is still held after ``timeout`` seconds.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > _STALE_LOCK_SECONDS:
                    lock.unlink()
                    continue
            if time.monotonic() >= deadline:
                raise DatasetError(
                    f"dataset lock {lock.name!r} is held by another writer"
                ) from None
            time.sleep(0.05)
            continue
        os.close(fd)
        break
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


class FileDatasetStore:
    """One JSON file per dataset in a directory.

    Args:
        directory: Directory holding the ``<name>.json`` files; created on
            first save.
        lock_timeout: Seconds :meth:`save` waits for another process
            saving the same dataset.
    """

    def __init__(self, directory: str | os.PathLike[str], *, lock_timeout: float = 10.0) -> None:
        self.lock_timeout = lock_timeout
        self.directory = Path(directory)

    def _path(self, name: str) -> Path:
        return self.directory / f"{validate_name(name)}.json"

    def get(self, name: str) -> Dataset | None:
        """Return the dataset called ``name``.

        Raises:
            DatasetError: If the name is invalid or the file is corrupt.
        """
        path = self._path(name)
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            return Dataset.from_dict(json.loads(text))
        except (ValueError, KeyError, TypeError) as exc:
            raise DatasetError(f"corrupt dataset file {path.name}: {exc}") from exc

    def list(self) -> list[Dataset]:
        """Return every dataset, sorted by name."""
        if not self.directory.is_dir():
            return []
        found = (self.get(p.stem) for p in sorted(self.directory.glob("*.json")))
        return [d for d in found if d is not None]

    def save(self, dataset: Dataset) -> Dataset:
        """Store ``dataset``.

        A new dataset has ``version == 0``; each save stores ``version + 1``.

        Args:
            dataset: The dataset, carrying the version the caller last read.

        Returns:
            The stored copy with its new version and ``updated`` timestamp.

        Raises:
            DatasetConflictError: If the stored version differs.
            DatasetError: If another process holds the dataset lock longer
                than ``lock_timeout``.
        """
        path = self._path(dataset.name)
        self.directory.mkdir(parents=True, exist_ok=True)
        # The lock makes read-check-write atomic across processes.
        with _exclusive_lock(path.with_name(path.name + ".lock"), self.lock_timeout):
            return self._save_locked(dataset, path)

    def _save_locked(self, dataset: Dataset, path: Path) -> Dataset:
        """Check the version and write ``dataset``; the caller holds the lock."""
        current = self.get(dataset.name)
        stored_version = current.version if current else 0
        if stored_version != dataset.version:
            raise DatasetConflictError(
                f"dataset {dataset.name!r} is at version {stored_version}, "
                f"save was based on version {dataset.version}; reload and retry"
            )
        now = datetime.now(UTC).isoformat()
        saved = replace(
            dataset,
            version=stored_version + 1,
            created=current.created if current else (dataset.created or now),
            updated=now,
        )
        fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=path.stem, suffix=".tmp")
        try:
            try:
                handle = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
            except BaseException:
                os.close(fd)
                raise
            with handle:
                json.dump(saved.to_dict(), handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        return saved

    def delete(self, name: str) -> bool:
        """Delete ``name``; return whether it existed."""
        try:
            self._path(name).unlink()
        except FileNotFoundError:
            return False
        return True
