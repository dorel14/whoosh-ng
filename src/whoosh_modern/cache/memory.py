"""Thread-safe in-memory LRU cache backend with optional TTL.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any


class MemoryCacheBackend:
    """In-process LRU cache implementing ``CacheBackend``.

    Entries are evicted least-recently-used first once ``maxsize`` is exceeded.
    Expired entries count as misses and are removed on access. Any object can
    be stored as is.
    ``get`` returns the stored object itself, not a copy: do not mutate
    a mutable value you got from the cache (store ``bytes`` to be safe).

    Example::

        cache = MemoryCacheBackend(maxsize=1000, default_ttl=60.0)
        cache.set("k", b"value")
        cache.get("k")
    """

    def __init__(self, maxsize: int = 8192, default_ttl: float | None = None) -> None:
        """Initialize the cache.

        Args:
            maxsize: Maximum number of entries. Must be positive.
            default_ttl: TTL in seconds applied when ``set`` gets no ttl.
                None means entries do not expire.

        Raises:
            ValueError: If ``maxsize`` is not positive.
        """
        if maxsize <= 0:
            raise ValueError(f"maxsize must be positive, got {maxsize}")
        self._maxsize = maxsize
        self._default_ttl = default_ttl
        self._lock = threading.Lock()
        # key -> (value, expires_at or None)
        self._data: OrderedDict[str, tuple[Any, float | None]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def _is_expired(self, expires_at: float | None) -> bool:
        return expires_at is not None and time.monotonic() >= expires_at

    def get(self, key: str) -> Any | None:
        """Return the cached value, or None on a miss or expired entry."""
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self._misses += 1
                return None
            value, expires_at = entry
            if self._is_expired(expires_at):
                del self._data[key]
                self._misses += 1
                return None
            self._data.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store a value, evicting the least recently used entry if full.

        Args:
            key: Cache key.
            value: Value to store.
            ttl: TTL in seconds; falls back to ``default_ttl``.
        """
        effective = ttl if ttl is not None else self._default_ttl
        expires_at = None if effective is None else time.monotonic() + effective
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = (value, expires_at)
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)
                self._evictions += 1

    def get_many(self, keys: list[str]) -> list[Any | None]:
        """Return the values of several keys (same as ``get`` for each)."""
        return [self.get(k) for k in keys]

    def set_many(self, items: dict[str, Any], ttl: float | None = None) -> None:
        """Store several values (same as ``set`` for each)."""
        for key, value in items.items():
            self.set(key, value, ttl)

    def delete(self, key: str) -> None:
        """Remove a key if present."""
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        """Remove every entry. Counters are kept."""
        with self._lock:
            self._data.clear()

    def stats(self) -> dict[str, Any]:
        """Return hits, misses, size, hit_rate (percent) and evictions."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = (self._hits / total * 100) if total else 0.0
            return {
                "hits": self._hits,
                "misses": self._misses,
                "size": len(self._data),
                "hit_rate": round(hit_rate, 2),
                "evictions": self._evictions,
            }

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def __contains__(self, key: object) -> bool:
        """Membership test. Not a lookup (no counters, no LRU touch)."""
        with self._lock:
            entry = self._data.get(key)  # type: ignore[arg-type]
            return entry is not None and not self._is_expired(entry[1])
