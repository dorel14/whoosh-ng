"""Regression test: CoordMatcher must not zero the score when only one term can match."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage


def test_coord_single_matching_term_keeps_score():
    ix = RamStorage().create_index(fields.Schema(a=fields.TEXT))
    with ix.writer() as w:
        w.add_document(a="hello world")
    # "zzz" is absent from the index, so the matcher tree has a single term
    q = query.Or([query.Term("a", "hello"), query.Term("a", "zzz")], scale=0.9)
    with ix.searcher() as s:
        res = s.search(q)
        assert len(res) == 1
        assert res[0].score > 0
