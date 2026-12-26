"""Engine for building a ``BaseReranker`` from ``WhooshNGConfig.reranking``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import importlib
from typing import Any

from whoosh_modern.config.engines.cache import CacheEngine
from whoosh_modern.config.models import WhooshNGConfig


class RerankingEngine:
    """Build the reranker described by the ``reranking`` block.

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
        """Build the configured reranker.

        The model itself is only loaded on the first search. The wrappers are
        applied in this order: the scores of each (query, window) pair are
        cached (``cache: true``), then long documents are scored by windows
        (``chunk``).

        Returns:
            A :class:`whoosh_modern.reranking.BaseReranker`, or ``None`` when
            there is no ``reranking`` block.

        Raises:
            ImportError: If libembedding-ng is not installed (install
                ``whoosh-ng[libembedding]``), or the ``redis`` cache backend is
                chosen without the ``redis`` package.
        """
        settings = self._config.reranking
        if settings is None:
            return None
        try:
            importlib.import_module("libembedding")
        except ImportError as exc:
            raise ImportError(
                "The 'reranking' block needs libembedding-ng. "
                "Install with: pip install whoosh-ng[libembedding]"
            ) from exc
        from whoosh_modern.reranking import CachingReranker, ChunkedReranker, LibEmbeddingReranker

        kwargs: dict[str, Any] = {}
        for name in ("batch_size", "max_length", "quantization", "threads", "backend"):
            value = getattr(settings, name)
            if value is not None:
                kwargs[name] = value
        reranker: Any = LibEmbeddingReranker(settings.model, **kwargs)
        if settings.cache:
            backend = CacheEngine(self._config).build()
            if backend is None:  # no cache block: scores are kept in memory
                from whoosh_modern.cache.memory import MemoryCacheBackend

                backend = MemoryCacheBackend()
            cache = self._config.cache
            ttl = cache.ttl if cache is not None else None
            variant = ",".join(f"{key}={value}" for key, value in sorted(kwargs.items()))
            reranker = CachingReranker(
                reranker,
                backend,
                namespace=f"rerank:{settings.model}:{variant}:",
                ttl=ttl,
            )
        if settings.chunk is not None:
            reranker = ChunkedReranker(
                reranker,
                max_words=settings.chunk.max_words,
                overlap=settings.chunk.overlap,
                aggregate=settings.chunk.aggregate,
            )
        return reranker


__all__ = ["RerankingEngine"]
