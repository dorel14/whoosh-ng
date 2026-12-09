"""Tests for the review input builder of ``.github/scripts/gemini_review.py``.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "gemini_review.py"
_spec = importlib.util.spec_from_file_location("gemini_review", _PATH)
assert _spec is not None
assert _spec.loader is not None
gr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gr)


def test_skips_generated_files() -> None:
    """Lockfiles, llms context, changelog and fixtures are never reviewed."""
    for path in ("uv.lock", "llms-full.txt", "CHANGELOG.md", "tests/fixtures/indexes/a.seg"):
        assert gr.is_skipped(path), path
    assert not gr.is_skipped("src/whoosh/index.py")


def test_budget_priority_and_omissions() -> None:
    """Source comes first; binary, generated and over-budget files are listed."""
    files = [
        {"filename": "website/docs/x.md", "patch": "d" * 50},
        {"filename": "tests/test_a.py", "patch": "t" * 50},
        {"filename": "src/a.py", "patch": "s" * 50},
        {"filename": "uv.lock", "patch": "l" * 50},
        {"filename": "img.bin"},
    ]
    text, reviewed, omitted = gr.build_review_input(files, max_chars=160)
    assert reviewed == ["src/a.py", "tests/test_a.py"]
    assert text.startswith("--- src/a.py")
    assert "uv.lock (generated)" in omitted
    assert "img.bin (binary or too large for the API)" in omitted
    assert "website/docs/x.md (review budget exceeded)" in omitted


class _ApiError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"HTTP {code}")
        self.code = code


def test_with_retries_recovers_from_transient_errors() -> None:
    """503/429 are retried with backoff; the call result is returned."""
    calls: list[int] = []
    delays: list[float] = []

    def call() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise _ApiError(503 if len(calls) == 1 else 429)
        return "ok"

    assert gr.with_retries(call, base_delay=1.0, jitter=0.0, sleep=delays.append) == "ok"
    assert delays == [1.0, 2.0]


def test_with_retries_does_not_retry_client_errors() -> None:
    """A 400 is raised at once; exhausted retries re-raise the last error."""
    delays: list[float] = []

    def bad() -> None:
        raise _ApiError(400)

    with pytest.raises(_ApiError, match="HTTP 400"):
        gr.with_retries(bad, sleep=delays.append)
    assert delays == []

    def busy() -> None:
        raise _ApiError(503)

    with pytest.raises(_ApiError, match="HTTP 503"):
        gr.with_retries(busy, attempts=2, base_delay=0.5, jitter=0.0, sleep=delays.append)
    assert delays == [0.5]


def test_with_retries_caps_delay_and_adds_jitter() -> None:
    """Delays never exceed ``max_delay + jitter``."""
    delays: list[float] = []

    def busy() -> None:
        raise _ApiError(503)

    with pytest.raises(_ApiError):
        gr.with_retries(busy, attempts=5, base_delay=10.0, max_delay=25.0, sleep=delays.append)
    assert len(delays) == 4
    assert all(lo <= d < lo + 1.0 for d, lo in zip(delays, [10.0, 20.0, 25.0, 25.0], strict=True))
