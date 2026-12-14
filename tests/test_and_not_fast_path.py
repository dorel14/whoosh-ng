"""And with Not clauses runs as an AndNotMatcher; scorers read lengths directly."""

from __future__ import annotations

import random

import pytest

from whoosh import fields, matching
from whoosh.filedb.filestore import RamStorage
from whoosh.query import And, Not, Or, Term

WORDS = [f"w{i}" for i in range(12)]


def _index(segments: int = 2, delete: bool = True):
    schema = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT)
    ix = RamStorage().create_index(schema)
    rng = random.Random(5)
    n = 0
    for _ in range(segments):
        with ix.writer() as w:
            w.merge = False
            for _ in range(400):
                w.add_document(id=str(n), body=" ".join(rng.choices(WORDS, k=rng.randint(3, 25))))
                n += 1
    if delete:
        with ix.writer() as w:
            w.merge = False
            for i in range(0, n, 7):
                w.delete_by_term("id", str(i))
    return ix


def _expected(s, positive, nots):
    """Hits and scores of the positive query, minus the Not docs, plus 1.0 per Not."""
    excluded: set[int] = set()
    for q in nots:
        excluded |= set(s.docs_for_query(q))
    base = {h.docnum: h.score for h in s.search(positive, limit=None)}
    return {d: sc + len(nots) for d, sc in base.items() if d not in excluded}


@pytest.mark.parametrize(
    ("positive", "nots"),
    [
        ([Term("body", "w0")], [Term("body", "w1")]),
        ([Term("body", "w0"), Term("body", "w2")], [Term("body", "w1")]),
        ([Term("body", "w3")], [Term("body", "w1"), Term("body", "w4")]),
        ([Or([Term("body", "w5"), Term("body", "w6")])], [Term("body", "w7")]),
    ],
)
def test_and_not_matches_and_scores(positive, nots) -> None:
    ix = _index()
    with ix.searcher() as s:
        q = And([*positive, *(Not(n) for n in nots)])
        got = {h.docnum: h.score for h in s.search(q, limit=None)}
        pos = positive[0] if len(positive) == 1 else And(positive)
        want = _expected(s, pos, nots)
        assert got.keys() == want.keys()
        for d, sc in want.items():
            assert got[d] == pytest.approx(sc)
        # top-k (block quality skipping) agrees with the full ranking
        top = [h.docnum for h in s.search(q, limit=5)]
        ranked = sorted(want, key=lambda d: (-want[d], d))[:5]
        assert [want[d] for d in top] == pytest.approx([want[d] for d in ranked])


def test_and_not_uses_andnot_matcher_and_boost() -> None:
    ix = _index(segments=1, delete=False)
    with ix.searcher() as s:
        q = And([Term("body", "w0"), Not(Term("body", "w1"))], boost=2.0)
        m = q.matcher(s)
        assert isinstance(m, matching.WrappingMatcher)
        assert isinstance(m.child, matching.ScoreOffsetMatcher)
        assert isinstance(m.child.child, matching.AndNotMatcher)
        plain = {
            h.docnum: h.score
            for h in s.search(And([Term("body", "w0"), Not(Term("body", "w1"))]), limit=None)
        }
        boosted = {h.docnum: h.score for h in s.search(q, limit=None)}
        assert boosted.keys() == plain.keys()
        for d in plain:
            assert boosted[d] == pytest.approx(plain[d] * 2.0)


def test_and_of_only_nots_keeps_inverse_matcher() -> None:
    ix = _index(segments=1, delete=False)
    with ix.searcher() as s:
        q = And([Not(Term("body", "w0")), Not(Term("body", "w1"))])
        hits = set(s.docs_for_query(q))
        excluded = set(s.docs_for_query(Term("body", "w0"))) | set(
            s.docs_for_query(Term("body", "w1"))
        )
        assert hits == set(range(s.doc_count_all())) - excluded


def test_field_length_lookup_matches_doc_field_length() -> None:
    ix = _index(segments=1, delete=False)
    with ix.searcher() as s:
        r = s.reader()
        lookup = r.field_length_lookup("body", 1)
        for d in range(r.doc_count_all()):
            assert lookup(d) == r.doc_field_length(d, "body", 1)
        missing = r.field_length_lookup("nofield", 7)
        assert missing(0) == 7


def test_andnot_matcher_excludes_first_doc_when_negative_starts_earlier() -> None:
    from whoosh.matching import AndNotMatcher, ListMatcher

    m = AndNotMatcher(ListMatcher([2, 5, 8]), ListMatcher([1, 2, 8]))
    assert list(m.all_ids()) == [5]
