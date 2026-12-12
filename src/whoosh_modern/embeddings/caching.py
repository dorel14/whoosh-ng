"""Caching wrapper for embedding providers.

Vectors are stored as float32 ``bytes`` so any ``CacheBackend`` (including a
remote one) can hold them.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from whoosh_modern.cache.backend import CacheBackend
from whoosh_modern.cache.memory import MemoryCacheBackend


class CachingEmbeddingProvider:
    """Wrap an embedding provider and cache its vectors in a ``CacheBackend``.

    Unknown attributes (``dimension``, ``model_name``, ...) are forwarded to
    the wrapped provider.

    Example::

        backend = MemoryCacheBackend()
        provider = CachingEmbeddingProvider(real_provider, backend)
        provider.embed("hello")  # computed
        provider.embed("hello")  # cached
    """

    def __init__(
        self,
        provider: Any,
        backend: CacheBackend | None = None,
        namespace: str | None = None,
        ttl: float | None = None,
    ) -> None:
        """Initialize the wrapper.

        Args:
            provider: Provider with ``embed`` and optionally ``embed_batch``.
            backend: Cache backend. Defaults to a new ``MemoryCacheBackend``.
            namespace: Key namespace. Defaults to the provider's
                ``model_name`` or its class name.
            ttl: TTL in seconds for stored vectors. None means no expiry.
        """
        self._provider = provider
        self._backend: CacheBackend = backend if backend is not None else MemoryCacheBackend()
        self._namespace: str = (
            namespace
            if namespace is not None
            else str(getattr(provider, "model_name", type(provider).__name__))
        )
        self._ttl = ttl

    def __getattr__(self, name: str) -> Any:
        # Only called when normal lookup fails; guard against recursion
        # before ``_provider`` is set (copy/pickle).
        if name == "_provider":
            raise AttributeError(name)
        return getattr(self._provider, name)

    def _key(self, text: str) -> str:
        # Cache key only, not a security use: SHA-1 is short and fast enough.
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()  # noqa: S324
        return f"emb:{self._namespace}:{digest}"

    def _store(self, text: str, vector: Any) -> None:
        blob = np.asarray(vector, dtype=np.float32).tobytes()
        self._backend.set(self._key(text), blob, self._ttl)

    def _lookup(self, text: str) -> np.ndarray | None:
        blob = self._backend.get(self._key(text))
        if blob is None:
            return None
        return np.frombuffer(blob, dtype=np.float32).copy()

    def embed(self, text: str) -> Any:
        """Embed one text, using the cache when possible."""
        hit = self._lookup(text)
        if hit is not None:
            return hit
        vector = self._provider.embed(text)
        self._store(text, vector)
        return vector

    def embed_batch(self, texts: list[str]) -> list[Any]:
        """Embed many texts; only cache misses reach the provider, once.

        Args:
            texts: Texts to embed.

        Returns:
            Vectors in input order.
        """
        results: dict[str, Any] = {}
        misses: list[str] = []
        unique = list(dict.fromkeys(texts))
        # One round trip for backends that support it (Redis MGET)
        get_many = getattr(self._backend, "get_many", None)
        if get_many is not None:
            blobs = get_many([self._key(t) for t in unique])
        else:
            blobs = [self._backend.get(self._key(t)) for t in unique]
        for text, blob in zip(unique, blobs, strict=True):
            if blob is not None:
                results[text] = np.frombuffer(blob, dtype=np.float32).copy()
            else:
                misses.append(text)
        if misses:
            batch = getattr(self._provider, "embed_batch", None)
            vectors = (
                list(batch(misses))
                if batch is not None
                else [self._provider.embed(t) for t in misses]
            )
            if len(vectors) != len(misses):
                raise RuntimeError(
                    f"Provider returned {len(vectors)} vectors for {len(misses)} texts"
                )
            to_store: dict[str, bytes] = {}
            for text, vector in zip(misses, vectors, strict=True):
                results[text] = vector
                to_store[self._key(text)] = np.asarray(vector, dtype=np.float32).tobytes()
            set_many = getattr(self._backend, "set_many", None)
            if set_many is not None:
                set_many(to_store, self._ttl)
            else:
                for key, blob in to_store.items():
                    self._backend.set(key, blob, self._ttl)
        return [results[t] for t in texts]

    def stats(self) -> dict[str, Any]:
        """Return the backend statistics."""
        return self._backend.stats()
