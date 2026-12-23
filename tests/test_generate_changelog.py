"""Tests for scripts/generate_changelog.py (loaded by path)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "generate_changelog.py"
_spec = importlib.util.spec_from_file_location("generate_changelog", _PATH)
assert _spec is not None
assert _spec.loader is not None
gc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gc)


def test_mdx_escape_outside_code_only() -> None:
    """Escape MDX-special characters in prose and leave code spans untouched."""
    text = "pin redis<9 and {x}, keep `a<b {c}` and ```\nx<y\n```"
    assert gc.mdx_escape(text) == (
        "pin redis&lt;9 and &#123;x&#125;, keep `a<b {c}` and ```\nx<y\n```"
    )


def test_commit_list_escapes_summaries() -> None:
    """A commit message with a version pin yields MDX-safe markdown."""
    out = gc.format_commit_list(
        [{"sha": "f0c50f1", "commit": {"message": "fix(cache): pin redis<9"}}]
    )
    assert "redis&lt;9" in out
    assert "redis<9" not in out
