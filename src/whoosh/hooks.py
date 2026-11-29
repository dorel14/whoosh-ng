from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

_hooks: dict[str, list[Callable[..., Any]]] = {}
# Re-entrant: a hook may register further hooks while it is being called.
_hooks_lock = threading.RLock()

logger = logging.getLogger(__name__)


class HookImpl:
    def __init__(self, func: Callable[..., Any]) -> None:
        self.func = func


def hookimpl(func: Callable[..., Any]) -> HookImpl:
    return HookImpl(func)


def register_hook(name: str, impl: HookImpl) -> None:
    with _hooks_lock:
        _hooks.setdefault(name, []).append(impl.func)


async def call_hook(name: str, *args: Any, **kwargs: Any) -> list[Any]:
    """Call all hooks registered for a name (async version for compatibility)."""
    results: list[Any] = []
    # Iterate a snapshot so registrations during the call cannot corrupt it.
    for hook in get_hooks(name):
        try:
            res = hook(*args, **kwargs)
            if hasattr(res, "__await__"):
                results.append(await res)
            else:
                results.append(res)
        except Exception as exc:
            logger.exception("Error executing hook '%s'", name, exc_info=exc)
    return results


def get_hooks(name: str) -> list[Callable[..., Any]]:
    """Return a snapshot copy of the hooks registered for a name."""
    with _hooks_lock:
        return list(_hooks.get(name, []))


def clear_hooks(name: str | None = None) -> None:
    """Clear hooks. If name is None, clear all hooks."""
    with _hooks_lock:
        if name is None:
            _hooks.clear()
        else:
            _hooks.pop(name, None)
