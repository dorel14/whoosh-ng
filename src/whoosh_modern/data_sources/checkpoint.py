"""Persistent checkpoints for resumable and incremental data source scans.

A :class:`Checkpoint` records how far a source has been read: a byte offset
and line number for file sources, and the last incremental value (with the
line or id that breaks timestamp ties) for incremental scans. A
:class:`CheckpointStore` saves and loads checkpoints by key;
:class:`FileCheckpointStore` keeps one JSON file per key and replaces it
atomically, so an interruption never leaves a half-written checkpoint.

The module is source-agnostic: the CSV source uses it first, and the SQL
sources reuse it with their own ``cursor`` and ``tie_break`` values.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from whoosh_modern.exceptions import DataSourceError

__all__ = ["Checkpoint", "CheckpointStore", "FileCheckpointStore"]


@dataclass(frozen=True)
class Checkpoint:
    """Position reached by a scan.

    All fields must be JSON-serializable. Datetimes are stored as ISO
    strings by the source that produces them.

    Attributes:
        offset: Byte offset of the next unread record (file sources).
        line: Number of the last physical line consumed (file sources).
        cursor: Last incremental value seen, or ``None``.
        tie_break: Line number or id of the last record at ``cursor``;
            together with ``cursor`` it orders records that share the same
            timestamp.
        extra: Source-specific data (file fingerprint, ...).
    """

    offset: int = 0
    line: int = 0
    cursor: Any = None
    tie_break: Any = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dict.

        Returns:
            The checkpoint as plain data.
        """
        return {
            "offset": self.offset,
            "line": self.line,
            "cursor": self.cursor,
            "tie_break": self.tie_break,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Checkpoint:
        """Build a checkpoint from :meth:`to_dict` output.

        Args:
            data: A mapping with any of the checkpoint keys; unknown keys
                are ignored.

        Returns:
            The checkpoint.
        """
        return cls(
            offset=int(data.get("offset", 0)),
            line=int(data.get("line", 0)),
            cursor=data.get("cursor"),
            tie_break=data.get("tie_break"),
            extra=dict(data.get("extra") or {}),
        )


@runtime_checkable
class CheckpointStore(Protocol):
    """Where checkpoints are kept, addressed by a string key."""

    def load(self, key: str) -> Checkpoint | None:
        """Return the checkpoint saved under ``key``, or ``None``."""
        ...

    def save(self, key: str, checkpoint: Checkpoint) -> None:
        """Save ``checkpoint`` under ``key``, replacing any previous one."""
        ...

    def delete(self, key: str) -> None:
        """Forget the checkpoint under ``key`` (no error if absent)."""
        ...


class FileCheckpointStore:
    """Checkpoint store writing one JSON file per key in a directory.

    The file is written to a temporary name, flushed to disk, then moved
    over the target with :func:`os.replace`, which is atomic.

    Args:
        directory: Directory holding the checkpoint files; created on the
            first save.

    Example::

        store = FileCheckpointStore(".checkpoints")
        store.save("articles", Checkpoint(offset=1024, line=40))
        store.load("articles").offset  # 1024
    """

    def __init__(self, directory: str | os.PathLike[str]) -> None:
        self.directory = Path(directory)

    def _path(self, key: str) -> Path:
        """Return the file of ``key`` (unsafe characters are replaced)."""
        if not key:
            raise DataSourceError("Checkpoint key must not be empty", source="checkpoint")
        return self.directory / (re.sub(r"[^\w.-]", "_", key) + ".json")

    def load(self, key: str) -> Checkpoint | None:
        """Return the checkpoint saved under ``key``.

        Args:
            key: Checkpoint key.

        Returns:
            The checkpoint, or ``None`` if none was saved.

        Raises:
            DataSourceError: If the file exists but is unreadable or corrupt.
        """
        path = self._path(key)
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as e:
            raise DataSourceError(
                f"Cannot read checkpoint {key!r}: {e}", source="checkpoint"
            ) from e
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            return Checkpoint.from_dict(data)
        except (ValueError, TypeError) as e:
            raise DataSourceError(f"Corrupt checkpoint {key!r}: {e}", source="checkpoint") from e

    def save(self, key: str, checkpoint: Checkpoint) -> None:
        """Atomically save ``checkpoint`` under ``key``.

        Args:
            key: Checkpoint key.
            checkpoint: The position to remember.

        Raises:
            DataSourceError: If the file cannot be written.
        """
        path = self._path(key)
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=path.stem, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(checkpoint.to_dict(), f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
            except BaseException:
                with _suppress_oserror():
                    os.unlink(tmp)
                raise
        except (OSError, TypeError) as e:
            raise DataSourceError(
                f"Cannot save checkpoint {key!r}: {e}", source="checkpoint"
            ) from e

    def delete(self, key: str) -> None:
        """Forget the checkpoint under ``key``.

        Args:
            key: Checkpoint key; nothing happens if it has no checkpoint.
        """
        with _suppress_oserror():
            self._path(key).unlink()


class _suppress_oserror:  # noqa: N801
    """Context manager swallowing :class:`OSError`."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return exc_type is not None and issubclass(exc_type, OSError)
