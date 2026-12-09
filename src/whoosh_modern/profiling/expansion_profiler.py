"""Query expansion profiler.

Measures what a :class:`~whoosh_modern.query_expansion.QueryExpander` does
on a set of judged queries: terms added, precision and recall at ``k``
with and without expansion, latency, and which source added the terms.

    >>> from whoosh_modern.profiling import ExpansionProfiler
    >>> profiler = ExpansionProfiler(expander, k=10)  # doctest: +SKIP
    >>> report = profiler.profile(searcher, {"car": {"1", "4"}})  # doctest: +SKIP
    >>> report.recall_gain  # doctest: +SKIP
    0.5

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from whoosh_modern.query_expansion import QueryExpander

__all__ = ["ExpansionProfiler", "ExpansionProfilerReport", "QueryExpansionProfile"]


def _mean(values: list[float]) -> float:
    """Return the mean of ``values``, or 0.0 when empty.

    Args:
        values: Numbers to average.

    Returns:
        The mean.
    """
    return sum(values) / len(values) if values else 0.0


@dataclass(frozen=True)
class QueryExpansionProfile:
    """Measurements for one query.

    Attributes:
        query: The query, as text.
        expanded_terms: Terms added by the expander.
        precision_before: Precision at ``k`` of the original query.
        precision_after: Precision at ``k`` of the expanded query.
        recall_before: Recall at ``k`` of the original query.
        recall_after: Recall at ``k`` of the expanded query.
        base_latency_ms: Time to run the original query.
        latency_ms: Time to expand and run the expanded query.
        sources: Number of added terms per source.
    """

    query: str
    expanded_terms: list[str]
    precision_before: float
    precision_after: float
    recall_before: float
    recall_after: float
    base_latency_ms: float
    latency_ms: float
    sources: dict[str, int]


@dataclass
class ExpansionProfilerReport:
    """Aggregated measurements over judged queries.

    Gains are absolute differences of the means (expanded minus
    original), so ``0.1`` means ten points of precision or recall.

    Attributes:
        k: Cut-off used for precision and recall.
        queries: One profile per query.
    """

    k: int
    queries: list[QueryExpansionProfile] = field(default_factory=list)

    @property
    def avg_expanded_terms(self) -> float:
        """Mean number of terms added per query."""
        return _mean([float(len(q.expanded_terms)) for q in self.queries])

    @property
    def precision_gain(self) -> float:
        """Mean precision at ``k`` after expansion minus before."""
        return _mean([q.precision_after - q.precision_before for q in self.queries])

    @property
    def recall_gain(self) -> float:
        """Mean recall at ``k`` after expansion minus before."""
        return _mean([q.recall_after - q.recall_before for q in self.queries])

    @property
    def latency_ms(self) -> float:
        """Mean time to expand and run a query."""
        return _mean([q.latency_ms for q in self.queries])

    @property
    def latency_overhead_ms(self) -> float:
        """Mean extra time compared with the original query."""
        return _mean([q.latency_ms - q.base_latency_ms for q in self.queries])

    @property
    def source_attribution(self) -> dict[str, int]:
        """Number of added terms per source, over all queries."""
        total: Counter[str] = Counter()
        for q in self.queries:
            total.update(q.sources)
        return dict(total.most_common())

    def to_dict(self) -> dict[str, Any]:
        """Return the summary as a plain dictionary.

        Returns:
            Aggregated metrics; per-query details are under ``"queries"``.
        """
        return {
            "k": self.k,
            "query_count": len(self.queries),
            "expanded_terms": self.avg_expanded_terms,
            "precision_gain": self.precision_gain,
            "recall_gain": self.recall_gain,
            "latency_ms": self.latency_ms,
            "latency_overhead_ms": self.latency_overhead_ms,
            "source_attribution": self.source_attribution,
            "queries": [vars(q).copy() for q in self.queries],
        }


class ExpansionProfiler:
    """Compare search quality with and without query expansion.

    Args:
        expander: The query expander to measure.
        k: Cut-off for precision and recall.
        id_field: Stored field holding the document ids used in the
            judgments.

    Raises:
        ValueError: If ``k`` is lower than 1.
    """

    def __init__(self, expander: QueryExpander, *, k: int = 10, id_field: str = "id") -> None:
        if k < 1:
            raise ValueError(f"k must be >= 1, got {k}")
        self.expander = expander
        self.k = k
        self.id_field = id_field

    def _top_ids(self, searcher: Any, query: Any) -> tuple[list[Any], float]:
        """Run a query and time it.

        Args:
            searcher: The searcher.
            query: The query object.

        Returns:
            The ids of the top ``k`` hits and the elapsed milliseconds.
        """
        start = time.perf_counter()
        results = searcher.search(query, limit=self.k)
        ids = [hit.fields().get(self.id_field) for hit in results]
        return ids, (time.perf_counter() - start) * 1000.0

    def profile(
        self,
        searcher: Any,
        judgments: Mapping[Any, Collection[str]],
        parser: Any = None,
    ) -> ExpansionProfilerReport:
        """Profile the expander on judged queries.

        Args:
            searcher: Searcher on the index.
            judgments: Maps each query (a query object or a string) to the
                ids of its relevant documents.
            parser: Parser for string queries; defaults to a
                ``QueryParser`` on the expander's field.

        Returns:
            The report.

        Raises:
            ValueError: If a query has no relevant document.
        """
        report = ExpansionProfilerReport(k=self.k)
        for raw_query, relevant_ids in judgments.items():
            relevant = {str(r) for r in relevant_ids}
            if not relevant:
                raise ValueError(f"query {raw_query!r} has no relevant document")
            query = raw_query
            if isinstance(raw_query, str):
                if parser is None:
                    from whoosh.qparser import QueryParser

                    parser = QueryParser(self.expander.fieldname, searcher.schema)
                query = parser.parse(raw_query)

            before, base_ms = self._top_ids(searcher, query)
            start = time.perf_counter()
            expanded, explanation = self.expander.expand_query(query, searcher)
            expand_ms = (time.perf_counter() - start) * 1000.0
            after, search_ms = self._top_ids(searcher, expanded)

            hits_before = sum(1 for i in before if str(i) in relevant)
            hits_after = sum(1 for i in after if str(i) in relevant)
            report.queries.append(
                QueryExpansionProfile(
                    query=str(raw_query),
                    expanded_terms=[t.term for t in explanation.added],
                    precision_before=hits_before / self.k,
                    precision_after=hits_after / self.k,
                    recall_before=hits_before / len(relevant),
                    recall_after=hits_after / len(relevant),
                    base_latency_ms=base_ms,
                    latency_ms=expand_ms + search_ms,
                    sources=dict(Counter(t.source for t in explanation.added)),
                )
            )
        return report
