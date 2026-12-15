"""Reranking of long documents by scoring word windows.

Cross-encoders truncate their input (often 512 tokens), so the relevant
passage of a long document may never be seen. :class:`ChunkedReranker`
splits each document into overlapping word windows, scores every window in
one batched call and keeps the best (or the mean) score per document.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from whoosh_modern.reranking.base import BaseReranker


class ChunkedReranker(BaseReranker):
    """Score long documents through overlapping word windows.

    Attributes:
        _reranker: The wrapped reranker.
        _max_words: Words per window.
        _step: Distance in words between two window starts.
        _aggregate: ``"max"`` or ``"mean"`` of the window scores.
    """

    def __init__(
        self,
        reranker: BaseReranker,
        *,
        max_words: int = 256,
        overlap: int = 32,
        aggregate: Literal["max", "mean"] = "max",
    ) -> None:
        """Initialize the chunked reranker.

        Args:
            reranker: The reranker that scores the windows.
            max_words: Words per window. Must be positive.
            overlap: Words shared by two consecutive windows. Must be
                zero or more and lower than ``max_words``.
            aggregate: How window scores combine into a document score.

        Raises:
            ValueError: If a parameter is out of range.
        """
        if max_words <= 0:
            raise ValueError("max_words must be positive")
        if overlap < 0 or overlap >= max_words:
            raise ValueError("overlap must be >= 0 and lower than max_words")
        if aggregate not in ("max", "mean"):
            raise ValueError("aggregate must be 'max' or 'mean'")
        self._reranker = reranker
        self._max_words = max_words
        self._step = max_words - overlap
        self._aggregate = aggregate

    def _split(self, document: str) -> list[str]:
        words = document.split()
        if len(words) <= self._max_words:
            return [document]
        chunks = []
        for start in range(0, len(words), self._step):
            chunks.append(" ".join(words[start : start + self._max_words]))
            if start + self._max_words >= len(words):
                break
        return chunks

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        """Score documents; all windows go to the wrapped reranker in one call.

        Args:
            query: The query text.
            documents: Candidate document texts.

        Returns:
            One score per document, in input order.
        """
        if not documents:
            return []
        chunks: list[str] = []
        owners: list[int] = []
        for i, doc in enumerate(documents):
            for chunk in self._split(doc):
                chunks.append(chunk)
                owners.append(i)
        chunk_scores = self._reranker.score(query, chunks)
        if len(chunk_scores) != len(chunks):
            raise ValueError(
                f"score() returned {len(chunk_scores)} scores for {len(chunks)} documents"
            )
        per_doc: list[list[float]] = [[] for _ in documents]
        for owner, value in zip(owners, chunk_scores, strict=True):
            per_doc[owner].append(float(value))
        if self._aggregate == "max":
            return [max(v) for v in per_doc]
        return [sum(v) / len(v) for v in per_doc]

    def close(self) -> None:
        """Close the wrapped reranker."""
        self._reranker.close()
