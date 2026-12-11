"""Process-wide registry of named cache backends.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from whoosh_modern.cache.backend import CacheBackend
from whoosh_modern.cache.memory import MemoryCacheBackend


class CacheRegistry:
    """Class-level registry so unrelated components can share a backend.

    Example::

        cache = CacheRegistry.get("embeddings")
        # elsewhere in the process, same instance:
        assert CacheRegistry.get("embeddings") is cache
    """

    _lock = threading.RLock()  # re-entrant: a factory may use the registry
    _backends: dict[str, CacheBackend] = {}  # noqa: RUF012

    @classmethod
    def register(cls, name: str, backend: CacheBackend) -> None:
        """Register (or replace) a backend under a name."""
        with cls._lock:
            cls._backends[name] = backend

    @classmethod
    def get(cls, name: str, factory: Callable[[], CacheBackend] | None = None) -> CacheBackend:
        """Return the named backend, creating and registering it if missing.

        Args:
            name: Registry name.
            factory: Builds the backend when missing. Defaults to
                ``MemoryCacheBackend()``.
        """
        with cls._lock:
            backend = cls._backends.get(name)
        if backend is not None:
            return backend
        # Build outside the lock: a factory may connect to a server or use
        # the registry itself. If two threads race, the first one registered wins.
        created = factory() if factory is not None else MemoryCacheBackend()
        with cls._lock:
            return cls._backends.setdefault(name, created)

    @classmethod
    def unregister(cls, name: str) -> None:
        """Forget a backend. Does nothing if unknown."""
        with cls._lock:
            cls._backends.pop(name, None)

    @classmethod
    def clear_all(cls) -> None:
        """Call ``clear()`` on every registered backend."""
        with cls._lock:
            backends = list(cls._backends.values())
        for backend in backends:
            backend.clear()

    @classmethod
    def stats_all(cls) -> dict[str, dict[str, Any]]:
        """Return ``stats()`` of every backend, keyed by name."""
        with cls._lock:
            items = list(cls._backends.items())
        return {name: backend.stats() for name, backend in items}

    @classmethod
    def names(cls) -> list[str]:
        """Return registered names."""
        with cls._lock:
            return list(cls._backends)

    @classmethod
    def reset(cls) -> None:
        """Forget all registrations (for tests)."""
        with cls._lock:
            cls._backends.clear()
