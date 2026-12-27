"""A document refused by the writer must leave nothing behind.

Its terms used to be attached to the next document, its column values to shift
the following ones, and ``update_document`` lost the document it replaced.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh.codec.memory import MemoryCodec
from whoosh.codec.plaintext import PlainTextCodec
from whoosh.codec.whoosh2 import W2Codec
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh.index import FileIndex
from whoosh.multiproc import SerialMpWriter
from whoosh.query import Every, Term
from whoosh.writing.buffered_writer import BufferedWriter

NOT_A_NUMBER = "invalid literal"
BAD: dict[str, Any] = {"id": "x", "a": "fantome commun", "m": 99, "z": "pas un nombre"}


def _schema() -> fields.Schema:
    return fields.Schema(
        id=fields.ID(unique=True, stored=True),
        a=fields.TEXT(stored=True),
        m=fields.NUMERIC(sortable=True),
        z=fields.NUMERIC,
    )


def _doc(key: str, number: int) -> dict[str, Any]:
    return {"id": key, "a": f"{key} commun", "m": number}


def _reject(writer: Any, **doc: Any) -> None:
    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        writer.add_document(**(doc or BAD))


def _check(ix: FileIndex, keys: list[str]) -> None:
    with ix.searcher() as s:
        assert s.doc_count() == len(keys)
        assert sorted(h["id"] for h in s.search(Every(), limit=None)) == sorted(keys)
        assert not s.search(Term("a", "fantome"))
        assert sorted(h["id"] for h in s.search(Term("a", "commun"), limit=None)) == sorted(keys)


def _check_column(ix: FileIndex, expected: dict[str, int]) -> None:
    with ix.searcher() as s:
        column = s.reader().column_reader("m")
        assert {h["id"]: column[h.docnum] for h in s.search(Every(), limit=None)} == expected


@pytest.mark.parametrize("limitmb", [128, 0], ids=["in-memory", "flushed"])
def test_rejected_document_leaves_no_trace(limitmb: int) -> None:
    ix = RamStorage().create_index(_schema())
    writer = ix.writer(limitmb=limitmb)
    writer.add_document(**_doc("un", 1))
    _reject(writer)
    writer.add_document(**_doc("deux", 2))
    _reject(writer)
    writer.add_document(**_doc("trois", 3))
    writer.commit()

    _check(ix, ["un", "deux", "trois"])
    _check_column(ix, {"un": 1, "deux": 2, "trois": 3})


def test_rejected_document_in_a_batch() -> None:
    ix = RamStorage().create_index(_schema())
    writer = ix.writer()
    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        writer.add_batch([_doc("un", 1), BAD])
    writer.add_document(**_doc("deux", 2))
    writer.commit()

    _check(ix, ["un", "deux"])


def test_rejection_by_any_exception() -> None:
    ix = RamStorage().create_index(_schema())
    writer = ix.writer()
    with pytest.raises(TypeError):
        writer.add_document(id="x", a="fantome commun", z=object())
    writer.add_document(**_doc("un", 1))
    writer.commit()

    _check(ix, ["un"])


def test_rejected_spelling_words_are_not_kept() -> None:
    schema = fields.Schema(
        a=fields.TEXT(spelling=True, stored=True), z=fields.NUMERIC, b=fields.TEXT
    )
    ix = RamStorage().create_index(schema)
    writer = ix.writer(limitmb=0)
    writer.add_document(a="bon")
    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        writer.add_document(a="fantome", z="non")
    writer.commit()

    with ix.reader() as r:
        assert all(b"fantome" not in text for _, text in r.all_terms())


@pytest.mark.parametrize("batch", [False, True], ids=["update", "batch_update"])
def test_refused_update_keeps_the_old_document(batch: bool) -> None:
    ix = RamStorage().create_index(_schema())
    with ix.writer() as writer:
        writer.add_document(**_doc("x", 1))

    writer = ix.writer()

    def update() -> None:
        if batch:
            writer.batch_update_documents([BAD])
        else:
            writer.update_document(**BAD)

    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        update()
    writer.commit()

    _check(ix, ["x"])


def test_update_still_replaces() -> None:
    ix = RamStorage().create_index(_schema())
    with ix.writer() as writer:
        writer.add_document(**_doc("x", 1))
    with ix.writer() as writer:
        writer.update_document(**_doc("x", 2))

    _check_column(ix, {"x": 2})


def test_buffered_writer() -> None:
    ix = RamStorage().create_index(_schema())
    writer = BufferedWriter(ix, period=None, limit=100)
    writer.add_document(**_doc("un", 1))
    _reject(writer)
    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        writer.update_document(**{**BAD, "id": "un"})
    writer.add_document(**_doc("deux", 2))
    with writer.searcher() as s:
        assert sorted(h["id"] for h in s.search(Every())) == ["deux", "un"]
        assert not s.search(Term("a", "fantome"))
    writer.close()

    _check(ix, ["un", "deux"])
    _check_column(ix, {"un": 1, "deux": 2})


def test_buffered_writer_update_reaching_the_limit() -> None:
    ix = RamStorage().create_index(_schema())
    writer = BufferedWriter(ix, period=None, limit=2)
    writer.add_document(**_doc("x", 1))
    writer.update_document(**_doc("x", 2))
    writer.close()

    _check_column(ix, {"x": 2})


def test_multiprocessing_merge_with_a_rejected_document(tmp_path: Path) -> None:
    ix = FileStorage(str(tmp_path)).create_index(_schema())
    writer = SerialMpWriter(ix, procs=2)
    writer.add_document(**_doc("un", 1))
    _reject(writer)
    writer.add_document(**_doc("deux", 2))
    writer.add_document(**_doc("trois", 3))
    writer.commit()

    _check(ix, ["un", "deux", "trois"])


@pytest.mark.parametrize("codec", [W2Codec, PlainTextCodec])
def test_other_codecs(codec: type) -> None:
    schema = fields.Schema(a=fields.TEXT(stored=True), z=fields.NUMERIC)
    ix = RamStorage().create_index(schema)
    writer = ix.writer(codec=codec())
    writer.add_document(a="un commun")
    with pytest.raises(ValueError, match=NOT_A_NUMBER):
        writer.add_document(a="fantome", z="non")
    writer.add_document(a="deux commun")

    writer.commit()

    with ix.reader() as r:
        assert not _docs(r, "fantome")
        assert [r.stored_fields(n)["a"] for n in _docs(r, "commun")] == ["un commun", "deux commun"]


def test_memory_codec_is_refused_by_an_index_writer() -> None:
    ix = RamStorage().create_index(_schema())

    with pytest.raises(ValueError, match="Use BufferedWriter"):
        ix.writer(codec=MemoryCodec())

    with ix.writer() as writer:  # The refusal left no lock behind
        writer.add_document(**_doc("un", 1))
    _check(ix, ["un"])


def _docs(reader: Any, word: str) -> list[int]:
    if ("a", word) not in reader:
        return []
    return list(reader.postings("a", word).all_ids())
