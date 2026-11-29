"""Pure ranking-quality metrics with graded relevance (0-3).

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def _dcg(grades: Sequence[int]) -> float:
    """Compute DCG with the standard ``rel / log2(rank + 1)`` gain.

    Args:
        grades: Relevance grades in ranked order.

    Returns:
        The discounted cumulative gain.
    """
    return sum(g / math.log2(i + 2) for i, g in enumerate(grades))


def ndcg_at_k(ranked_ids: Sequence[str], qrels: dict[str, int], k: int) -> float:
    """Compute NDCG@k.

    Args:
        ranked_ids: Document ids in ranked order.
        qrels: Mapping of document id to graded relevance.
        k: Cutoff rank.

    Returns:
        NDCG in [0, 1]; 0.0 when no document is relevant.
    """
    gains = [qrels.get(doc_id, 0) for doc_id in ranked_ids[:k]]
    ideal = sorted((g for g in qrels.values() if g > 0), reverse=True)[:k]
    idcg = _dcg(ideal)
    if idcg == 0:
        return 0.0
    return _dcg(gains) / idcg


def mrr(ranked_ids: Sequence[str], qrels: dict[str, int]) -> float:
    """Compute the reciprocal rank of the first relevant document.

    Args:
        ranked_ids: Document ids in ranked order.
        qrels: Mapping of document id to graded relevance.

    Returns:
        ``1 / rank`` of the first document with grade > 0, else 0.0.
    """
    for rank, doc_id in enumerate(ranked_ids, start=1):
        if qrels.get(doc_id, 0) > 0:
            return 1.0 / rank
    return 0.0


def recall_at_k(ranked_ids: Sequence[str], qrels: dict[str, int], k: int) -> float:
    """Compute Recall@k over documents with grade > 0.

    Args:
        ranked_ids: Document ids in ranked order.
        qrels: Mapping of document id to graded relevance.
        k: Cutoff rank.

    Returns:
        Fraction of relevant documents found in the top k; 0.0 if none exist.
    """
    relevant = {d for d, g in qrels.items() if g > 0}
    if not relevant:
        return 0.0
    return len(relevant.intersection(ranked_ids[:k])) / len(relevant)
