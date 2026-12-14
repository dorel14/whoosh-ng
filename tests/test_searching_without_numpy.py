"""The query-string and multi-index paths must work without numpy installed."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"

CODE = """
import sys
sys.modules["numpy"] = None  # make "import numpy" fail
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.searching.multi import MultiIndexSearcher
from whoosh_modern.searching.parsing import parse_query

ix = RamStorage().create_index(Schema(id=ID(stored=True), body=TEXT))
with ix.writer() as writer:
    writer.add_document(id="1", body="hello world")
assert str(parse_query("hello", ix.schema)) == "body:hello"
assert len(MultiIndexSearcher({"a": ix}).search("hello")) == 1
hub = SearchHub()
hub.register("a", ix)
assert len(hub.search("hello")) == 1
import whoosh_modern.searching as searching
try:
    searching.HybridSearcher
except ImportError:
    pass
else:
    raise AssertionError("HybridSearcher should need numpy")
"""


def test_multi_index_and_parsing_without_numpy() -> None:
    path = os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")])
    env = {**os.environ, "PYTHONPATH": path}
    result = subprocess.run(
        [sys.executable, "-c", CODE], capture_output=True, text=True, check=False, env=env
    )
    assert result.returncode == 0, result.stderr


def test_lazy_exports_still_resolve() -> None:
    import whoosh_modern.searching as searching
    from whoosh_modern.searching.hybrid import HybridSearcher
    from whoosh_modern.searching.vector_searcher import VectorSearcher

    assert searching.HybridSearcher is HybridSearcher
    assert searching.VectorSearcher is VectorSearcher
    with pytest.raises(AttributeError, match="Missing"):
        searching.Missing  # noqa: B018
