"""Taskiq dispatcher and worker task for the enrichment outbox.

The SQLite outbox stays authoritative. The dispatcher only publishes "work is
ready" (ids, never text or vectors) to a Taskiq broker chosen by the caller; the
worker task drains the outbox with the local :class:`EnrichmentRunner`, so leases,
generations and retries behave exactly as without a broker. Delivery is
at-least-once: a redelivered or stale message finds nothing to claim and is a no-op.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from types import ModuleType
from typing import Any

from whoosh_modern.enrichment.models import (
    EnrichmentDispatchResult,
    EnrichmentRequest,
    JobStatus,
)
from whoosh_modern.enrichment.runner import EnrichmentRunner

logger = logging.getLogger(__name__)

__all__ = ["DEFAULT_TASK_NAME", "TaskiqDispatcher", "make_enrichment_task", "require_taskiq"]

DEFAULT_TASK_NAME = "whoosh_ng.enrichment.run"


def require_taskiq(module: str = "taskiq", extra: str = "enrichment-taskiq") -> ModuleType:
    """Import ``module`` lazily, with an error naming the extra to install."""
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise ImportError(f"{module} is required: pip install 'whoosh-ng[{extra}]'") from exc


class TaskiqDispatcher:
    """``EnrichmentDispatcher`` that publishes one Taskiq message per request.

    The message carries ``index_id``, ``document_ids``, ``kind`` and ``request_id``
    only. The broker is the caller's (any Taskiq broker); call ``await broker.startup()``
    before dispatching. The commit path of ``EnrichingBatchWriter`` runs each dispatch
    on a private event loop: prefer a broker whose connections are not tied to one loop,
    or one that opens them per call.

    Args:
        broker: A started Taskiq ``AsyncBroker``.
        task_name: Name under which the worker registered the task.
    """

    def __init__(self, broker: Any, task_name: str = DEFAULT_TASK_NAME) -> None:
        self._kicker_cls = require_taskiq("taskiq.kicker").AsyncKicker
        self._broker = broker
        self._task_name = task_name

    async def dispatch(self, request: EnrichmentRequest) -> EnrichmentDispatchResult:
        """Publish the request; ``accepted`` is False when the broker refuses it."""
        try:
            kicker = self._kicker_cls(self._task_name, self._broker, {})
            await kicker.kiq(
                request.index_id, list(request.document_ids), request.kind, request.request_id
            )
        except Exception:
            logger.exception("taskiq publish failed; the outbox keeps the jobs")
            return EnrichmentDispatchResult(request.request_id, accepted=False)
        return EnrichmentDispatchResult(request.request_id, accepted=True)

    async def get_status(self, request_id: str) -> JobStatus | None:
        """Always None: job state lives in the outbox, not in the broker."""
        return None


def make_enrichment_task(
    broker: Any, runner: EnrichmentRunner, *, task_name: str = DEFAULT_TASK_NAME
) -> Any:
    """Register the worker task on ``broker`` and return it.

    The task drains the outbox through ``runner`` (in a thread: the runner is
    synchronous). The message is only a nudge: claiming is by lease, so a duplicate
    delivery, an already-done job or a stale generation claims nothing and
    returns zero counts. A failing embedding goes through the outbox retry path
    (``store.fail``) inside the runner; an exception that escapes (outbox
    unreachable) is raised to Taskiq, whose retry middleware may re-run the task.

    Args:
        broker: The worker's Taskiq broker.
        runner: Runner bound to the index, outbox, vector store and embedder.
        task_name: Registered name; must match the dispatcher's.

    Returns:
        The decorated Taskiq task; it returns the runner's summed counts.
    """

    async def enrich(
        index_id: str, document_ids: list[str], kind: str, request_id: str = ""
    ) -> dict[str, int]:
        return await asyncio.to_thread(runner.run_until_idle)

    return broker.register_task(enrich, task_name=task_name)
