"""Tests for BatchIndexWriter.add_document / update_document / delete_document."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh.qparser import QueryParser
from whoosh_modern.indexing import BatchIndexWriter


def _make(tmp_path: Path):
    schema = fields.Schema(id=fields.ID(stored=True, unique=True), body=fields.TEXT(stored=True))
    return create_in(str(tmp_path), schema)


def _search(ix, text: str) -> list[str]:
    with ix.searcher() as s:
        q = QueryParser("body", ix.schema).parse(text)
        return sorted(h["id"] for h in s.search(q, limit=None))


def test_add_document_as_dict_and_keywords(tmp_path: Path) -> None:
    """The documented context-manager usage works with dicts and keywords."""
    ix = _make(tmp_path)
    with BatchIndexWriter(ix, batch_size=10) as writer:
        writer.add_document({"id": "1", "body": "alpha", "junk": 1})
        writer.add_document(id="2", body="beta")
        assert writer.doc_count == 0  # still buffered
    assert ix.doc_count() == 2
    assert _search(ix, "alpha") == ["1"]
    assert _search(ix, "beta") == ["2"]


def test_add_document_writes_full_batches(tmp_path: Path) -> None:
    """A batch is written each time batch_size documents are buffered."""
    ix = _make(tmp_path)
    writer = BatchIndexWriter(ix, batch_size=3)
    for i in range(7):
        writer.add_document({"id": str(i), "body": "word"})
    assert writer.doc_count == 6
    assert writer.batch_count == 2
    assert writer.close() == 7
    assert ix.doc_count() == 7


def test_buffer_flushed_before_other_operations(tmp_path: Path) -> None:
    """Buffered adds are written before a later update or delete of the same id."""
    ix = _make(tmp_path)
    with BatchIndexWriter(ix, batch_size=100) as writer:
        writer.add_document({"id": "1", "body": "first"})
        writer.update_document({"id": "1", "body": "second"})
        writer.add_document(id="2", body="gone")
        writer.delete_document("2")
        writer.add_document(id="3", body="kept")
        writer.add_batch([{"id": "4", "body": "batch"}])
    assert ix.doc_count() == 3
    assert _search(ix, "first") == []
    assert _search(ix, "second") == ["1"]
    assert _search(ix, "gone") == []
    assert _search(ix, "kept") == ["3"]
    assert _search(ix, "batch") == ["4"]


def test_update_document_keywords(tmp_path: Path) -> None:
    """update_document also accepts keyword fields."""
    ix = _make(tmp_path)
    with BatchIndexWriter(ix) as writer:
        writer.add_document(id="1", body="old")
    with BatchIndexWriter(ix) as writer:
        writer.update_document(id="1", body="new")
    assert _search(ix, "new") == ["1"]
    assert ix.doc_count() == 1


def test_cancel_drops_buffered_documents(tmp_path: Path) -> None:
    """cancel() drops documents that were only buffered."""
    ix = _make(tmp_path)
    writer = BatchIndexWriter(ix, batch_size=10)
    writer.add_document(id="1", body="lost")
    writer.cancel()
    assert writer.close() == 0
    assert ix.doc_count() == 0


@pytest.mark.parametrize("method", ["add_document", "update_document"])
def test_document_argument_errors(tmp_path: Path, method: str) -> None:
    """A document is required, as a dict or as keywords but not both."""
    writer = BatchIndexWriter(_make(tmp_path))
    with pytest.raises(TypeError, match="needs a document"):
        getattr(writer, method)()
    with pytest.raises(TypeError, match="not both"):
        getattr(writer, method)({"id": "1"}, body="x")
    writer.cancel()
