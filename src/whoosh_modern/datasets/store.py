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


class FileDatasetStore:
    """One JSON file per dataset in a directory.

    Args:
        directory: Directory holding the ``<name>.json`` files; created on
            first save.
    """

    def __init__(self, directory: str | os.PathLike[str]) -> None:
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
        """
        path = self._path(dataset.name)
        self.directory.mkdir(parents=True, exist_ok=True)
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
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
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
