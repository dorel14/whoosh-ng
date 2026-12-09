"""Behaviour tests for whoosh_modern.profiling core/metrics/memory/cache tools."""

import time

import pytest

from whoosh import fields, index
from whoosh_modern.profiling import (
    AutoCacheAdvisor,
    BatchMemoryProfiler,
    BatchSizeOptimizer,
    CacheAnalyzer,
    IndexProfiler,
    IndexQualityAnalyzer,
    MemoryProfiler,
    MetricsCollector,
)
from whoosh_modern.profiling.core import StepTimer

# ---- StepTimer / IndexProfiler ------------------------------------------------


def test_step_timer_accumulates_and_resets():
    t = StepTimer("x")
    assert t.stop() == 0.0  # stop without start is a no-op
    with t:
        time.sleep(0.01)
    with t:
        pass
    assert t.count == 2
    assert t.elapsed >= 0.009
    t.start()
    t.start()  # second start must not reset the origin
    t.reset()
    assert (t.elapsed, t.count) == (0.0, 0)


def test_profiler_steps_totals_and_dict():
    with IndexProfiler() as p:
        with p.step("read"):
            time.sleep(0.01)
        with p.step("write"):
            pass
        with p.step("read"):  # re-entering an existing step reuses its timer
            pass
        p.add_documents(10)
        p.add_documents(5)
    assert p.documents_indexed == 15
    d = p.to_dict()
    assert list(d["steps"]) == ["read", "write"]
    assert d["steps"]["read"]["count"] == 2
    assert d["steps"]["write"]["count"] == 1
    assert d["documents_indexed"] == 15
    assert d["total_time"] > 0
    assert p.docs_per_second > 0
    rep = p.report()
    assert "Documents Indexed : 15" in rep
    assert "read" in rep
    assert "Throughput" in rep


def test_profiler_new_step_stops_previous_and_exit_stops_active():
    p = IndexProfiler()
    with p:
        p.step("a")
        time.sleep(0.005)
        p.step("b")  # stops "a"
        time.sleep(0.005)
    d = p.to_dict()["steps"]
    assert d["a"]["count"] == 1
    assert d["b"]["count"] == 1


def test_profiler_before_enter_is_zero():
    p = IndexProfiler()
    assert p.total_time == 0.0
    assert p.docs_per_second == 0.0
    assert "Throughput" in p.report()


# ---- MetricsCollector ---------------------------------------------------------


def test_metrics_collector_records_only_inside_step():
    m = MetricsCollector()
    m.record_documents(5)  # ignored: no active step
    step = m.start_step("parse")
    m.record_documents(3)
    m.record_tokens(10)
    m.record_bytes(100)
    m.record_memory(1.0, 3.0, 2.0)
    m.record_extra("k", "v")
    assert m.stop_step() is step
    assert m.stop_step() is None
    m.record_tokens(99)  # ignored again
    again = m.start_step("parse")
    assert again is step  # same name reuses the accumulator
    m.record_documents(2)
    d = m.to_dict()["parse"]
    assert d["documents_processed"] == 5
    assert d["tokens_generated"] == 10
    assert d["bytes_written"] == 100
    assert (d["memory_start_mb"], d["memory_peak_mb"], d["memory_end_mb"]) == (1.0, 3.0, 2.0)
    assert d["extra"] == {"k": "v"}
    rep = m.get_report()
    assert "--- parse ---" in rep
    assert "k : v" in rep
    assert "Documents      : 5" in rep


# ---- MemoryProfiler -----------------------------------------------------------


def test_memory_profiler_with_stubbed_reader(monkeypatch):
    readings = iter([100.0, 150.0, 120.0, 110.0])
    monkeypatch.setattr(
        "whoosh_modern.profiling.memory._get_process_memory_mb", lambda: next(readings)
    )
    mp = MemoryProfiler()
    mp.start()
    mp.sample()  # 150 -> new peak
    mp.sample()  # 120 -> below peak
    mp.stop()  # 110
    assert (mp.start_mb, mp.peak_mb, mp.end_mb) == (100.0, 150.0, 110.0)
    assert mp.delta_mb == 10.0
    assert mp.peak_delta_mb == 50.0
    rep = mp.report()
    assert "Delta        : +10.0 MB" in rep
    d = mp.to_dict()
    assert d["peak_mb"] == 150.0
    assert d["start_mb"] == 100.0


def test_process_memory_reader_returns_nonnegative_float():
    from whoosh_modern.profiling.memory import _get_process_memory_mb

    v = _get_process_memory_mb()
    assert isinstance(v, float)
    assert v >= 0.0


# ---- CacheAnalyzer ------------------------------------------------------------


def test_cache_analyzer_ratios_and_savings():
    ca = CacheAnalyzer()
    for i in range(10):
        ca.record_document({"color": "red" if i < 8 else f"c{i}", "id": i})
    assert sorted(ca.fields) == ["color", "id"]
    assert ca.total_count("color") == 10
    assert ca.unique_count("color") == 3
    assert ca.repetition_ratio("color") == pytest.approx(10 / 3)
    assert ca.repetition_ratio("id") == 1.0
    assert ca.repetition_ratio("missing") == 0.0
    assert ca.cache_savings("color", cache_size=1) == pytest.approx(80.0)
    assert ca.cache_savings("color") == pytest.approx(100.0)
    assert ca.cache_savings("missing") == 0.0
    assert ca.total_values == 20
    assert ca.total_unique_values == 13
    d = ca.to_dict()
    assert d["fields"]["color"]["unique"] == 3
    assert d["fields"]["color"]["repetition_ratio"] == 3.33
    assert "color" in ca.report()
    assert "Total values: 20" in ca.report()


def test_cache_analyzer_field_filter_and_none_values():
    ca = CacheAnalyzer(fields=["a"])
    ca.record_document({"a": None, "b": 1})
    ca.record_document({"b": 2})  # missing 'a' counts as ""
    ca.record_value("z", 5)
    assert sorted(ca.fields) == ["a", "z"]
    assert ca.unique_count("a") == 1
    assert ca.total_count("a") == 2


# ---- BatchSizeOptimizer -------------------------------------------------------


class _Writer:
    def __init__(self):
        self.batches = []

    def add_batch(self, batch):
        self.batches.append(list(batch))


class _Source:
    def stream_batches(self, batch_size=1000):
        for i in range(0, 100, batch_size):
            yield [{"id": j} for j in range(i, min(i + batch_size, 100))]


def test_batch_size_optimizer_runs_and_picks_best():
    w = _Writer()
    opt = BatchSizeOptimizer(w, _Source())
    assert opt.to_dict() == {"results": [], "optimal_batch_size": None}
    results = opt.benchmark(batch_sizes=[10, 50], docs_per_size=30)
    assert [r["batch_size"] for r in results] == [10, 50]
    assert results[0]["docs_indexed"] == 30  # stops once docs_per_size reached
    assert results[1]["docs_indexed"] == 50  # first batch already exceeds the target
    assert opt.to_dict()["optimal_batch_size"] in (10, 50)
    assert "Optimal batch size" in opt.report()
    assert len(w.batches) == 3 + 1


# ---- AutoCacheAdvisor ---------------------------------------------------------


def test_auto_cache_advisor_recommends_repetitive_fields():
    schema = fields.Schema(cat=fields.ID, uid=fields.ID, body=fields.TEXT)
    docs = [{"cat": "a" if i % 2 else "b", "uid": f"u{i}", "body": f"t{i}"} for i in range(20)]
    adv = AutoCacheAdvisor(min_repetition_ratio=2.0)
    rec = adv.advise(schema, docs)
    assert rec["recommended_fields"] == ["cat"]
    assert rec["fields"]["cat"] == {"total": 20, "unique": 2, "repetition_ratio": 10.0}
    assert rec["fields"]["uid"]["repetition_ratio"] == 1.0
    assert rec["cache_config"] == {"fields": ["cat"], "cache_size": 4}
    text = adv.text_report(rec)
    assert "Recommended fields: cat" in text


def test_auto_cache_advisor_sample_size_and_missing_fields():
    schema = fields.Schema(cat=fields.ID, other=fields.ID)
    docs = [{"cat": "x"}] * 10
    rec = AutoCacheAdvisor(sample_size=4).advise(schema, docs)
    assert rec["fields"]["cat"]["total"] == 4
    assert rec["fields"]["other"] == {"total": 0, "unique": 0, "repetition_ratio": 0.0}


def test_auto_cache_advisor_from_source():
    class Src:
        def iter_documents(self):
            for _ in range(6):
                yield {"cat": "k"}

        def discover_schema(self):
            return fields.Schema(cat=fields.ID)

    rec = AutoCacheAdvisor().advise_from_source(Src())
    assert rec["recommended_fields"] == ["cat"]


# ---- BatchMemoryProfiler ------------------------------------------------------


def test_batch_memory_profiler_measures_allocation():
    bmp = BatchMemoryProfiler()
    assert "not enough data" in bmp.report()
    with bmp.measure():
        data = [bytes(1000) for _ in range(2000)]
        assert data
    bmp.set_batch_metrics(batch_size=250, terms=1, postings=2, blocks=3)
    d = bmp.to_dict()
    assert d["snapshots"] == 2
    assert d["peak_mb"] > 1.0
    assert (d["terms"], d["postings"], d["blocks"]) == (1, 2, 3)
    rep = bmp.report()
    assert "Batch size      : 250" in rep
    assert "12,000" in rep


# ---- IndexQualityAnalyzer -----------------------------------------------------


def test_index_quality_analyzer_on_real_index(tmp_path):
    schema = fields.Schema(body=fields.TEXT)
    ix = index.create_in(str(tmp_path), schema)
    w = ix.writer()
    for i in range(12):
        w.add_document(body=f"common word{i}")
    w.commit()
    ix.close()
    qa = IndexQualityAnalyzer(str(tmp_path))
    m = qa.analyze()
    assert m["total_docs"] == 12
    assert m["total_terms"] == 13  # "common" + 12 unique words
    assert m["singletons"] == 12
    assert m["medium_frequency"] == 1  # "common": df=12
    assert m["max_postings_per_term"] == 12
    assert m["total_postings"] == 24
    assert m["size_mb"] > 0
    rep = qa.report()
    assert "Total documents: 12" in rep
    assert "Singletons" in rep
