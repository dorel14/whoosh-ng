"""Tests for ExpansionProfiler."""

from __future__ import annotations

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term
from whoosh_modern.profiling import ExpansionProfiler, ExpansionProfilerReport
from whoosh_modern.query_expansion import (
    BaseExpander,
    DictionaryExpander,
    ExpandedTerm,
    MultiSourceExpander,
    QueryExpander,
)

DOCS = [
    "car engine repair",
    "automobile engine maintenance",
    "car engine oil change",
    "fruit salad recipe",
]


class _Fixed(BaseExpander):
    def expand(self, terms, *, searcher=None, fieldname=None):
        return [ExpandedTerm("salad", 0.2, "custom", None)]


@pytest.fixture
def searcher():
    schema = Schema(id=ID(stored=True), body=TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i, text in enumerate(DOCS):
            w.add_document(id=str(i), body=text)
    with ix.searcher() as s:
        yield s


def _expander() -> QueryExpander:
    return QueryExpander(
        MultiSourceExpander([DictionaryExpander({"car": ["automobile"]}), _Fixed()]), "body"
    )


def test_recall_gain_and_attribution(searcher) -> None:
    report = ExpansionProfiler(_expander(), k=4).profile(searcher, {"car": {"0", "1", "2"}})
    (q,) = report.queries
    assert q.query == "car"
    assert sorted(q.expanded_terms) == ["automobile", "salad"]
    assert (q.recall_before, q.recall_after) == pytest.approx((2 / 3, 1.0))
    assert (q.precision_before, q.precision_after) == pytest.approx((0.5, 0.75))
    assert report.recall_gain == pytest.approx(1 / 3)
    assert report.precision_gain == pytest.approx(0.25)
    assert report.avg_expanded_terms == 2.0
    assert report.source_attribution == {"dictionary": 1, "custom": 1}
    assert q.latency_ms >= 0.0
    assert q.base_latency_ms >= 0.0


def test_query_objects_and_to_dict(searcher) -> None:
    profiler = ExpansionProfiler(QueryExpander(DictionaryExpander({}), "body"), k=2)
    report = profiler.profile(searcher, {Term("body", "car"): ["0"]})
    assert report.recall_gain == 0.0
    data = report.to_dict()
    assert data["k"] == 2
    assert data["query_count"] == 1
    assert data["queries"][0]["expanded_terms"] == []
    assert set(data) >= {"precision_gain", "latency_overhead_ms", "source_attribution"}


def test_empty_report_and_errors(searcher) -> None:
    report = ExpansionProfilerReport(k=5)
    assert (report.precision_gain, report.latency_ms, report.source_attribution) == (0.0, 0.0, {})
    with pytest.raises(ValueError, match="k must"):
        ExpansionProfiler(_expander(), k=0)
    with pytest.raises(ValueError, match="no relevant"):
        ExpansionProfiler(_expander()).profile(searcher, {"car": set()})
