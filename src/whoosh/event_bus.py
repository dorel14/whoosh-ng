from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, TypeVar


@dataclass(frozen=True)
class Event:
    pass


logger = logging.getLogger(__name__)

_E = TypeVar("_E", bound=Event)


@dataclass(frozen=True)
class DocumentIndexed(Event):
    document_id: str


@dataclass(frozen=True)
class SearchExecuted(Event):
    query: str


class EventBus:
    def __init__(self) -> None:
        self._listeners: dict[type[Event], list[Callable[[Any], Coroutine[Any, Any, None]]]] = {}
        self._lock = threading.RLock()

    def subscribe(
        self, event_type: type[_E]
    ) -> Callable[
        [Callable[[_E], Coroutine[Any, Any, None]]], Callable[[_E], Coroutine[Any, Any, None]]
    ]:
        def decorator(
            func: Callable[[_E], Coroutine[Any, Any, None]],
        ) -> Callable[[_E], Coroutine[Any, Any, None]]:
            with self._lock:
                self._listeners.setdefault(event_type, []).append(func)
            return func

        return decorator

    def publish(self, event: Event) -> None:
        # Snapshot under the lock: subscribers on other threads must not mutate
        # the list while we iterate it.
        with self._lock:
            listeners = list(self._listeners.get(type(event), []))
        if not listeners:
            return

        coros = []
        for listener in listeners:
            try:
                res = listener(event)
                if hasattr(res, "__await__"):
                    coros.append(res)
            except Exception:
                # Isolate listeners: one failure must not block others or the publisher.
                logger.exception("Event listener %r failed for %r", listener, event)

        if not coros:
            return

        try:
            loop = asyncio.get_running_loop()
            for coro in coros:
                loop.create_task(coro)
        except RuntimeError:

            async def run_all():
                await asyncio.gather(*coros, return_exceptions=True)

            asyncio.run(run_all())

    def clear(self) -> None:
        with self._lock:
            self._listeners.clear()


event_bus = EventBus()
