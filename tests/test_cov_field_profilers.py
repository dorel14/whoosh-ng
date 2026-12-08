"""Field transformation and analyzer step profilers on real schemas/analyzers."""

import pytest

from whoosh import fields
from whoosh.analysis import LowercaseFilter, RegexTokenizer, StopFilter
from whoosh_modern.profiling import AnalyzerStepProfiler, FieldTransformationProfiler


def _schema():
    return fields.Schema(title=fields.TEXT, tag=fields.ID, n=fields.NUMERIC)


def test_transformation_profiler_counts_tokens_per_field():
    p = FieldTransformationProfiler(_schema())
    p.profile_document({"title": "alpha beta gamma", "tag": "x", "n": 5})
    p.profile_document({"title": "delta", "_private": "ignored", "unknown": "ignored"})
    d = p.to_dict()
    assert d["doc_count"] == 2
    assert d["field_counts"]["title:TEXT"] == 4  # 3 + 1 tokens
    assert d["field_counts"]["tag:ID"] == 1
    assert d["field_counts"]["n:NUMERIC"] >= 1
    assert set(d["field_counts"]) == {"title:TEXT", "tag:ID", "n:NUMERIC"}
    assert d["categories"]["index"] > 0
    assert d["total_time"] > 0
    assert d["per_document_avg_ms"] == pytest.approx(d["total_time"] / 2 * 1000)
    assert "title:TEXT" in d["field_timings"]


def test_transformation_profiler_skips_none_and_survives_bad_values():
    p = FieldTransformationProfiler(_schema())
    # None skipped entirely; non-numeric value for NUMERIC raises inside field methods
    p.profile_document({"title": None, "n": "not a number"})
    d = p.to_dict()
    assert d["doc_count"] == 1
    assert "title:TEXT" not in d["field_counts"]
    assert d["field_counts"]["n:NUMERIC"] == 0


def test_transformation_profiler_report():
    empty = FieldTransformationProfiler(_schema())
    assert empty.report() == "No documents profiled."
    assert empty.to_dict()["per_document_avg_ms"] == 0
    empty.profile_document({"title": "hello world"})
    rep = empty.report()
    assert "Documents profiled: 1" in rep
    assert "Overall breakdown:" in rep
    assert "title:TEXT" in rep


def _analyzer():
    return RegexTokenizer() | LowercaseFilter() | StopFilter(stoplist=["the"], minsize=1)


def test_analyzer_step_profiler_counts_tokens_per_step():
    analyzer = _analyzer()
    n_items = len(analyzer.items)
    prof = AnalyzerStepProfiler(analyzer)
    assert len(prof.profile_text("Quick brown fox")) == 3
    assert len(prof.profile_text("end")) == 1
    d = prof.to_dict()
    assert d["text_count"] == 2
    assert d["token_count"] == 4
    assert d["steps"]["RegexTokenizer"]["tokens"] == 4
    assert d["steps"]["LowercaseFilter"]["tokens"] == 4
    assert d["steps"]["StopFilter"]["tokens"] == 4
    assert d["total_time"] > 0
    rep = prof.report()
    assert "Texts analyzed: 2" in rep
    for name in ("RegexTokenizer", "LowercaseFilter", "StopFilter"):
        assert name in rep
    assert len(analyzer.items) == n_items


@pytest.mark.xfail(
    strict=True,
    reason="BUG: _TimedStep materialises tokens with list(); analyzers reuse one Token object, "
    "so profiled output ('fox' repeated) differs from the real analyzer output",
)
def test_analyzer_step_profiler_output_matches_plain_analyzer():
    text = "The Quick brown The fox"
    expected = [t.text for t in _analyzer()(text)]
    got = [t.text for t in AnalyzerStepProfiler(_analyzer()).profile_text(text)]
    assert got == expected == ["quick", "brown", "fox"]
