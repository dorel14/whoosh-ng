"""Measure search relevance against relevance judgments.

Give a search function (query text -> ranked document ids), the queries and
their judgments (which documents are relevant, optionally with a grade), and
:func:`evaluate` returns the usual relevance metrics per query and on
average, with the search latency. :func:`compare` runs several search
functions on the same queries, for example BM25, vector, hybrid and hybrid
with a reranker::

    from whoosh_modern.evaluation import compare, load_qrels

    judgments = load_qrels("qrels.txt")            # TREC format
    queries = {"q1": "docker deploy", "q2": "python packaging"}
    reports = compare(
        {
            "bm25": lambda q: [hit["id"] for hit in searcher.search(parse(q))],
            "hybrid": lambda q: [r.doc_id for r in hybrid.search(q, embed(q))],
        },
        queries,
        judgments,
        k=10,
    )
    print(format_comparison(reports))

Metrics (``k`` cuts the ranking):

* ``precision`` -- relevant documents in the top ``k``, divided by ``k``.
* ``recall`` -- relevant documents in the top ``k``, divided by all the
  relevant documents of the query.
* ``mrr`` -- reciprocal rank of the first relevant document in the top ``k``.
* ``map`` -- average precision over the top ``k`` (divided by
  ``min(k, number of relevant documents)``).
* ``ndcg`` -- normalized discounted cumulative gain with graded relevance:
  gain ``2**grade - 1``, discount ``log2(rank + 1)``.

A document is relevant when its grade is above 0. Queries without any
relevant document are skipped, since no metric is defined for them.
"""

from __future__ import annotations

import math
import statistics
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "METRICS",
    "EvaluationReport",
    "QueryResult",
    "average_precision",
    "compare",
    "evaluate",
    "format_comparison",
    "load_qrels",
    "ndcg_at_k",
    "precision_at_k",
    "recall_at_k",
    "reciprocal_rank",
]

#: Metric names, in report order.
METRICS = ("precision", "recall", "mrr", "map", "ndcg")

Judgment = Mapping[str, float] | Iterable[str]


def _grades(judgment: Judgment) -> dict[str, float]:
    """Return doc id -> grade; a plain collection of ids means grade 1."""
    if isinstance(judgment, Mapping):
        return {str(doc): float(grade) for doc, grade in judgment.items()}
    return {str(doc): 1.0 for doc in judgment}


def _relevant(judgment: Judgment) -> set[str]:
    return {doc for doc, grade in _grades(judgment).items() if grade > 0}


def _check_k(k: int) -> None:
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")


def precision_at_k(ranked: Sequence[str], judgment: Judgment, k: int = 10) -> float:
    """Return the share of the top ``k`` positions holding a relevant document.

    Args:
        ranked: Document ids, best first.
        judgment: Relevant ids, or id -> grade (relevant when above 0).
        k: Cutoff.

    Returns:
        Relevant documents in ``ranked[:k]`` divided by ``k``.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    relevant = _relevant(judgment)
    return sum(1 for doc in _unique(ranked)[:k] if doc in relevant) / k


def recall_at_k(ranked: Sequence[str], judgment: Judgment, k: int = 10) -> float:
    """Return the share of the relevant documents found in the top ``k``.

    Args:
        ranked: Document ids, best first.
        judgment: Relevant ids, or id -> grade (relevant when above 0).
        k: Cutoff.

    Returns:
        A value in ``[0, 1]``; 0.0 when nothing is relevant.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    relevant = _relevant(judgment)
    if not relevant:
        return 0.0
    return sum(1 for doc in _unique(ranked)[:k] if doc in relevant) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], judgment: Judgment, k: int = 10) -> float:
    """Return ``1 / rank`` of the first relevant document in the top ``k``.

    Args:
        ranked: Document ids, best first.
        judgment: Relevant ids, or id -> grade (relevant when above 0).
        k: Cutoff.

    Returns:
        The reciprocal rank (rank counted from 1), or 0.0 if none is found.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    relevant = _relevant(judgment)
    for rank, doc in enumerate(_unique(ranked)[:k], start=1):
        if doc in relevant:
            return 1.0 / rank
    return 0.0


def average_precision(ranked: Sequence[str], judgment: Judgment, k: int = 10) -> float:
    """Return the average precision of the top ``k``.

    Args:
        ranked: Document ids, best first.
        judgment: Relevant ids, or id -> grade (relevant when above 0).
        k: Cutoff.

    Returns:
        The sum of the precisions at each relevant rank, divided by
        ``min(k, number of relevant documents)``; 0.0 when nothing is
        relevant.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    relevant = _relevant(judgment)
    if not relevant:
        return 0.0
    found = 0
    total = 0.0
    for rank, doc in enumerate(_unique(ranked)[:k], start=1):
        if doc in relevant:
            found += 1
            total += found / rank
    return total / min(k, len(relevant))


def ndcg_at_k(ranked: Sequence[str], judgment: Judgment, k: int = 10) -> float:
    """Return the normalized discounted cumulative gain of the top ``k``.

    Args:
        ranked: Document ids, best first.
        judgment: Relevant ids (grade 1), or id -> grade.
        k: Cutoff.

    Returns:
        DCG of ``ranked[:k]`` divided by the DCG of the ideal ranking, with
        gain ``2**grade - 1`` and discount ``log2(rank + 1)``; 0.0 when
        nothing is relevant.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    grades = _grades(judgment)
    ideal = sorted((g for g in grades.values() if g > 0), reverse=True)[:k]
    ideal_dcg = _dcg(ideal)
    if ideal_dcg == 0:
        return 0.0
    actual = [max(grades.get(doc, 0.0), 0.0) for doc in _unique(ranked)[:k]]
    return _dcg(actual) / ideal_dcg


def _dcg(grades: Sequence[float]) -> float:
    return sum((2.0**grade - 1.0) / math.log2(rank + 1) for rank, grade in enumerate(grades, 1))


def _unique(ranked: Sequence[str]) -> list[str]:
    """Return the ids in order, as text, without repeats (a repeat earns nothing)."""
    return list(dict.fromkeys(str(doc) for doc in ranked))


_METRIC_FUNCS: dict[str, Callable[[Sequence[str], Judgment, int], float]] = {
    "precision": precision_at_k,
    "recall": recall_at_k,
    "mrr": reciprocal_rank,
    "map": average_precision,
    "ndcg": ndcg_at_k,
}


@dataclass
class QueryResult:
    """Metrics of one query.

    Attributes:
        query_id: The query's identifier.
        ranked: Document ids the search returned, best first.
        metrics: Metric name -> value.
        latency_ms: Time the search function took, in milliseconds.
    """

    query_id: str
    ranked: list[str]
    metrics: dict[str, float]
    latency_ms: float


@dataclass
class EvaluationReport:
    """Relevance metrics of one search function over a set of queries.

    Attributes:
        k: The cutoff used.
        queries: Per-query results, in query order.
        skipped: Ids of the queries without any relevant document.
    """

    k: int
    queries: list[QueryResult] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def means(self) -> dict[str, float]:
        """dict: Metric name -> mean over the evaluated queries (0.0 if none)."""
        return {
            name: statistics.fmean(q.metrics[name] for q in self.queries) if self.queries else 0.0
            for name in METRICS
        }

    @property
    def latency(self) -> dict[str, float]:
        """dict: ``mean``, ``p50``, ``p95`` and ``max`` latency in milliseconds."""
        values = sorted(q.latency_ms for q in self.queries)
        if not values:
            return {"mean": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0}
        return {
            "mean": statistics.fmean(values),
            "p50": _percentile(values, 0.50),
            "p95": _percentile(values, 0.95),
            "max": values[-1],
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the report as plain data (for JSON).

        Returns:
            A dict with ``k``, ``means``, ``latency``, ``skipped`` and the
            per-query ``queries``.
        """
        return {
            "k": self.k,
            "means": self.means,
            "latency": self.latency,
            "skipped": list(self.skipped),
            "queries": [
                {
                    "query_id": q.query_id,
                    "ranked": list(q.ranked),
                    "metrics": dict(q.metrics),
                    "latency_ms": q.latency_ms,
                }
                for q in self.queries
            ],
        }

    def __str__(self) -> str:
        """Render the mean metrics and latency on one line each."""
        means = ", ".join(f"{name}@{self.k}={value:.3f}" for name, value in self.means.items())
        lat = self.latency
        return (
            f"{len(self.queries)} queries ({len(self.skipped)} skipped): {means}\n"
            f"latency ms: mean={lat['mean']:.2f}, p95={lat['p95']:.2f}"
        )


def _percentile(values: Sequence[float], p: float) -> float:
    """Return the ``p`` quantile of sorted ``values`` (linear interpolation)."""
    pos = (len(values) - 1) * p
    low = math.floor(pos)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (pos - low)


def evaluate(
    search: Callable[[str], Iterable[Any]],
    queries: Mapping[str, str],
    judgments: Mapping[str, Judgment],
    *,
    k: int = 10,
) -> EvaluationReport:
    """Run ``search`` on every judged query and measure its relevance.

    Args:
        search: Query text -> document ids, best first. Ids are compared as
            text.
        queries: Query id -> query text.
        judgments: Query id -> relevant ids, or id -> grade.
        k: Cutoff for every metric.

    Returns:
        An :class:`EvaluationReport`. Queries without judgments or without
        a relevant document are listed in ``skipped``.

    Raises:
        ValueError: If ``k`` is below 1.
    """
    _check_k(k)
    report = EvaluationReport(k=k)
    for query_id, text in queries.items():
        raw = judgments.get(query_id)
        # Normalized once: a judgment given as an iterator is read only once.
        judgment = _grades(raw) if raw is not None else {}
        if not _relevant(judgment):
            report.skipped.append(query_id)
            continue
        start = time.perf_counter()
        ranked = [str(doc) for doc in search(text)]
        latency_ms = (time.perf_counter() - start) * 1000.0
        metrics = {name: _METRIC_FUNCS[name](ranked, judgment, k) for name in METRICS}
        report.queries.append(QueryResult(query_id, ranked, metrics, latency_ms))
    return report


def compare(
    systems: Mapping[str, Callable[[str], Iterable[Any]]],
    queries: Mapping[str, str],
    judgments: Mapping[str, Judgment],
    *,
    k: int = 10,
) -> dict[str, EvaluationReport]:
    """Evaluate several search functions on the same queries.

    Args:
        systems: Name -> search function (see :func:`evaluate`).
        queries: Query id -> query text.
        judgments: Query id -> relevant ids, or id -> grade.
        k: Cutoff for every metric.

    Returns:
        Name -> :class:`EvaluationReport`, in ``systems`` order.
    """
    return {name: evaluate(search, queries, judgments, k=k) for name, search in systems.items()}


def format_comparison(reports: Mapping[str, EvaluationReport]) -> str:
    """Render reports as a text table: one row per system, one column per metric.

    Args:
        reports: Name -> report, as returned by :func:`compare`.

    Returns:
        The table, with the mean metrics and the mean and p95 latency.
    """
    k = next(iter(reports.values())).k if reports else 10
    width = max([len("system"), *(len(name) for name in reports)])
    columns = [f"{name}@{k}" for name in METRICS] + ["ms mean", "ms p95"]
    lines = [f"{'system':<{width}} " + " ".join(f"{c:>12}" for c in columns)]
    for name, report in reports.items():
        values = [*report.means.values(), report.latency["mean"], report.latency["p95"]]
        lines.append(f"{name:<{width}} " + " ".join(f"{v:>12.3f}" for v in values))
    return "\n".join(lines)


#: Last-column names of a BEIR qrels header line (``query-id corpus-id score``).
_HEADER_GRADES = frozenset({"score", "grade", "relevance", "label"})


def _is_header(parts: list[str]) -> bool:
    """Return whether a 3-column line is a BEIR header (its grade is a column name)."""
    return len(parts) == 3 and parts[2].lower() in _HEADER_GRADES


def load_qrels(path: str | Path) -> dict[str, dict[str, float]]:
    """Read relevance judgments in TREC or BEIR qrels format.

    Each line is ``query_id iteration doc_id grade`` (TREC, the iteration
    column is ignored) or ``query_id doc_id grade`` (BEIR, whose first line
    is usually a ``query-id corpus-id score`` header: the first line is skipped
    when its last column is a column name such as ``score``). Blank lines and
    lines starting with ``#`` are skipped.

    Args:
        path: The qrels file.

    Returns:
        Query id -> doc id -> grade.

    Raises:
        ValueError: If a line has neither three nor four columns or its grade
            is not a number.
    """
    judgments: dict[str, dict[str, float]] = {}
    first = True
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            parts = text.split()
            if len(parts) not in (3, 4):
                raise ValueError(f"{path}:{number}: expected 3 or 4 columns, got {len(parts)}")
            query_id, doc_id, grade = (parts[0], parts[-2], parts[-1])
            if first:
                first = False
                if _is_header(parts):  # only the first data line may be a header
                    continue
            try:
                judgments.setdefault(query_id, {})[doc_id] = float(grade)
            except ValueError:
                raise ValueError(f"{path}:{number}: grade {grade!r} is not a number") from None
    return judgments
