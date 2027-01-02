"""Records of the synchronization manager (DSM-7).

``SyncRun`` is the history entry of one execution, ``SyncJob`` the recurring
schedule of a dataset. Both are plain JSON-serializable dataclasses.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

__all__ = [
    "RunStatus",
    "SyncCounters",
    "SyncError",
    "SyncJob",
    "SyncMode",
    "SyncRun",
    "SyncTrigger",
    "utc_now",
]

MAX_ERROR_SAMPLES = 10
"""Error samples kept per run."""


def utc_now() -> datetime:
    """Return the current time, timezone-aware (UTC)."""
    return datetime.now(UTC)


class SyncError(RuntimeError):
    """A synchronization could not start or complete."""


class SyncMode(StrEnum):
    """How much of the source a run reads."""

    FULL = "full"
    INCREMENTAL = "incremental"


class SyncTrigger(StrEnum):
    """What started a run."""

    MANUAL = "manual"
    SCHEDULED = "scheduled"


class RunStatus(StrEnum):
    """Outcome of a run."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass
class SyncCounters:
    """What a run did.

    Attributes:
        read: Source rows or events read.
        created: Documents new to the index.
        updated: Documents that replaced an existing one.
        deleted: Delete events applied.
        errors: Rows rejected or failures hit.
        unreadable: Values left out of a document kept, because they could
            not be converted (``on_error="null"``).
    """

    read: int = 0
    created: int = 0
    updated: int = 0
    deleted: int = 0
    errors: int = 0
    unreadable: int = 0

    def to_dict(self) -> dict[str, int]:
        """Return the counters as a plain dict."""
        return {
            "read": self.read,
            "created": self.created,
            "updated": self.updated,
            "deleted": self.deleted,
            "errors": self.errors,
            "unreadable": self.unreadable,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SyncCounters:
        """Rebuild from :meth:`to_dict` output."""
        return cls(**{f.name: int(data.get(f.name, 0)) for f in fields(cls)})


@dataclass
class SyncRun:
    """History entry of one synchronization.

    Attributes:
        run_id: Unique id (time-ordered).
        dataset: Dataset name.
        mode: Full or incremental.
        trigger: Manual or scheduled.
        started: ISO UTC timestamp.
        finished: ISO UTC timestamp, empty while running.
        status: See :class:`RunStatus`.
        counters: What the run did.
        error_samples: Bounded, redacted error messages.
        checkpoint_saved: Whether the checkpoint moved after the commit.
    """

    run_id: str
    dataset: str
    mode: SyncMode
    trigger: SyncTrigger = SyncTrigger.MANUAL
    started: str = ""
    finished: str = ""
    status: RunStatus = RunStatus.RUNNING
    counters: SyncCounters = field(default_factory=SyncCounters)
    error_samples: list[str] = field(default_factory=list)
    checkpoint_saved: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view."""
        return {
            "run_id": self.run_id,
            "dataset": self.dataset,
            "mode": self.mode.value,
            "trigger": self.trigger.value,
            "started": self.started,
            "finished": self.finished,
            "status": self.status.value,
            "counters": self.counters.to_dict(),
            "error_samples": list(self.error_samples),
            "checkpoint_saved": self.checkpoint_saved,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SyncRun:
        """Rebuild from :meth:`to_dict` output."""
        return cls(
            run_id=data["run_id"],
            dataset=data["dataset"],
            mode=SyncMode(data["mode"]),
            trigger=SyncTrigger(data.get("trigger", "manual")),
            started=data.get("started", ""),
            finished=data.get("finished", ""),
            status=RunStatus(data.get("status", "failed")),
            counters=SyncCounters.from_dict(data.get("counters") or {}),
            error_samples=list(data.get("error_samples") or []),
            checkpoint_saved=bool(data.get("checkpoint_saved", False)),
        )


@dataclass(frozen=True)
class SyncJob:
    """A recurring synchronization of one dataset.

    Attributes:
        dataset: Dataset name (also the job key).
        mode: Mode of the scheduled runs.
        interval_seconds: Seconds between two scheduled runs.
        enabled: Disabled jobs are never due.
        last_run_at: ISO UTC start of the last scheduled run, or empty.
    """

    dataset: str
    mode: SyncMode = SyncMode.INCREMENTAL
    interval_seconds: float = 3600.0
    enabled: bool = True
    last_run_at: str = ""

    def __post_init__(self) -> None:
        """Validate the interval.

        Raises:
            ValueError: If the interval is not positive.
        """
        if self.interval_seconds <= 0:
            raise ValueError("interval_seconds must be > 0")

    def is_due(self, now: datetime) -> bool:
        """Return whether a run should start at ``now``."""
        if not self.enabled:
            return False
        if not self.last_run_at:
            return True
        last = datetime.fromisoformat(self.last_run_at)
        return (now - last).total_seconds() >= self.interval_seconds

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view."""
        return {
            "dataset": self.dataset,
            "mode": self.mode.value,
            "interval_seconds": self.interval_seconds,
            "enabled": self.enabled,
            "last_run_at": self.last_run_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SyncJob:
        """Rebuild from :meth:`to_dict` output."""
        return cls(
            dataset=data["dataset"],
            mode=SyncMode(data.get("mode", "incremental")),
            interval_seconds=float(data.get("interval_seconds", 3600.0)),
            enabled=bool(data.get("enabled", True)),
            last_run_at=data.get("last_run_at", ""),
        )
