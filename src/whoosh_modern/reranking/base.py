"""Abstract reranker interface.

A reranker rescores a small set of candidate documents against a query
with a more accurate (and more expensive) model than first-stage
retrieval, typically a cross-encoder.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from types import TracebackType
from typing import Self


class BaseReranker(ABC):
    """Base class for rerankers."""

    @abstractmethod
    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        """Score each document against the query.

        Args:
            query: The query text.
            documents: Candidate document texts.

        Returns:
            One relevance score per document, in input order. Higher is
            more relevant.
        """

    def rerank(
        self,
        query: str,
        documents: Sequence[str],
        top_k: int | None = None,
    ) -> list[tuple[int, float]]:
        """Rerank documents by relevance.

        Args:
            query: The query text.
            documents: Candidate document texts.
            top_k: Keep only the ``top_k`` best results. ``None`` keeps all.

        Returns:
            ``(input_index, score)`` pairs sorted by descending score.
            Ties keep input order.
        """
        if not documents:
            return []
        scores = self.score(query, documents)
        if len(scores) != len(documents):
            raise ValueError(
                f"score() returned {len(scores)} scores for {len(documents)} documents"
            )
        ranked = sorted(enumerate(scores), key=lambda pair: pair[1], reverse=True)
        if top_k is not None:
            ranked = ranked[: max(top_k, 0)]
        return ranked

    def close(self) -> None:  # noqa: B027
        """Release resources held by the reranker. No-op by default."""

    def __enter__(self) -> Self:
        """Enter the context manager."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the reranker on exit."""
        self.close()
