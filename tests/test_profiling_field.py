"""Field-level profilers: analyzer cache/comparator, index, conversion, cost."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh import fields
from whoosh.analysis import LowercaseFilter, RegexTokenizer, StandardAnalyzer
from whoosh_modern.profiling import (
    AnalyzerCache,
    AnalyzerComparator,
    FieldAnalyzerCache,
    FieldConversionProfiler,
    FieldIndexProfiler,
    FieldProfiler,
)
from whoosh_modern.profiling.field.analyzer_comparator import AnalyzerResult

# ---------------------------------------------------------------- AnalyzerCache


def test_analyzer_cache_lru_and_counters() -> None:
    cache = AnalyzerCache(maxsize=2)
    assert cache.get("a") is None
    cache.put("a", ["x"])
    cache.put("b", ["y"])
    assert cache.get("a") == ["x"]  # "a" is now most recent
    cache.put("c", ["z"])  # evicts "b"
    assert cache.get("b") is None
    assert cache.get("c") == ["z"]
    cache.put("a", ["x2"])  # update existing, no eviction
    assert cache.size == 2
    assert cache.maxsize == 2
    assert cache.get("a") == ["x2"]
    assert cache.hits == 3
    assert cache.misses == 2
    assert cache.hit_rate == pytest.approx(0.6)
    d = cache.to_dict()
    assert d == {"size": 2, "maxsize": 2, "hits": 3, "misses": 2, "hit_rate": 0.6}
    rep = cache.report()
    assert "Size: 2/2" in rep
    assert "Hit rate: 60.0%" in rep
    cache.clear()
    assert cache.size == 0
    assert cache.hits == 0
    assert cache.misses == 0
    assert cache.hit_rate == 0.0


def test_analyzer_cache_get_or_compute_calls_once() -> None:
    cache = AnalyzerCache()
    calls: list[int] = []

    def compute() -> list[Any]:
        calls.append(1)
        return ["t"]

    assert cache.get_or_compute("k", compute) == ["t"]
    assert cache.get_or_compute("k", compute) == ["t"]
    assert len(calls) == 1
    assert (cache.hits, cache.misses) == (1, 1)
    # an empty cached list is not None, so it is a hit
    cache.put("e", [])
    assert cache.get_or_compute("e", compute) == []
    assert len(calls) == 1


def test_analyzer_cache_from_profiling() -> None:
    assert AnalyzerCache.from_profiling({}).maxsize == 50000
    analysis = {
        "fields": {
            "country": {"repetition_ratio": 10.0, "unique": 40},
            "city": {"repetition_ratio": 3.0, "unique": 25},
            "id": {"repetition_ratio": 1.0, "unique": 1000},
            "noratio": {"unique": 500},
        }
    }
    assert AnalyzerCache.from_profiling(analysis).maxsize == 65
    assert AnalyzerCache.from_profiling(analysis, maxsize=50).maxsize == 50
    assert AnalyzerCache.from_profiling(analysis, min_repetition_ratio=5.0).maxsize == 40
    # ratio threshold 0.5: every field counts (40 + 25 + 1000 + 500 > default maxsize cap)
    assert AnalyzerCache.from_profiling(analysis, min_repetition_ratio=0.5).maxsize == 1565
    assert (
        AnalyzerCache.from_profiling(analysis, min_repetition_ratio=0.5, maxsize=100).maxsize == 100
    )


def test_field_analyzer_cache() -> None:
    seen: list[str] = []

    def counting(text: str) -> Any:
        seen.append(text)
        return iter(text.lower().split())

    fc = FieldAnalyzerCache(counting, fields=["country"], cache_size=10)
    first = fc.analyze("country", "New York")
    second = fc.analyze("country", "New York")
    assert first == ["new", "york"]
    assert second == ["new", "york"]
    assert seen == ["New York"]
    assert fc.hit_rate == 0.5
    assert fc.cache.size == 1

    # uncached field always recomputes, even for non-str values
    fc.analyze("other", "New York")
    fc.analyze("other", "New York")
    assert len(seen) == 3
    fc.analyze("other", 42)
    assert seen[-1] == "42"
    assert fc.cache.size == 1

    fc.invalidate("country", "New York")
    assert fc.cache.size == 0
    fc.invalidate("country", "never cached")  # no error
    fc.analyze("country", "New York")
    assert len(seen) == 5  # recomputed after invalidation

    rep = fc.report()
    assert "Fields: ['country']" in rep
    assert "Cache size: 1/10" in rep
    fc.clear()
    assert fc.cache.size == 0
    assert fc.cache.hits == 0


# ------------------------------------------------------------ AnalyzerComparator


def test_analyzer_result_properties() -> None:
    r = AnalyzerResult("x", 3)
    assert r.throughput == 0.0
    assert r.avg_tokens_per_text == 0.0
    r.total_time = 2.0
    r.text_count = 4
    r.token_count = 10
    assert r.throughput == 2.0
    assert r.avg_tokens_per_text == 2.5


def test_comparator_extract_texts() -> None:
    comp = AnalyzerComparator()
    docs = [
        {"a": "one", "b": 5, "c": "x" * 600},
        {"a": "two", "b": "three"},
        {"a": "four"},
    ]
    assert comp._extract_texts(docs, 100) == ["one", "two", "three", "four"]
    assert comp._extract_texts(docs, 2) == ["one", "two"]
    assert comp._extract_texts(docs, 3) == ["one", "two", "three"]
    assert comp._extract_texts([], 5) == []


def test_comparator_compare_all_and_report() -> None:
    comp = AnalyzerComparator()
    docs = [{"t": "The quick brown foxes are running"}, {"t": "Dogs barking loudly"}]
    results = comp.compare_all(docs, sizes=[1, 2])
    assert set(results) == {"StandardAnalyzer", "StemmingAnalyzer", "LanguageAnalyzer"}
    for per_size in results.values():
        assert [r.size for r in per_size] == [1, 2]
    std = results["StandardAnalyzer"]
    # StandardAnalyzer drops stopwords: "the", "are"
    assert std[0].text_count == 1
    assert std[0].token_count == 4  # quick brown foxes running
    assert std[1].token_count == 4 + 3
    assert std[1].avg_tokens_per_text == pytest.approx(3.5)
    assert "Tokenizer" in "".join(std[0].steps) or "RegexTokenizer" in std[0].steps

    d = comp.to_dict()
    assert set(d) == set(results)
    assert [e["size"] for e in d["StemmingAnalyzer"]] == [1, 2]
    assert d["StandardAnalyzer"][0]["tokens"] == 4

    rep = comp.report()
    assert "Total benchmarks: 6" in rep
    assert "=== Dataset size: 1 texts ===" in rep
    assert "=== Dataset size: 2 texts ===" in rep
    assert "StemmingAnalyzer - Per-step breakdown:" in rep


def test_comparator_default_sizes_and_empty_report(monkeypatch: pytest.MonkeyPatch) -> None:
    comp = AnalyzerComparator()
    assert "Total benchmarks: 0" in comp.report()
    assert comp.to_dict() == {}
    results = comp.compare_all([{"t": "hello world"}])  # default sizes
    assert all(len(v) == 3 for v in results.values())
    assert all(r.size == 1 for v in results.values() for r in v)


# -------------------------------------------------------------- FieldIndexProfiler


def test_field_index_profiler_decomposes_steps() -> None:
    field = fields.TEXT(analyzer=RegexTokenizer() | LowercaseFilter())
    prof = FieldIndexProfiler(field)
    assert prof.report() == "No tokens indexed."
    assert prof.to_dict()["time_per_token_ms"] == 0
    original_items = list(field.analyzer.items)

    items = prof.profile_index("Alpha")
    assert [i[0] for i in items] == [b"alpha"]
    assert field.analyzer.items == original_items  # restored
    prof.profile_index("Delta")

    d = prof.to_dict()
    assert d["token_count"] == 2
    assert set(d["steps"]) == {"RegexTokenizer", "LowercaseFilter"}
    assert d["steps"]["LowercaseFilter"]["count"] == 2
    assert d["steps"]["RegexTokenizer"]["count"] == 2
    assert d["time_per_token_ms"] == pytest.approx(d["total_time"] / 2 * 1000)
    assert d["allocations_per_token"] == 0
    rep = prof.report()
    assert "Total tokens: 2" in rep
    assert "RegexTokenizer" in rep
    assert "LowercaseFilter" in rep
    assert "Time per token" in rep


def test_field_index_profiler_field_without_analyzer_items() -> None:
    field = fields.ID()  # IDAnalyzer-like: no usable items instrumented
    prof = FieldIndexProfiler(field)
    items = prof.profile_index("abc")
    assert [i[0] for i in items] == [b"abc"]
    assert prof.to_dict()["token_count"] == 1

    class _NoAnalyzer:
        def index(self, value: Any) -> list[Any]:
            return [(b"x", 1, 1.0, b"")]

    p2 = FieldIndexProfiler(_NoAnalyzer())
    assert len(p2.profile_index("v")) == 1
    p2._uninstrument_analyzer()  # not patched: no-op
    p2._instrument_analyzer()
    p2._instrument_analyzer()  # idempotent
    assert p2.to_dict()["steps"] == {}


# ------------------------------------------------------- FieldConversionProfiler


def test_field_conversion_profiler() -> None:
    schema = fields.Schema(title=fields.TEXT, tag=fields.ID, n=fields.NUMERIC)
    prof = FieldConversionProfiler(schema)
    assert prof.report() == "No documents profiled."
    assert prof.to_dict()["per_document_avg_ms"] == 0

    prof.profile_document({"title": "hello there", "tag": "a", "n": 3})
    prof.profile_document(
        {"title": "bye", "_private": "x", "ghost": "not in schema", "tag": None, "n": 4}
    )
    d = prof.to_dict()
    assert d["doc_count"] == 2
    assert d["field_counts"] == {"title:TEXT": 2, "tag:ID": 1, "n:NUMERIC": 2}
    assert set(d["field_timings"]) == set(d["field_counts"])
    assert d["total_time"] == pytest.approx(sum(v["total"] for v in d["field_timings"].values()))
    assert d["per_document_avg_ms"] == pytest.approx(d["total_time"] / 2 * 1000)
    fmts = d["format_timings"]
    assert fmts["Positions"]["count"] == 2  # TEXT
    assert fmts["Existence"]["count"] == 3  # ID (1) + NUMERIC (2)

    rep = prof.report()
    assert "Documents profiled: 2" in rep
    assert "title:TEXT" in rep
    assert "n:NUMERIC" in rep
    assert "Per-format breakdown:" in rep
    assert "Positions" in rep


# ---------------------------------------------------------------- FieldProfiler


def test_field_profiler_steps_tokens_and_report() -> None:
    prof = FieldProfiler()
    assert prof.total_time == 0
    assert prof.total_documents == 0
    assert "Total fields: 0" in prof.report()
    assert prof.to_dict() == {"total_time": 0, "total_documents": 0, "fields": []}

    with prof.step("title"):
        sum(range(1000))
    with prof.step("title"):
        pass
    with prof.step("body"):
        pass
    prof.record_tokens("title", 5)
    prof.record_tokens("title", 2)

    assert prof.field_counts == {"title": 2, "body": 1}
    assert set(prof.field_times) == {"title", "body"}
    assert prof.total_documents == 3
    assert prof.total_time == pytest.approx(sum(prof.field_times.values()))
    d = prof.to_dict()
    by_name = {f["name"]: f for f in d["fields"]}
    assert by_name["title"]["tokens"] == 7
    assert by_name["title"]["documents"] == 2
    assert by_name["body"]["tokens"] == 0
    rep = prof.report()
    assert "docs=2, tokens=7" in rep
    assert "Total fields: 2" in rep


def test_field_profiler_nested_start_stops_previous() -> None:
    prof = FieldProfiler()
    prof._start_field("a")
    prof._start_field("b")  # implicitly stops "a"
    prof._stop_field()
    prof._stop_field()  # nothing active: no-op
    assert prof.field_counts == {"a": 1, "b": 1}


def test_field_profiler_step_stops_on_exception() -> None:
    prof = FieldProfiler()
    with pytest.raises(RuntimeError), prof.step("boom"):
        raise RuntimeError("x")
    assert prof.field_counts == {"boom": 1}


def test_field_analyzer_cache_with_real_analyzer_keeps_distinct_tokens() -> None:
    fc = FieldAnalyzerCache(StandardAnalyzer(), fields=["f"])
    assert [t.text for t in fc.analyze("f", "New York")] == ["new", "york"]


def test_field_index_profiler_returns_all_tokens() -> None:
    field = fields.TEXT(analyzer=RegexTokenizer() | LowercaseFilter())
    items = FieldIndexProfiler(field).profile_index("Alpha Beta Gamma")
    assert [i[0] for i in items] == [b"alpha", b"beta", b"gamma"]
