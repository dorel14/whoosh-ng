"""Regression tests: correct_query and field_terms on NUMERIC/DATETIME/BOOLEAN fields."""

import datetime

from whoosh import fields, qparser
from whoosh.filedb.filestore import RamStorage


def _index():
    schema = fields.Schema(
        t=fields.TEXT(stored=True),
        n=fields.NUMERIC(stored=True),
        d=fields.DATETIME(stored=True),
        b=fields.BOOLEAN(stored=True),
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(t="hello world", n=5, d=datetime.datetime(2020, 1, 2), b=True)
        w.add_document(t="other", n=7, d=datetime.datetime(2021, 3, 4), b=False)
    return ix


def test_field_terms_numeric_datetime():
    with _index().reader() as r:
        assert sorted(r.field_terms("n")) == [5, 7]
        assert sorted(r.field_terms("d")) == [
            datetime.datetime(2020, 1, 2),
            datetime.datetime(2021, 3, 4),
        ]


def test_correct_query_atomic_fields():
    ix = _index()
    with ix.searcher() as s:
        for qs in ("n:6", "b:true", "n:5"):
            q = qparser.QueryParser("t", ix.schema).parse(qs)
            assert s.correct_query(q, qs).string == qs
        q = qparser.QueryParser("t", ix.schema).parse("t:helo")
        assert s.correct_query(q, "t:helo").string == "t:hello"
