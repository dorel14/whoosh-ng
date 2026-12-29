"""Sparse encoders turning text into ``{term: weight}`` vectors.

:class:`LibEmbeddingSparseEncoder` wraps ``libembedding.SparseTextEmbedding``
(SPLADE++, BGE-M3 sparse, ...). Any object with an ``encode(texts)``
method returning sparse vectors satisfies :class:`SparseEncoder`.

Example:
    >>> from whoosh_modern.sparse import LibEmbeddingSparseEncoder
    >>> encoder = LibEmbeddingSparseEncoder(top_terms=128)  # doctest: +SKIP
    >>> encoder.encode(["sparse retrieval"])[0]  # doctest: +SKIP
    {'2003': 0.41, ...}
    >>> encoder.encode_query(["sparse retrieval"])[0]  # doctest: +SKIP
    {'2003': 0.41, ...}
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from whoosh_modern.sparse.field import EncodedSparse, to_sparse_dict

__all__ = ["LibEmbeddingSparseEncoder", "SparseEncoder"]


@runtime_checkable
class SparseEncoder(Protocol):
    """Protocol for objects encoding texts into sparse vectors."""

    def encode(self, texts: Sequence[str]) -> list[dict[str, float]]:
        """Encode texts.

        Args:
            texts: Texts to encode.

        Returns:
            One ``{term: weight}`` mapping per text.
        """
        ...


class LibEmbeddingSparseEncoder:
    """Sparse encoder backed by ``libembedding.SparseTextEmbedding``.

    Terms are the model's vocabulary indices as decimal strings, so index
    and query texts with the same model. The model loads on first use.

    Args:
        model_name: libembedding sparse model, for example
            ``"prithivida/Splade_PP_en_v1"`` or ``"BAAI/bge-m3"``.
        top_terms: Keep only the heaviest terms per text (``None`` keeps
            all of them).
        min_weight: Drop terms lighter than this weight.
        prune_ratio: In documents, drop terms lighter than this fraction of the
            heaviest one (``None`` keeps them). ``0.1`` halves the index of the
            OpenSearch models. Queries are not pruned.
        model_id: Identifier carried by the encoded vectors, compared with a
            :class:`~whoosh_modern.sparse.SPARSE` field's ``model``. Defaults
            to ``model_name``; set it when loading your own model file.
        **model_kwargs: Passed to ``SparseTextEmbedding`` (``provider``,
            ``cache_dir``, ``threads``, ``batch_size``, ...).
    """

    def __init__(
        self,
        model_name: str = "prithivida/Splade_PP_en_v1",
        *,
        top_terms: int | None = None,
        min_weight: float = 0.0,
        prune_ratio: float | None = None,
        model_id: str | None = None,
        **model_kwargs: Any,
    ) -> None:
        self.model_name = model_name
        self.model_id = model_id or model_name
        self.top_terms = top_terms
        self.min_weight = min_weight
        self.prune_ratio = prune_ratio
        self._model_kwargs = model_kwargs
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        """Load the model on first use.

        Returns:
            The ``SparseTextEmbedding`` instance.

        Raises:
            ImportError: If ``libembedding-ng`` is not installed.
        """
        model = self._model
        if model is not None:
            return model
        with self._lock:
            if self._model is None:
                try:
                    from libembedding import SparseTextEmbedding
                except ImportError as exc:  # pragma: no cover - depends on the environment
                    raise ImportError(
                        "LibEmbeddingSparseEncoder needs libembedding-ng: "
                        "pip install 'whoosh-ng[libembedding]'"
                    ) from exc
                self._model = SparseTextEmbedding(
                    self.model_name,
                    top_terms=self.top_terms or 0,
                    min_weight=self.min_weight,
                    **self._model_kwargs,
                )
            return self._model

    def encode(self, texts: Sequence[str]) -> list[dict[str, float]]:
        """Encode documents into sparse vectors; use :meth:`encode_query` for queries.

        Args:
            texts: Texts to encode.

        Returns:
            One ``{term: weight}`` mapping per text, carrying ``model_id``.
        """
        if not texts:
            return []
        options = {} if self.prune_ratio is None else {"prune_ratio": self.prune_ratio}
        return self._tag(self._get_model().embed(list(texts), **options))

    def encode_query(self, texts: Sequence[str]) -> list[dict[str, float]]:
        """Encode search queries into sparse vectors.

        An asymmetric model (``opensearch-neural-sparse-encoding-*``) weights
        the query's tokens by their IDF without running. With any other model
        this is :meth:`encode`, without ``prune_ratio``.

        Args:
            texts: Queries to encode.

        Returns:
            One ``{term: weight}`` mapping per query, carrying ``model_id``.

        Raises:
            RuntimeError: If the installed libembedding-ng is older than 2.5.
        """
        if not texts:
            return []
        model = self._get_model()
        if not hasattr(model, "query_embed"):
            raise RuntimeError(
                "encode_query() needs libembedding-ng 2.5 or later: "
                "pip install -U 'whoosh-ng[libembedding]'"
            )
        return self._tag(model.query_embed(list(texts)))

    def _tag(self, embeddings: Sequence[Any]) -> list[dict[str, float]]:
        """Convert model outputs to mappings carrying ``model_id``."""
        return [EncodedSparse(to_sparse_dict(e, self.top_terms), self.model_id) for e in embeddings]

    def close(self) -> None:
        """Release the model."""
        with self._lock:
            if self._model is not None:
                self._model.close()
                self._model = None
