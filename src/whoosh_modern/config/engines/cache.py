"""Engine for building a ``CacheBackend`` from ``WhooshNGConfig.cache``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from typing import Any

from whoosh_modern.config.models import WhooshNGConfig


class CacheEngine:
    """Build the cache backend and wrap the embedding provider with it.

    Attributes:
        _config: The merged application configuration.
    """

    def __init__(self, config: WhooshNGConfig) -> None:
        """Initialize the engine with a merged configuration.

        Args:
            config: Merged Whoosh-NG configuration.
        """
        self._config = config

    def build(self) -> Any:
        """Build the configured cache backend.

        Returns:
            A :class:`whoosh_modern.cache.MemoryCacheBackend` or
            :class:`whoosh_modern.cache.RedisCacheBackend`, or ``None`` when
            there is no ``cache`` block.

        Raises:
            ImportError: If the ``redis`` backend is chosen and the ``redis``
                package is not installed (install ``whoosh-ng[redis]``).
        """
        settings = self._config.cache
        if settings is None:
            return None
        if settings.backend == "redis":
            from whoosh_modern.cache.redis_backend import RedisCacheBackend

            prefix = f"{settings.namespace}:" if settings.namespace else "whoosh:"
            return RedisCacheBackend(settings.redis_url, prefix=prefix, default_ttl=settings.ttl)
        from whoosh_modern.cache.memory import MemoryCacheBackend

        return MemoryCacheBackend(maxsize=settings.maxsize, default_ttl=settings.ttl)

    def wrap_embedding(self, provider: Any) -> Any:
        """Cache the vectors of an embedding provider in the configured backend.

        Args:
            provider: The embedding provider, or ``None``.

        Returns:
            A :class:`whoosh_modern.embeddings.caching.CachingEmbeddingProvider`
            around ``provider``; ``provider`` itself when it is ``None`` or
            there is no ``cache`` block.
        """
        if provider is None:  # nothing to cache: do not build (or import) a backend
            return None
        backend = self.build()
        if backend is None:
            return provider
        from whoosh_modern.embeddings.caching import CachingEmbeddingProvider

        settings = self._config.cache
        assert settings is not None
        return CachingEmbeddingProvider(
            provider, backend, namespace=settings.namespace, ttl=settings.ttl
        )


__all__ = ["CacheEngine"]
