"""Dispatchers: a no-op and an in-process one.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable

from whoosh_modern.enrichment.models import (
    EnrichmentDispatchResult,
    EnrichmentRequest,
    JobStatus,
)

__all__ = ["LocalDispatcher", "NoOpDispatcher"]


class NoOpDispatcher:
    """Accepts nothing: indexing runs without enrichment."""

    async def dispatch(self, request: EnrichmentRequest) -> EnrichmentDispatchResult:
        """Drop the request."""
        return EnrichmentDispatchResult(request.request_id, accepted=False)

    async def get_status(self, request_id: str) -> JobStatus | None:
        """Always None: nothing is ever tracked."""
        return None


class LocalDispatcher:
    """Runs the handler inline, in the caller's task: deterministic, for tests and tiny setups.

    Args:
        handler: Called with each request; may be sync or async. An exception
            marks the request ``FAILED`` and is not raised to the caller.
    """

    def __init__(self, handler: Callable[[EnrichmentRequest], Awaitable[None] | None]) -> None:
        self._handler = handler
        self._status: dict[str, JobStatus] = {}

    async def dispatch(self, request: EnrichmentRequest) -> EnrichmentDispatchResult:
        """Run the handler and record the outcome."""
        try:
            outcome = self._handler(request)
            if inspect.isawaitable(outcome):
                await outcome
            self._status[request.request_id] = JobStatus.DONE
        except Exception:
            self._status[request.request_id] = JobStatus.FAILED
        return EnrichmentDispatchResult(request.request_id, accepted=True)

    async def get_status(self, request_id: str) -> JobStatus | None:
        """Return the recorded status, or None."""
        return self._status.get(request_id)
