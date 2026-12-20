"""Smoke test for benchmark/perf_campaign.py and run_perf_campaign.py (loaded by path)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_BENCH = Path(__file__).resolve().parent.parent / "benchmark"


def _load(name: str, monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location(name, _BENCH / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    # Registered only for the duration of the module's tests (dataclasses need it).
    monkeypatch.setitem(sys.modules, name, mod)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def mods():
    with pytest.MonkeyPatch.context() as mp:
        yield _load("perf_campaign", mp), _load("run_perf_campaign", mp)


def test_dataset_is_deterministic(mods) -> None:
    pc, _ = mods
    assert pc.make_docs(20) == pc.make_docs(20)
    qs = pc.make_queries(pc.make_docs(50))
    assert set(qs) == set(pc.QUERY_FAMILIES)
    assert all(len(v) == pc.QUERIES_PER_FAMILY for v in qs.values())


def test_tiny_campaign_and_compare(mods, monkeypatch: pytest.MonkeyPatch) -> None:
    pc, runner = mods
    monkeypatch.setattr(pc, "COMMIT_BATCHES", 2)
    res = pc.run_campaign([60], runs=1, rss_probe=False, log=lambda *_: None)
    entry = res["indexing"]["60"]
    assert entry["single_commit"]["doc_count"] == 60
    assert entry["batched_commits"]["doc_count"] == 60
    assert entry["single_commit"]["docs_per_s"]["median"] > 0
    lat = res["search"]["latency"]
    assert set(lat) == set(pc.QUERY_FAMILIES)
    assert all(v["p95_ms"]["median"] >= v["p50_ms"]["median"] for v in lat.values())
    # Comparing a result with itself yields no mismatch and a Markdown table.
    cmp = runner.compare(res, res)
    assert cmp["mismatches"] == []
    assert "| Measure |" in runner.to_markdown(cmp)
