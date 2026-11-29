"""Tests for ``open_dir(..., recover=True)`` on a corrupted TOC file.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from whoosh import fields, index
from whoosh.index import IndexCorruptedError


def _two_generations(tmp_path: Path) -> Path:
    """Build gen 1 (1 doc) and gen 2 (2 docs), keep gen 1's TOC, corrupt gen 2's."""
    schema = fields.Schema(id=fields.ID(stored=True, unique=True))
    ix = index.create_in(str(tmp_path), schema)
    with ix.writer() as w:
        w.add_document(id="a")
    toc1 = tmp_path / "_MAIN_1.toc"
    saved = toc1.read_bytes()
    with ix.writer() as w:
        w.add_document(id="b")
    # Commit cleanup removed gen 1's TOC; restore it as a crash would leave it.
    toc1.write_bytes(saved)
    toc2 = tmp_path / "_MAIN_2.toc"
    toc2.write_bytes(toc2.read_bytes()[:20])
    return tmp_path


def test_corrupted_toc_raises_by_default(tmp_path: Path) -> None:
    """Without ``recover`` the error stays explicit."""
    _two_generations(tmp_path)
    with pytest.raises(IndexCorruptedError):
        index.open_dir(str(tmp_path))


def test_recover_falls_back_and_warns(tmp_path: Path, caplog) -> None:
    """``recover=True`` serves the previous generation and logs it once."""
    _two_generations(tmp_path)
    with caplog.at_level(logging.WARNING, logger="whoosh.index"):
        ix = index.open_dir(str(tmp_path), recover=True)
        with ix.searcher() as s:
            assert s.doc_count() == 1
            assert [d["id"] for d in s.documents()] == ["a"]
    assert sum("recovered generation 1" in r.message for r in caplog.records) == 1


def test_commit_after_recover_repairs_index(tmp_path: Path) -> None:
    """The next commit writes a valid generation; a plain open works again."""
    _two_generations(tmp_path)
    ix = index.open_dir(str(tmp_path), recover=True)
    with ix.writer() as w:
        w.add_document(id="c")
    ix2 = index.open_dir(str(tmp_path))
    with ix2.searcher() as s:
        assert sorted(d["id"] for d in s.documents()) == ["a", "c"]


def test_recover_without_older_generation_raises(tmp_path: Path) -> None:
    """No readable older generation: the error is still raised."""
    schema = fields.Schema(id=fields.ID(stored=True))
    ix = index.create_in(str(tmp_path), schema)
    with ix.writer() as w:
        w.add_document(id="a")
    for toc in tmp_path.glob("_MAIN_*.toc"):
        toc.write_bytes(toc.read_bytes()[:20])
    with pytest.raises(IndexCorruptedError, match="no older readable generation"):
        index.open_dir(str(tmp_path), recover=True)
