"""Persistence of sync jobs and run history (DSM-7).

``FileJobStore`` keeps ``jobs/<dataset>.json`` and a bounded
``runs/<dataset>.json`` history, written atomically under a lock.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from whoosh_modern._atomic import atomic_write_json, exclusive_lock
from whoosh_modern.datasets.dataset import validate_name
from whoosh_modern.sync.jobs import SyncError, SyncJob, SyncRun

__all__ = ["FileJobStore", "JobStore"]


@runtime_checkable
class JobStore(Protocol):
    """Where jobs and run history are kept."""

    def get_job(self, dataset: str) -> SyncJob | None:
        """Return the job of ``dataset`` or ``None``."""
        ...

    def list_jobs(self) -> list[SyncJob]:
        """Return every job, sorted by dataset."""
        ...

    def save_job(self, job: SyncJob) -> None:
        """Create or replace a job."""
        ...

    def delete_job(self, dataset: str) -> bool:
        """Delete a job; return whether it existed."""
        ...

    def save_run(self, run: SyncRun) -> None:
        """Insert or update a run (matched by ``run_id``)."""
        ...

    def list_runs(self, dataset: str, limit: int = 20) -> list[SyncRun]:
        """Return the latest runs of ``dataset``, newest first."""
        ...


class FileJobStore:
    """JSON file implementation of :class:`JobStore`.

    Args:
        directory: Root directory; created on first write.
        history_limit: Runs kept per dataset (oldest dropped).
        lock_timeout: Seconds to wait for another writer.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str],
        *,
        history_limit: int = 100,
        lock_timeout: float = 10.0,
    ) -> None:
        if history_limit < 1:
            raise ValueError("history_limit must be >= 1")
        self.directory = Path(directory)
        self.history_limit = history_limit
        self.lock_timeout = lock_timeout

    def _job_path(self, dataset: str) -> Path:
        return self.directory / "jobs" / f"{validate_name(dataset)}.json"

    def _runs_path(self, dataset: str) -> Path:
        return self.directory / "runs" / f"{validate_name(dataset)}.json"

    @staticmethod
    def _read(path: Path) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except ValueError as exc:
            raise SyncError(f"corrupt sync file {path.name}: {exc}") from exc

    def _write(self, path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(path, data)

    def _locked(self, path: Path) -> Any:
        path.parent.mkdir(parents=True, exist_ok=True)
        return exclusive_lock(path.with_name(path.name + ".lock"), self.lock_timeout, SyncError)

    def get_job(self, dataset: str) -> SyncJob | None:
        """Return the job of ``dataset``.

        Raises:
            SyncError: If the file is corrupt.
        """
        data = self._read(self._job_path(dataset))
        try:
            return None if data is None else SyncJob.from_dict(data)
        except (KeyError, ValueError, TypeError) as exc:
            raise SyncError(f"corrupt job {dataset!r}: {exc}") from exc

    def list_jobs(self) -> list[SyncJob]:
        """Return every job, sorted by dataset."""
        folder = self.directory / "jobs"
        if not folder.is_dir():
            return []
        jobs = (self.get_job(p.stem) for p in sorted(folder.glob("*.json")))
        return [j for j in jobs if j is not None]

    def save_job(self, job: SyncJob) -> None:
        """Create or replace ``job``."""
        path = self._job_path(job.dataset)
        with self._locked(path):
            self._write(path, job.to_dict())

    def delete_job(self, dataset: str) -> bool:
        """Delete the job of ``dataset``."""
        try:
            self._job_path(dataset).unlink()
        except FileNotFoundError:
            return False
        return True

    def save_run(self, run: SyncRun) -> None:
        """Insert or update ``run`` in its dataset history."""
        path = self._runs_path(run.dataset)
        with self._locked(path):
            rows: list[dict[str, Any]] = self._read(path) or []
            rows = [r for r in rows if r.get("run_id") != run.run_id]
            rows.append(run.to_dict())
            self._write(path, rows[-self.history_limit :])

    def list_runs(self, dataset: str, limit: int = 20) -> list[SyncRun]:
        """Return the latest ``limit`` runs, newest first."""
        rows: list[dict[str, Any]] = self._read(self._runs_path(dataset)) or []
        return [SyncRun.from_dict(r) for r in reversed(rows[-max(limit, 0) :])] if limit else []
