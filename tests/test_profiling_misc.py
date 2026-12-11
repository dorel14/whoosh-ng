"""Pipeline reconcilers, synthetic datasets and memory profiler."""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from whoosh_modern.profiling import MemoryProfiler, PipelineReconciler, PipelineReconcilerV2
from whoosh_modern.profiling import memory as memory_mod
from whoosh_modern.profiling.synthetic_datasets import SyntheticDatasetGenerator

# ------------------------------------------------------------------ reconciler


def test_reconciler_add_measurement_rates() -> None:
    r = PipelineReconciler()
    assert r.report() == "No measurements to reconcile."
    r.add_measurement("analyzer", 2.0, tokens=100, docs=10)
    r.add_measurement("zero", 0.0, tokens=5, docs=5)
    m = r.to_dict()["measurements"]
    assert m["analyzer"]["tokens_per_second"] == 50.0
    assert m["analyzer"]["docs_per_second"] == 5.0
    assert m["zero"]["tokens_per_second"] == 0
    assert m["zero"]["docs_per_second"] == 0


def test_reconciler_gap_analysis_and_conclusions() -> None:
    r = PipelineReconciler()
    r.add_measurement("analyzer", 1.0, 100, 10)
    r.add_measurement("simulated", 2.0, 100, 10)
    r.add_measurement("actual", 4.0, 100, 10)
    r.add_measurement("real_benchmark", 5.0, 100, 10)
    rep = r.report()
    assert "Gap Analysis:" in rep
    assert "Gap                :      4.000s (80.0% of real)" in rep
    assert "Simulated vs Actual:" in rep
    assert "Gap                :      2.000s (50.0% of actual)" in rep
    assert "underestimates by 2.000s (50.0%)" in rep
    assert "Analyzer represents 25.0% of actual indexing time" in rep
    assert "Non-analyzer overhead represents 75.0% of actual indexing time" in rep
    # sorted measurement rows
    rows = [ln.split()[0] for ln in rep.splitlines() if ln.startswith(("actual", "analyzer"))]
    assert rows[:2] == ["actual", "analyzer"]


def test_reconciler_simulated_exceeds_actual_and_zero_times() -> None:
    r = PipelineReconciler()
    r.add_measurement("simulated", 3.0)
    r.add_measurement("actual", 2.0)
    assert "matches or exceeds actual measurements" in r.report()

    z = PipelineReconciler()
    z.add_measurement("analyzer", 1.0)
    z.add_measurement("real_benchmark", 0.0)
    z.add_measurement("simulated", 1.0)
    z.add_measurement("actual", 0.0)
    rep = z.report()
    assert "(0.0% of real)" in rep
    assert "Analyzer represents 0.0% of actual" in rep


def test_reconciler_minimal_report_has_no_gap_sections() -> None:
    r = PipelineReconciler()
    r.add_measurement("only", 1.0, 10, 1)
    rep = r.report()
    assert "Gap Analysis:" not in rep
    assert "Simulated vs Actual:" not in rep
    assert "Conclusions:" in rep


def test_reconciler_v2_fully_reconciled() -> None:
    r = PipelineReconcilerV2()
    assert r.report() == "No measurements to reconcile."
    r.add_measurement("analyzer", 4.0)
    r.add_measurement("field_transformation", 2.0)
    r.add_measurement("posting_pool", 2.0)
    r.add_measurement("perdoc_writer", 1.95)
    r.add_measurement("real_benchmark", 10.0)
    d = r.to_dict()
    assert d["real_time"] == 10.0
    assert d["explained_time"] == pytest.approx(9.95)
    assert d["unexplained_time"] == pytest.approx(0.05)
    assert d["explained_pct"] == pytest.approx(99.5)
    assert d["percentages"]["Analyzer"] == pytest.approx(40.0)
    assert d["categories"]["Other"] == pytest.approx(0.05)
    rep = r.report()
    assert "[OK] Pipeline fully reconciled" in rep
    assert "Real benchmark time" in rep


def test_reconciler_v2_unexplained_warning_and_no_real_time() -> None:
    r = PipelineReconcilerV2()
    r.add_measurement("analyzer", 1.0)
    r.add_measurement("real_benchmark", 4.0)
    assert "[WARN] 75.0% of time still unexplained" in r.report()

    n = PipelineReconcilerV2()
    n.add_measurement("analyzer", 1.0, tokens=10, docs=2)
    n.add_measurement("posting_pool", 3.0)
    d = n.to_dict()
    assert d["explained_pct"] == 0.0
    assert d["unexplained_time"] == 0.0
    assert d["percentages"]["PostingPool"] == pytest.approx(75.0)
    rep = n.report()
    assert "Reconciliation:" not in rep
    assert "Total" in rep

    # measured time above the real time: nothing unexplained
    over = PipelineReconcilerV2()
    over.add_measurement("analyzer", 5.0)
    over.add_measurement("real_benchmark", 2.0)
    assert over.to_dict()["unexplained_time"] == 0.0

    zero = PipelineReconcilerV2()
    zero.add_measurement("analyzer", 0.0)
    assert zero.to_dict()["percentages"]["Analyzer"] == 0.0


# ------------------------------------------------------------------- synthetic


def test_synthetic_generators_sizes_and_determinism() -> None:
    gen = SyntheticDatasetGenerator(seed=1)
    a = gen.generate_a(5)
    b = gen.generate_b(3)
    c = gen.generate_c(2)
    dd = gen.generate_d(2)
    assert [len(t.split()) for t in a] == [2] * 5
    assert [len(t.split()) for t in b] == [50] * 3
    assert [len(t.split()) for t in c] == [500] * 2
    assert [len(t.split()) for t in dd] == [1200] * 2
    assert SyntheticDatasetGenerator(seed=1).generate_a(5) == a
    assert SyntheticDatasetGenerator(seed=2).generate_a(5) != a
    assert gen._random_text(0) == ""
    assert gen._random_text(-3) == ""


def test_synthetic_generate_all_and_report() -> None:
    gen = SyntheticDatasetGenerator()
    ds = gen.generate_all(count=2)
    assert list(ds) == ["A", "B", "C", "D"]
    assert all(len(v) == 2 for v in ds.values())
    rep = gen.report(ds)
    assert "Dataset A: 2 texts, avg 2.0 tokens/text" in rep
    assert "Dataset B: 2 texts, avg 50.0 tokens/text" in rep
    assert "Dataset D: 2 texts, avg 1200.0 tokens/text" in rep
    assert "Dataset E: 0 texts, avg 0.0 tokens/text" in gen.report({"E": []})


# ---------------------------------------------------------------------- memory


def test_get_process_memory_uses_psutil_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Proc:
        def __init__(self, pid: int) -> None:
            pass

        def memory_info(self) -> Any:
            return types.SimpleNamespace(rss=64 * 1024 * 1024)

    fake = types.ModuleType("psutil")
    fake.Process = _Proc  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psutil", fake)
    assert memory_mod._get_process_memory_mb() == 64.0


def test_get_process_memory_proc_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setitem(sys.modules, "psutil", None)  # import raises ImportError
    monkeypatch.setattr(memory_mod.sys, "platform", "linux")
    status = tmp_path / "status"
    status.write_text("Name:\tx\nVmRSS:\t   2048 kB\n", encoding="utf-8")
    real_open = open

    def fake_open(path: Any, *a: Any, **kw: Any) -> Any:
        if path == "/proc/self/status":
            return real_open(status, *a, **kw)
        return real_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake_open)
    assert memory_mod._get_process_memory_mb() == 2.0


def test_get_process_memory_returns_zero_when_nothing_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setattr(memory_mod.sys, "platform", "linux")

    def boom(*a: Any, **kw: Any) -> Any:
        raise OSError("no /proc")

    monkeypatch.setattr("builtins.open", boom)
    monkeypatch.setitem(sys.modules, "resource", None)
    assert memory_mod._get_process_memory_mb() == 0.0


def test_get_process_memory_without_psutil_is_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    # Native fallback of the running platform (working set, /proc or getrusage)
    monkeypatch.setitem(sys.modules, "psutil", None)
    value = memory_mod._get_process_memory_mb()
    assert 1 < value < 1024 * 1024


def test_get_process_memory_real_value_is_positive() -> None:
    assert memory_mod._get_process_memory_mb() > 0


def test_memory_profiler_with_scripted_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    values = iter([100.0, 150.0, 120.0, 110.0])
    monkeypatch.setattr(memory_mod, "_get_process_memory_mb", lambda: next(values))
    mp = MemoryProfiler()
    mp.start()
    mp.sample()  # 150: new peak
    mp.sample()  # 120: not a peak
    mp.stop()  # 110
    assert (mp.start_mb, mp.peak_mb, mp.end_mb) == (100.0, 150.0, 110.0)
    assert mp.delta_mb == 10.0
    assert mp.peak_delta_mb == 50.0
    assert mp._samples == [100.0, 150.0, 120.0, 110.0]
    assert mp.to_dict() == {
        "start_mb": 100.0,
        "peak_mb": 150.0,
        "end_mb": 110.0,
        "delta_mb": 10.0,
        "peak_delta_mb": 50.0,
    }
    rep = mp.report()
    assert "Memory Start : 100.0 MB" in rep
    assert "Memory Peak  : 150.0 MB" in rep
    assert "Delta        : +10.0 MB" in rep
    assert "Peak Delta   : +50.0 MB" in rep
