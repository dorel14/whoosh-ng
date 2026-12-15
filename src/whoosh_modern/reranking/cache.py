"""Score cache for rerankers.

``libembedding`` has its own native ``cache_size`` option, but that cache
lives inside one process. :class:`CachingReranker` stores scores in any
:class:`~whoosh_modern.cache.backend.CacheBackend`, so they can be shared
across worker processes (Redis) and expire after a chosen time to live.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any

from whoosh_modern.cache.backend import CacheBackend
from whoosh_modern.reranking.base import BaseReranker


class CachingReranker(BaseReranker):
    """Wrap a reranker and cache the score of each (query, document) pair.

    The key is ``namespace`` + ``sha256(query + "\\0" + document)``. Use a
    namespace that identifies the model, for example ``"rerank:bge-base:"``,
    so scores of different models never mix. Only cache misses reach the
    wrapped reranker, in one single ``score`` call.

    Scores are stored as text (``repr`` of the float), which every backend
    accepts, including Redis.

    Attributes:
        _reranker: The wrapped reranker.
        _backend: Where scores are stored.
        _namespace: Key prefix.
        _ttl: Time to live of stored scores in seconds, or ``None``.
    """

    def __init__(
        self,
        reranker: BaseReranker,
        backend: CacheBackend,
        *,
        namespace: str,
        ttl: float | None = None,
    ) -> None:
        """Initialize the caching reranker.

        Args:
            reranker: The reranker that computes missing scores.
            backend: Cache backend holding the scores.
            namespace: Key prefix, include the model name.
            ttl: Time to live in seconds. ``None`` means no expiry.
        """
        self._reranker = reranker
        self._backend = backend
        self._namespace = namespace
        self._ttl = ttl

    def _key(self, query: str, document: str) -> str:
        digest = hashlib.sha256(f"{query}\0{document}".encode()).hexdigest()
        return f"{self._namespace}{digest}"

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        """Score documents, computing only the ones missing from the cache.

        Args:
            query: The query text.
            documents: Candidate document texts.

        Returns:
            One score per document, in input order.
        """
        if not documents:
            return []
        keys = [self._key(query, d) for d in documents]
        get_many: Any = getattr(self._backend, "get_many", None)
        cached: list[Any] = (
            list(get_many(keys)) if get_many is not None else [self._backend.get(k) for k in keys]
        )
        scores: list[float] = [0.0] * len(documents)
        missing: list[int] = []
        for i, value in enumerate(cached):
            if value is None:
                missing.append(i)
            else:
                scores[i] = float(value)
        if missing:
            fresh = self._reranker.score(query, [documents[i] for i in missing])
            if len(fresh) != len(missing):
                raise ValueError(
                    f"score() returned {len(fresh)} scores for {len(missing)} documents"
                )
            items = {}
            for i, value in zip(missing, fresh, strict=True):
                scores[i] = float(value)
                items[keys[i]] = repr(float(value))
            set_many: Any = getattr(self._backend, "set_many", None)
            if set_many is not None:
                set_many(items, self._ttl)
            else:
                for key, text in items.items():
                    self._backend.set(key, text, self._ttl)
        return scores

    def close(self) -> None:
        """Close the wrapped reranker. The cache backend is left open."""
        self._reranker.close()
