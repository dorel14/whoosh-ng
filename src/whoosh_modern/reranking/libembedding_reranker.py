"""Reranker backed by ``libembedding.Reranker``.

``libembedding-ng`` (import name ``libembedding``) is an optional dependency
imported lazily on first use.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from whoosh_modern.reranking.base import BaseReranker


class LibEmbeddingReranker(BaseReranker):
    """Cross-encoder reranker using libembedding-ng (CPU, no PyTorch).

    The model is created lazily on the first call to :meth:`score`.

    Attributes:
        _model_name: Model identifier passed to ``libembedding.Reranker``.
        _kwargs: Extra keyword arguments forwarded to ``libembedding.Reranker``.
        _model: The underlying model, or ``None`` until loaded.
    """

    def __init__(self, model_name: str = "BAAI/bge-reranker-base", **kwargs: Any) -> None:
        """Initialize the reranker.

        Args:
            model_name: libembedding-ng reranker model name.
            **kwargs: Forwarded to ``libembedding.Reranker`` (provider,
                cache_dir, max_length, threads, batch_size, ...).
        """
        self._model_name = model_name
        self._kwargs = kwargs
        self._model: Any = None

    def _load_model(self) -> Any:
        """Create the libembedding model on first use."""
        if self._model is None:
            try:
                import libembedding
            except ImportError as exc:
                raise ImportError(
                    "LibEmbeddingReranker requires libembedding-ng. "
                    "Install with: pip install whoosh-ng[libembedding]"
                ) from exc
            self._model = libembedding.Reranker(self._model_name, **self._kwargs)
        return self._model

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        """Score documents; results are returned in input order.

        Args:
            query: The query text.
            documents: Candidate document texts.

        Returns:
            One score per document, in input order.
        """
        if not documents:
            return []
        model = self._load_model()
        results = model.rerank(query, list(documents))
        scores = [0.0] * len(documents)
        for item in results:
            scores[item.index] = float(item.score)
        return scores

    def close(self) -> None:
        """Close the underlying model if it was loaded."""
        model, self._model = self._model, None
        close = getattr(model, "close", None)
        if callable(close):
            close()
