"""Cache backend protocol.

Defines the minimal contract shared by every cache backend (in-memory today,
remote ones such as Redis later).

Conventions:

- Values handed to a remote backend must be ``bytes``, ``str`` or numbers
  (:class:`~whoosh_modern.cache.redis_backend.RedisCacheBackend` stores
  nothing else and returns ``bytes``). The memory backend stores any object
  as is, so code meant to be portable must store ``bytes``.
- Backends may also offer ``get_many(keys)`` and ``set_many(items, ttl)``
  for batches (one round trip on Redis). They are optional: callers check
  for them with ``getattr`` and fall back to ``get``/``set``.
- Keys are namespaced by callers, for example ``"emb:<model>:<sha1>"``, so
  several consumers can share one backend without collisions.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class CacheBackend(Protocol):
    """Key/value cache with optional per-entry time to live."""

    def get(self, key: str) -> Any | None:
        """Return the cached value, or None on a miss or an expired entry."""
        ...

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store a value.

        Args:
            key: Cache key.
            value: Value to store.
            ttl: Time to live in seconds. None means no expiry.
        """
        ...

    def delete(self, key: str) -> None:
        """Remove a key. Does nothing if the key is missing."""
        ...

    def clear(self) -> None:
        """Remove every entry."""
        ...

    def stats(self) -> dict[str, Any]:
        """Return counters.

        The dict has at least ``hits``, ``misses``, ``size``, ``hit_rate``
        (percent, 0.0 when no lookup happened) and ``evictions``.
        """
        ...
