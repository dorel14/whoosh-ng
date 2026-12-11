"""Scoring of multi-term queries (Prefix, Wildcard, Regex, FuzzyTerm).

By default they rank matches with the searcher's weighting; with
``constantscore=True`` every match scores ``boost``. Both must hold whatever
the index size, which picks different Or matchers internally.
"""

from __future__ import annotations

import random

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.query import FuzzyTerm, Or, Prefix, Regex, Term, Wildcard


def _index(n_docs: int):
    rng = random.Random(3)
    vocab = [f"comp{i}" for i in range(30)] + [f"other{i}" for i in range(30)]
    ix = RamStorage().create_index(fields.Schema(body=fields.TEXT))
    with ix.writer() as w:
        for _ in range(n_docs):
            w.add_document(body=" ".join(rng.choices(vocab, k=rng.randint(3, 12))))
    return ix


@pytest.fixture(scope="module", params=[300, 6000], ids=["small", "large"])
def ix(request):
    return _index(request.param)


QUERIES = [
    lambda **kw: Prefix("body", "comp", **kw),
    lambda **kw: Wildcard("body", "comp?", **kw),
    lambda **kw: Regex("body", "comp1.", **kw),
    lambda **kw: FuzzyTerm("body", "comp11", maxdist=1, prefixlength=4, **kw),
]


@pytest.mark.parametrize("make", QUERIES, ids=["prefix", "wildcard", "regex", "fuzzy"])
def test_default_ranks_like_or_of_expanded_terms(ix, make) -> None:
    q = make()
    assert q.constantscore is False
    with ix.searcher() as s:
        texts = [t.decode() if isinstance(t, bytes) else t for t in q._btexts(s.reader())]
        terms = [Term("body", t) for t in texts]
        ref = Or(terms) if len(terms) > 1 else terms[0]
        got = [(h.docnum, round(h.score, 6)) for h in s.search(q, limit=20)]
        want = [(h.docnum, round(h.score, 6)) for h in s.search(ref, limit=20)]
    assert got == want
    assert len({score for _, score in got}) > 1  # really ranked


@pytest.mark.parametrize("make", QUERIES, ids=["prefix", "wildcard", "regex", "fuzzy"])
def test_constantscore_gives_boost_to_every_match(ix, make) -> None:
    with ix.searcher() as s:
        ranked = s.search(make(), limit=None)
        const = s.search(make(constantscore=True, boost=2.5), limit=None)
        assert {h.docnum for h in const} == {h.docnum for h in ranked}
        assert {h.score for h in const} == {2.5}
