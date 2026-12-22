"""Small helpers shared by the JSON file stores.

``exclusive_lock`` serialises writers (also across processes) with an
``O_EXCL`` lock file; ``atomic_write_json`` replaces a file in one step so a
reader never sees a half-written document. JSON only, never pickle.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

__all__ = ["atomic_write_json", "exclusive_lock"]

_STALE_LOCK_SECONDS = 60.0
"""A lock file older than this is left over from a crashed writer."""


@contextlib.contextmanager
def exclusive_lock(
    lock: Path, timeout: float, error: type[Exception] = RuntimeError
) -> Iterator[None]:
    """Hold ``lock`` (created with ``O_EXCL``) for the duration of the block.

    Args:
        lock: Lock file path.
        timeout: Seconds to wait for another holder.
        error: Exception class raised when the lock stays held.

    Raises:
        Exception: ``error`` if the lock is still held after ``timeout`` seconds.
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
                raise error(f"lock {lock.name!r} is held by another writer") from None
            time.sleep(0.05)
            continue
        os.close(fd)
        break
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def atomic_write_json(path: Path, data: Any) -> None:
    """Write ``data`` as JSON to ``path`` through a temporary file.

    Args:
        path: Destination; its directory must exist.
        data: JSON-serializable value.
    """
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.stem, suffix=".tmp")
    try:
        try:
            handle = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
        except BaseException:
            os.close(fd)
            raise
        with handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
