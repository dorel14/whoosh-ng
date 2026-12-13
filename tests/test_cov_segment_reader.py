"""Coverage tests for ``whoosh.reading.segment_reader`` (SegmentReader, EmptyReader)."""

from __future__ import annotations

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.reading import EmptyReader, ReaderClosed, TermNotFound
from whoosh.reading.segment_reader import SegmentReader


def _ix(delete: bool = False):
    schema = fields.Schema(
        id=fields.ID(stored=True),
        body=fields.TEXT(stored=True, vector=True, spelling=True),
        num=fields.NUMERIC(sortable=True),
        plain=fields.STORED,
    )
    ix = RamStorage().create_index(schema)
    w = ix.writer()
    w.add_document(id="a", body="alpha beta gamma", num=3, plain="p")
    w.add_document(id="b", body="alpha delta", num=1)
    w.add_document(id="c", body="gamma gamma", num=2)
    w.commit()
    if delete:
        ix.delete_by_term("id", "b")
    return ix


def _reader(ix) -> SegmentReader:
    r = ix.reader()
    sr = r.leaf_readers()[0][0] if hasattr(r, "leaf_readers") else r
    assert isinstance(sr, SegmentReader)
    return sr


def test_basic_delegation() -> None:
    ix = _ix(delete=True)
    r = _reader(ix)
    assert r.segment() is r.segments()[0]
    assert r.codec() is not None
    assert r.storage() is not None
    r.generation()
    assert "SegmentReader" in repr(r)
    assert r.has_deletions()
    assert r.doc_count() == 2
    assert r.doc_count_all() == 3
    assert r.is_deleted(1)
    assert 1 in r.deleted_docs_set
    assert ("body", "alpha") in r
    assert ("nofield", "x") not in r
    assert ("body", "zzz") not in r
    assert r.stored_fields(0)["id"] == "a"
    assert list(r.all_doc_ids()) == [0, 2]
    assert [d for d, _ in r.iter_docs()] == [0, 2]
    assert len(list(r.all_stored_fields())) == 2
    assert r.field_length("body") == 7
    assert r.min_field_length("body") >= 0
    assert r.max_field_length("body") == 3
    assert r.doc_field_length(0, "body") == 3
    assert r.field_length_lookup("body")(0) == 3
    assert r.has_vector(0, "body")
    assert not r.has_vector(0, "id")
    assert list(r.indexed_field_names())
    r.close()


def test_terms_api() -> None:
    r = _reader(_ix())
    assert ("body", b"alpha") in list(r.all_terms())
    assert [t for t in r.terms_from("body", "d")][0] == ("body", b"delta")
    ti = r.term_info("body", "alpha")
    assert ti.doc_frequency() == 2
    with pytest.raises(TermNotFound):
        r.term_info("body", "zzz")
    assert list(r.expand_prefix("body", "ga")) == [b"gamma"]
    assert list(r.lexicon("body"))[0] == b"alpha"
    assert len(list(iter(r))) > 0
    assert next(iter(r.iter_from("body", "gam")))[0] == ("body", b"gamma")
    assert r.frequency("body", "gamma") == 3
    assert r.frequency("body", "zzz") == 0
    assert r.doc_frequency("body", "gamma") == 2
    assert r.doc_frequency("body", "zzz") == 0
    r.close()


def test_field_errors() -> None:
    r = _reader(_ix())
    with pytest.raises(TermNotFound):
        r.frequency("nofield", "x")
    with pytest.raises(TermNotFound):
        r.frequency("plain", "x")
    r.close()


def test_postings_and_vector() -> None:
    r = _reader(_ix(delete=True))
    assert [m for m in r.postings("body", "alpha").all_ids()] == [0]
    assert list(r.postings("body", "gamma").all_ids()) == [0, 2]
    with pytest.raises(TermNotFound):
        r.postings("nofield", "x")
    vec = r.vector(0, "body")
    assert vec.id() == "alpha"
    with pytest.raises(TermNotFound):
        r.vector(0, "nofield")
    with pytest.raises(Exception, match="No vectors"):
        r.vector(0, "id")
    r.close()


def test_postings_without_deletions() -> None:
    r = _reader(_ix())
    assert list(r.postings("body", "alpha").all_ids()) == [0, 1]
    r.close()


def test_terms_within_and_cursor() -> None:
    r = _reader(_ix())
    assert "gamma" in list(r.terms_within("body", "gama", 1))
    cur = r.cursor("body")
    assert cur is not None
    r.close()


def test_columns() -> None:
    r = _reader(_ix())
    assert r.has_column("num")
    assert not r.has_column("id")
    cr = r.column_reader("num")
    assert [cr[i] for i in range(3)] == [3, 1, 2]
    cr2 = r.column_reader("num", reverse=True, translate=False)
    assert cr2 is not None
    with pytest.raises(Exception, match="No column"):
        r.column_reader("id")
    r.close()


def test_closed_reader_raises() -> None:
    r = _reader(_ix())
    r.close()
    assert r.is_closed
    with pytest.raises(ReaderClosed):
        r.close()
    calls = [
        lambda: r.has_deletions(),
        lambda: r.doc_count(),
        lambda: r.doc_count_all(),
        lambda: r.is_deleted(0),
        lambda: ("body", "a") in r,
        lambda: r.stored_fields(0),
        lambda: r.all_doc_ids(),
        lambda: r.iter_docs(),
        lambda: r.all_stored_fields(),
        lambda: r.field_length("body"),
        lambda: r.min_field_length("body"),
        lambda: r.max_field_length("body"),
        lambda: r.doc_field_length(0, "body"),
        lambda: r.field_length_lookup("body"),
        lambda: r.has_vector(0, "body"),
        lambda: r.all_terms(),
        lambda: iter(r),
        lambda: r.postings("body", "alpha"),
        lambda: r.vector(0, "body"),
        lambda: r.cursor("body"),
        lambda: r.has_column("num"),
        lambda: r.column_reader("num"),
        lambda: r.term_info("body", "alpha"),
    ]
    for call in calls:
        with pytest.raises(ReaderClosed):
            call()


def test_empty_reader() -> None:
    schema = fields.Schema(a=fields.TEXT)
    e = EmptyReader(schema)
    assert ("a", "x") not in e
    assert list(e) == []
    assert e.segments() is None
    assert e.cursor("a") is not None
    assert e.indexed_field_names() == []
    assert list(e.all_terms()) == []
    with pytest.raises(TermNotFound):
        e.term_info("a", "x")
    assert list(e.iter_from("a", "x")) == []
    assert list(e.iter_field("a")) == []
    assert list(e.iter_prefix("a")) == []
    assert list(e.lexicon("a")) == []
    assert not e.has_deletions()
    assert not e.is_deleted(0)
    with pytest.raises(KeyError):
        e.stored_fields(0)
    assert list(e.all_stored_fields()) == []
    assert e.doc_count_all() == 0
    assert e.doc_count() == 0
    assert e.frequency("a", "x") == 0
    assert e.doc_frequency("a", "x") == 0
    assert e.field_length("a") == 0
    assert e.min_field_length("a") == 0
    assert e.max_field_length("a") == 0
    assert e.doc_field_length(0, "a", 7) == 7
    with pytest.raises(TermNotFound):
        e.postings("a", "x")
    assert not e.has_vector(0, "a")
    with pytest.raises(KeyError):
        e.vector(0, "a")
    assert list(e.most_frequent_terms("a")) == []
    assert list(e.most_distinctive_terms("a")) == []
