"""Tests for scripts/bench_compare.py (loaded by path)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "bench_compare.py"
_spec = importlib.util.spec_from_file_location("bench_compare", _PATH)
assert _spec is not None
assert _spec.loader is not None
bc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bc)


def _write(path: Path, medians: dict[str, float]) -> Path:
    data = {"benchmarks": [{"fullname": k, "stats": {"median": v}} for k, v in medians.items()]}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_medians(tmp_path):
    p = _write(tmp_path / "a.json", {"x": 0.5})
    assert bc.load_medians(p) == {"x": 0.5}


def test_compare_statuses():
    rows = bc.compare({"a": 1.0, "b": 1.0, "c": 1.0}, {"a": 1.2, "b": 1.3, "d": 1.0}, 0.25)
    status = {r["name"]: r["status"] for r in rows}
    assert status == {"a": "ok", "b": "REGRESSION", "c": "removed", "d": "new"}


def test_improvement_is_ok():
    (row,) = bc.compare({"a": 1.0}, {"a": 0.5}, 0.25)
    assert row["status"] == "ok"
    assert row["change"] == pytest.approx(-0.5)


def test_markdown_contains_rows():
    md = bc.render_markdown(bc.compare({"a": 1.0}, {"a": 2.0}, 0.25), 0.25)
    assert "| a |" in md
    assert "REGRESSION" in md
    assert "+100.0%" in md


def test_main_exit_codes_and_summary(tmp_path, monkeypatch):
    base = _write(tmp_path / "base.json", {"a": 1.0})
    ok = _write(tmp_path / "ok.json", {"a": 1.1})
    bad = _write(tmp_path / "bad.json", {"a": 2.0})
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.delenv("BENCH_MAX_REGRESSION", raising=False)
    assert bc.main(["x", str(base), str(ok)]) == 0
    assert bc.main(["x", str(base), str(bad)]) == 1
    assert "Performance comparison" in summary.read_text(encoding="utf-8")
    monkeypatch.setenv("BENCH_MAX_REGRESSION", "1.5")
    assert bc.main(["x", str(base), str(bad)]) == 0


def test_main_usage():
    assert bc.main(["x"]) == 2
