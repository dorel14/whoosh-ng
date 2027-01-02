"""The best documents are the same whether all of them are scored or not."""

from __future__ import annotations

import random

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import And, AndMaybe, AndNot, DisjunctionMax, Or, Require, Term


@pytest.fixture(scope="module")
def index():
    rng = random.Random(3)
    words = [f"w{n}" for n in range(60)]
    weights = [1 / (n + 1) for n in range(60)]
    made = RamStorage().create_index(Schema(group=ID, body=TEXT))
    for _ in range(3):  # several segments: the best scores of one bound the next
        writer = made.writer()
        for n in range(1500):
            body = " ".join(rng.choices(words, weights, k=rng.randint(1, 25)))
            writer.add_document(group=f"g{n % 40}", body=body)
        writer.commit(merge=False)
    return made


def _words(*names: str) -> list[Term]:
    return [Term("body", name) for name in names]


SCORED = {
    "term": Term("body", "w0"),
    "or2": Or(_words("w0", "w9")),
    "or3": Or(_words("w0", "w9", "w50")),  # read by blocks into an array
    "or3-boost": Or(_words("w0", "w9", "w50"), boost=2.0),
    "or5": Or(_words("w0", "w3", "w9", "w30", "w50")),
    "maybe": AndMaybe(*_words("w0", "w9")),
    "dismax": DisjunctionMax(_words("w0", "w9")),
}
COMBINED = {
    "and": lambda query, group: And([query, group]),
    "and-not": AndNot,
    "require": Require,
}


@pytest.mark.parametrize("how", COMBINED)
@pytest.mark.parametrize("name", SCORED)
def test_limit_keeps_the_best(index, name: str, how: str) -> None:
    with index.searcher() as searcher:
        for group in range(0, 40, 3):
            query = COMBINED[how](SCORED[name], Term("group", f"g{group}"))
            every = [hit.score for hit in searcher.search(query, limit=None)]
            for limit in (1, 3, 10):
                best = [hit.score for hit in searcher.search(query, limit=limit)]
                assert best == pytest.approx(every[:limit]), (group, limit)


@pytest.mark.parametrize("limit", [1, 3, 10, None])
@pytest.mark.parametrize("name", SCORED)
def test_require_is_a_filter(index, name: str, limit: int | None) -> None:
    query = SCORED[name]
    with index.searcher() as searcher:
        for group in ("g0", "g3", "g39", "none"):
            keep = Term("group", group)
            expected = searcher.search(query, limit=limit, filter=keep)
            found = searcher.search(Require(query, keep), limit=limit)
            assert [h.docnum for h in found] == [h.docnum for h in expected]
            assert [h.score for h in found] == pytest.approx([h.score for h in expected])


def test_array_union_does_not_go_back() -> None:
    from whoosh.matching import ArrayUnionMatcher, ListMatcher

    matcher = ArrayUnionMatcher([ListMatcher([1, 5, 9]), ListMatcher([5, 7])], 20)
    matcher.skip_to(7)
    assert matcher.id() == 7
    matcher.skip_to(2)
    assert matcher.id() == 7
    assert matcher.max_quality() == 2.0  # both may hold the same document
