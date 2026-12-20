"""State stores: application data captured in the same backup as the index.

A *state store* is any piece of application state that must be restored
together with the index: JSON checkpoints, datasets, sync jobs, and, with
EPIC 24, the ``enrichment.sqlite`` database (vector side store and outbox).
Three kinds exist:

- :class:`DirectoryStore`: a directory tree of files (the JSON stores);
- :class:`SQLiteStore`: one SQLite database, copied with the online backup API
  (``sqlite3.Connection.backup``), so it is consistent while writers are active;
- :class:`FileStore`: one plain file (e.g. an embedding cache ``.npz``).

Capture order is fixed by ``backup_index``: the index snapshot first, then the
stores. A checkpoint may therefore be ahead of the index, never behind it, and
replaying a few documents is idempotent (upsert).

Consistency hook: every store has :meth:`StateStore.verify_restored`, called
after the store's files were fetched and verified but *before* anything
replaces the target, with the directory of the restored index. It does nothing
by default. A store holding data tied to index generations (EPIC 24: no vector
may refer to a generation missing from the restored index) overrides it, or
receives a ``check`` callable, and raises to refuse the restore; the target is
then left untouched.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sqlite3
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from whoosh_modern.backup.errors import BackupError, RestoreError, TargetBusyError

if TYPE_CHECKING:
    from whoosh_modern.backup.manifest import BackupManifest

__all__ = ["ConsistencyCheck", "DirectoryStore", "FileStore", "SQLiteStore", "StateStore"]

ConsistencyCheck = Callable[[Path, Path, "BackupManifest"], None]
"""``check(index_dir, store_dir, manifest)``: raise to refuse the restore."""

_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")
_SKIP_SUFFIXES = (".lock", ".tmp")


class StateStore:
    """Base class of state stores.

    Args:
        name: Store name, unique in a backup (letters, digits, ``_ . -``).
        check: Optional consistency hook, see :meth:`verify_restored`.

    Attributes:
        kind: Store kind written to the manifest.
    """

    kind = "store"

    def __init__(self, name: str, *, check: ConsistencyCheck | None = None) -> None:
        if not _NAME.match(name):
            raise ValueError(f"Invalid store name {name!r}")
        self.name = name
        self._check = check

    def capture(self, out_dir: Path) -> list[str]:
        """Copy the store into ``out_dir``.

        Args:
            out_dir: Empty staging directory for this store.

        Returns:
            The captured files, relative to ``out_dir`` (``/`` separated).
        """
        raise NotImplementedError

    def install(self, restored_dir: Path) -> None:
        """Replace the live store with the verified files in ``restored_dir``.

        Raises:
            TargetBusyError: If the live store is in use and cannot be replaced.
        """
        raise NotImplementedError

    def verify_restored(self, index_dir: Path, store_dir: Path, manifest: BackupManifest) -> None:
        """Check the restored store against the restored index.

        Called before anything is replaced. The default does nothing (or runs
        the ``check`` callable given at construction).

        Args:
            index_dir: Directory of the restored (verified, not yet swapped) index.
            store_dir: Directory holding the restored files of this store.
            manifest: Manifest of the backup being restored.

        Raises:
            Exception: Any exception refuses the restore (wrapped in
                :class:`RestoreError`); the target stays untouched.
        """
        if self._check is not None:
            self._check(index_dir, store_dir, manifest)


class DirectoryStore(StateStore):
    """A directory of files, such as a ``FileCheckpointStore`` or ``FileJobStore``.

    Lock files and temporary files (``*.lock``, ``*.tmp``) are not archived.
    Each file is written atomically by the stores, so a copy file by file is
    consistent file by file.

    Args:
        name: Store name.
        path: The directory (may be missing: an empty store is captured).
        check: Optional consistency hook.
    """

    kind = "directory"

    def __init__(
        self, name: str, path: str | os.PathLike[str], *, check: ConsistencyCheck | None = None
    ) -> None:
        super().__init__(name, check=check)
        self.path = Path(path)

    def capture(self, out_dir: Path) -> list[str]:
        """Copy every file of the directory tree."""
        files: list[str] = []
        if not self.path.is_dir():
            return files
        for dirpath, dirs, names in os.walk(self.path):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for fname in sorted(names):
                if fname.startswith(".") or fname.endswith(_SKIP_SUFFIXES):
                    continue
                src = Path(dirpath, fname)
                rel = src.relative_to(self.path).as_posix()
                dst = out_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copyfile(src, dst)
                except FileNotFoundError:
                    continue  # removed between listing and copy
                files.append(rel)
        return files

    def install(self, restored_dir: Path) -> None:
        """Swap the directory for the restored one (rollback on failure)."""
        target = self.path.absolute()
        target.parent.mkdir(parents=True, exist_ok=True)
        tag = uuid.uuid4().hex
        new = target.with_name(f".{target.name}.restore-{tag}")
        old = target.with_name(f".{target.name}.old-{tag}")
        shutil.copytree(restored_dir, new)
        had_old = target.exists()
        try:
            if had_old:
                os.rename(target, old)
            try:
                os.rename(new, target)
            except OSError:
                if had_old:
                    os.rename(old, target)
                raise
        except OSError as exc:
            shutil.rmtree(new, ignore_errors=True)
            raise TargetBusyError(f"Cannot replace store {self.name!r} at {target}: {exc}") from exc
        if had_old:
            shutil.rmtree(old, ignore_errors=True)


class FileStore(StateStore):
    """A single file (for example an embedding cache ``.npz``).

    Args:
        name: Store name.
        path: The file. A missing file is captured as an empty store.
        check: Optional consistency hook.
    """

    kind = "file"

    def __init__(
        self, name: str, path: str | os.PathLike[str], *, check: ConsistencyCheck | None = None
    ) -> None:
        super().__init__(name, check=check)
        self.path = Path(path)

    def capture(self, out_dir: Path) -> list[str]:
        """Copy the file."""
        if not self.path.is_file():
            return []
        shutil.copyfile(self.path, out_dir / self.path.name)
        return [self.path.name]

    def install(self, restored_dir: Path) -> None:
        """Replace the file by the restored one."""
        restored = restored_dir / self.path.name
        if not restored.is_file():
            return
        _replace_file(restored, self.path.absolute(), self.name)


class SQLiteStore(StateStore):
    """A SQLite database, copied consistently while it is being written.

    The copy uses ``Connection.backup`` (SQLite's online backup API): it takes
    a transactionally consistent snapshot, including the content of the WAL,
    without blocking writers for long. Never copy such a file with ``cp``.

    This is the plug-in point of EPIC 24: ``enrichment.sqlite`` (vectors,
    outbox, resume state) is declared as a ``SQLiteStore`` and captured in the
    same backup as the index, with a ``check`` hook verifying that no vector
    refers to a generation missing from the restored index.

    Args:
        name: Store name.
        path: The database file.
        check: Optional consistency hook; it receives the restored copy in
            ``store_dir / <file name>``.
    """

    kind = "sqlite"

    def __init__(
        self, name: str, path: str | os.PathLike[str], *, check: ConsistencyCheck | None = None
    ) -> None:
        super().__init__(name, check=check)
        self.path = Path(path)

    def capture(self, out_dir: Path) -> list[str]:
        """Copy the database with the online backup API."""
        if not self.path.is_file():
            return []
        dst_path = out_dir / self.path.name
        src = sqlite3.connect(self.path, timeout=30.0)
        try:
            dst = sqlite3.connect(dst_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
        except sqlite3.Error as exc:
            raise BackupError(f"Cannot copy SQLite store {self.name!r}: {exc}") from exc
        finally:
            src.close()
        return [self.path.name]

    def install(self, restored_dir: Path) -> None:
        """Replace the database (and drop stale ``-wal`` / ``-shm`` files)."""
        restored = restored_dir / self.path.name
        if not restored.is_file():
            return
        target = self.path.absolute()
        _replace_file(restored, target, self.name, sidecars=("-wal", "-shm"))

    def verify_restored(self, index_dir: Path, store_dir: Path, manifest: BackupManifest) -> None:
        """Run ``PRAGMA integrity_check`` on the copy, then the hook."""
        db = store_dir / self.path.name
        if db.is_file():
            con = sqlite3.connect(db)
            try:
                row = con.execute("PRAGMA integrity_check").fetchone()
            except sqlite3.Error as exc:
                raise RestoreError(
                    f"Restored SQLite store {self.name!r} is unreadable: {exc}"
                ) from exc
            finally:
                con.close()
            if not row or row[0] != "ok":
                raise RestoreError(f"Restored SQLite store {self.name!r} fails integrity_check")
        super().verify_restored(index_dir, store_dir, manifest)


def _replace_file(restored: Path, target: Path, name: str, sidecars: tuple[str, ...] = ()) -> None:
    """Atomically replace ``target`` by a copy of ``restored``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.restore-{uuid.uuid4().hex}")
    shutil.copyfile(restored, tmp)
    try:
        for suffix in sidecars:
            side = target.with_name(target.name + suffix)
            with contextlib.suppress(FileNotFoundError):
                side.unlink()
        os.replace(tmp, target)
    except OSError as exc:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise TargetBusyError(f"Cannot replace store {name!r} at {target}: {exc}") from exc
