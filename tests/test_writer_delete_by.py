"""Tests for delete_by_term / delete_by_query of the batch writers."""

from __future__ import annotations

import asyncio

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh.query import Term
from whoosh_modern.indexing.async_writer import AsyncBatchIndexWriter
from whoosh_modern.indexing.batch_writer import BatchIndexWriter

DOCS = [
    {"id": "1", "tag": "a", "title": "red shoes"},
    {"id": "2", "tag": "a", "title": "red hat"},
    {"id": "3", "tag": "b", "title": "blue shoes"},
    {"id": "4", "tag": "b", "title": "green coat"},
]


def _index() -> Index:
    schema = Schema(
        id=ID(stored=True, unique=True), tag=KEYWORD(stored=True), title=TEXT(stored=True)
    )
    ix = RamStorage().create_index(schema)
    with BatchIndexWriter(ix) as w:
        w.add_batch(DOCS)
    return ix


def _ids(ix: Index) -> list[str]:
    with ix.searcher() as s:
        return sorted(d["id"] for d in s.all_stored_fields())


def test_delete_by_term_returns_count() -> None:
    ix = _index()
    with BatchIndexWriter(ix) as w:
        assert w.delete_by_term("tag", "a") == 2
        assert w.delete_by_term("tag", "a") == 0  # already deleted in this session
        assert w.delete_by_term("tag", "zzz") == 0
    assert _ids(ix) == ["3", "4"]


def test_delete_by_query_object_and_string() -> None:
    ix = _index()
    with BatchIndexWriter(ix) as w:
        assert w.delete_by_query(Term("tag", "b")) == 2
        assert w.delete_by_query("red shoes") == 1
    assert _ids(ix) == ["2"]


def test_delete_sees_documents_added_by_the_same_writer() -> None:
    ix = _index()
    with BatchIndexWriter(ix) as w:
        w.add_document(id="5", tag="c", title="new")
        w.add_batch([{"id": "6", "tag": "c", "title": "newer"}])
        assert w.delete_by_term("tag", "c") == 2
        w.add_document(id="7", tag="d", title="later")
    assert _ids(ix) == ["1", "2", "3", "4", "7"]


def test_delete_with_commit_every() -> None:
    ix = _index()
    with BatchIndexWriter(ix, commit_every=1) as w:
        assert w.delete_by_term("tag", "a") == 2
        assert w.delete_by_term("tag", "b") == 2
    assert _ids(ix) == []


def test_async_counterparts() -> None:
    ix = _index()

    async def run() -> tuple[int, int]:
        async with AsyncBatchIndexWriter(ix) as w:
            first = await w.adelete_by_term("tag", "a")
            second = await w.adelete_by_query("blue")
            return first, second

    assert asyncio.run(run()) == (2, 1)
    assert _ids(ix) == ["4"]
