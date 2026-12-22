# type: ignore
"""Regression tests for span/hit bugs also fixed in the whoosh3 fork."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh.query import spans


def _ix(docs, schema=None):
    schema = schema or fields.Schema(
        t=fields.TEXT(stored=True, phrase=True), id=fields.ID(stored=True)
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i, d in enumerate(docs):
            w.add_document(t=d, id=str(i))
    return ix


def test_spannot_b_exhausted_does_not_raise():
    ix = _ix(["apple bear cute", "apple bear", "apple bear cute"])
    q = spans.SpanNot(
        spans.SpanNear(query.Term("t", "apple"), query.Term("t", "bear"), slop=1),
        query.Term("t", "cute"),
    )
    with ix.searcher() as s:
        assert sorted(h["id"] for h in s.search(q, limit=None)) == ["0", "1", "2"]


def test_span_str():
    assert str(spans.Span(1, 2)) == "<1-2>"


def test_hit_get():
    ix = _ix(["hello"])
    with ix.searcher() as s:
        h = s.search(query.Term("t", "hello"))[0]
        assert h.get("id") == "0"
        assert h.get("nope", "dflt") == "dflt"


def test_span_ne_consistent_with_eq():
    a, b = spans.Span(1, 2, 0, 3), spans.Span(1, 2, 5, 8)
    assert (a == b) != (a != b)


def test_spannot_b_ends_before_a():
    ix = _ix(["apple bear cute", "apple bear", "apple bear", "zzz"])
    q = spans.SpanNot(
        spans.SpanNear(query.Term("t", "apple"), query.Term("t", "bear"), slop=1),
        query.Term("t", "cute"),
    )
    with ix.searcher() as s:
        assert sorted(h["id"] for h in s.search(q, limit=None)) == ["0", "1", "2"]
