"""Tests for the review input builder of ``.github/scripts/gemini_review.py``.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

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
