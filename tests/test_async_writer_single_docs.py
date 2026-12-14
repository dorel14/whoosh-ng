"""Tests for the single-document and commit methods of the batch writers."""

from __future__ import annotations

import asyncio

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh_modern.indexing.async_writer import AsyncBatchIndexWriter
from whoosh_modern.indexing.batch_writer import BatchIndexWriter


def _index() -> Index:
    schema = Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True))
    return RamStorage().create_index(schema)


def _titles(index: Index) -> dict[str, str]:
    with index.searcher() as searcher:
        return {doc["id"]: doc["title"] for doc in searcher.all_stored_fields()}


def test_commit_makes_documents_visible_and_keeps_writer() -> None:
    index = _index()
    writer = BatchIndexWriter(index, batch_size=10)
    writer.add_document(id="1", title="one")
    writer.commit()
    assert _titles(index) == {"1": "one"}
    assert writer.doc_count == 1
    writer.add_document(id="2", title="two")
    assert writer.close() == 2
    assert _titles(index) == {"1": "one", "2": "two"}


def test_commit_with_nothing_pending() -> None:
    index = _index()
    writer = BatchIndexWriter(index)
    writer.commit()
    assert writer.close() == 0


def test_cancel_after_commit_keeps_committed() -> None:
    index = _index()
    writer = BatchIndexWriter(index, batch_size=10)
    writer.add_document(id="1", title="one")
    writer.commit()
    writer.add_document(id="2", title="two")
    writer.cancel()
    assert _titles(index) == {"1": "one"}


def test_async_single_document_methods() -> None:
    index = _index()

    async def run() -> None:
        async with AsyncBatchIndexWriter(index, batch_size=10) as writer:
            await writer.aadd_document(id="1", title="one")
            await writer.aadd_document({"id": "2", "title": "two"})
            await writer.aupdate_document(id="1", title="uno")
            await writer.adelete_document("2")
            await writer.aupdate_document({"id": "3", "title": "three"})

    asyncio.run(run())
    assert _titles(index) == {"1": "uno", "3": "three"}


def test_acommit_then_acancel_keeps_committed() -> None:
    index = _index()

    async def run() -> None:
        writer = AsyncBatchIndexWriter(index, batch_size=10)
        await writer.aadd_document(id="1", title="one")
        await writer.acommit()
        assert _titles(index) == {"1": "one"}
        await writer.aadd_document(id="2", title="two")
        await writer.acancel()

    asyncio.run(run())
    assert _titles(index) == {"1": "one"}


def test_async_add_document_rejects_both_forms() -> None:
    index = _index()

    async def run() -> None:
        async with AsyncBatchIndexWriter(index) as writer:
            with pytest.raises(TypeError):
                await writer.aadd_document({"id": "1"}, title="x")
            with pytest.raises(TypeError):
                await writer.aupdate_document()

    asyncio.run(run())
