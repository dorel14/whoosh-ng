"""Redis cache backend.

Shares a cache between processes or machines, for example the query
embeddings of several API workers. Requires the optional ``redis`` package
(``pip install whoosh-ng[redis]``); it is imported only when a backend is
created without a client.

Values are stored as Redis strings: ``bytes``, ``str``, ``int`` and
``float`` only. Nothing is pickled, because a shared Redis is not trusted
input. :meth:`RedisCacheBackend.get` returns ``bytes`` (Redis does not keep
the type), so store ``bytes`` when you need the exact value back, as
:class:`~whoosh_modern.embeddings.caching.CachingEmbeddingProvider` does.

Every key is prefixed (``"whoosh:"`` by default). :meth:`RedisCacheBackend.clear`
deletes only the keys under that prefix, never the whole database.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import threading
from typing import Any

_ALLOWED_TYPES = (bytes, str, int, float)


class RedisCacheBackend:
    """Cache backend stored in Redis.

    Example::

        backend = RedisCacheBackend("redis://localhost:6379/0", prefix="myapp:")
        provider = CachingEmbeddingProvider(real_provider, backend)

    Hit and miss counters are local to this object; eviction is done by the
    Redis server (``maxmemory-policy``), so ``evictions`` is always 0.
    """

    def __init__(
        self,
        url: str = "redis://localhost:6379/0",
        *,
        prefix: str = "whoosh:",
        default_ttl: float | None = None,
        client: Any | None = None,
    ) -> None:
        """Initialize the backend.

        Args:
            url: Redis URL, used when ``client`` is not given.
            prefix: Prefix added to every key. Must not be empty.
            default_ttl: TTL in seconds applied when ``set`` gets no ttl.
                None means entries do not expire.
            client: An existing ``redis.Redis`` client (or a compatible
                object with ``get``, ``set``, ``delete`` and ``scan_iter``).

        Raises:
            ValueError: If ``prefix`` is empty.
            ImportError: If ``client`` is None and ``redis`` is not installed.
        """
        if not prefix:
            raise ValueError("prefix must not be empty: clear() deletes keys by prefix")
        if client is None:
            try:
                import redis  # pyright: ignore[reportMissingImports]
            except ImportError as exc:
                raise ImportError(
                    "RedisCacheBackend needs the redis package: pip install whoosh-ng[redis]"
                ) from exc
            client = redis.Redis.from_url(url)
        self._client: Any = client
        self._prefix = prefix
        self._default_ttl = default_ttl
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def _key(self, key: str) -> str:
        return self._prefix + key

    @staticmethod
    def _check(value: Any) -> None:
        # bool is an int subclass: refuse it, Redis would store b"True"
        if isinstance(value, bool) or not isinstance(value, _ALLOWED_TYPES):
            raise TypeError(
                f"RedisCacheBackend stores bytes, str, int or float, not {type(value).__name__}"
            )

    def get(self, key: str) -> bytes | None:
        """Return the stored bytes, or None on a miss or an expired entry."""
        value = self._client.get(self._key(key))
        with self._lock:
            if value is None:
                self._misses += 1
            else:
                self._hits += 1
        return value

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store a value.

        Args:
            key: Cache key (the prefix is added).
            value: ``bytes``, ``str``, ``int`` or ``float``.
            ttl: TTL in seconds; falls back to ``default_ttl``.

        Raises:
            TypeError: If ``value`` has another type.
        """
        self._check(value)
        effective = ttl if ttl is not None else self._default_ttl
        if effective is None:
            self._client.set(self._key(key), value)
        else:
            # Milliseconds, at least 1: Redis rejects a zero expiry
            self._client.set(self._key(key), value, px=max(1, int(effective * 1000)))

    def get_many(self, keys: list[str]) -> list[bytes | None]:
        """Return the values of several keys in one round trip (``MGET``)."""
        if not keys:
            return []
        values = list(self._client.mget([self._key(k) for k in keys]))
        found = sum(v is not None for v in values)
        with self._lock:
            self._hits += found
            self._misses += len(values) - found
        return values

    def set_many(self, items: dict[str, Any], ttl: float | None = None) -> None:
        """Store several values in one round trip (a pipeline).

        Raises:
            TypeError: If a value is not ``bytes``, ``str``, ``int`` or ``float``.
        """
        for value in items.values():
            self._check(value)
        effective = ttl if ttl is not None else self._default_ttl
        pipe = self._client.pipeline(transaction=False)
        for key, value in items.items():
            if effective is None:
                pipe.set(self._key(key), value)
            else:
                pipe.set(self._key(key), value, px=max(1, int(effective * 1000)))
        pipe.execute()

    def delete(self, key: str) -> None:
        """Remove a key; no error if it is missing."""
        self._client.delete(self._key(key))

    def _scan(self) -> Any:
        return self._client.scan_iter(match=self._prefix + "*", count=1000)

    def clear(self) -> None:
        """Delete every key under this backend's prefix, 1000 keys per call."""
        batch: list[Any] = []
        for key in self._scan():
            batch.append(key)
            if len(batch) >= 1000:
                self._client.delete(*batch)
                batch = []
        if batch:
            self._client.delete(*batch)

    def stats(self) -> dict[str, Any]:
        """Return hit/miss counters and the number of keys under the prefix.

        Counting keys scans the prefix on the server: call it for monitoring
        or debugging, not in a hot path.
        """
        size = sum(1 for _ in self._scan())
        with self._lock:
            total = self._hits + self._misses
            hit_rate = (self._hits / total * 100) if total else 0.0
            return {
                "hits": self._hits,
                "misses": self._misses,
                "size": size,
                "hit_rate": round(hit_rate, 2),
                "evictions": 0,
            }


__all__ = ["RedisCacheBackend"]
