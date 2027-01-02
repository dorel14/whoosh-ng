"""The best documents are the same whether all of them are scored or not."""

from __future__ import annotations

import random
from functools import lru_cache

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import (
    And,
    AndMaybe,
    AndNot,
    ConstantScoreQuery,
    DisjunctionMax,
    Or,
    Prefix,
    Require,
    Term,
)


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


@lru_cache
def _random_index(seed: int):
    """An index whose blocks differ much, with deleted documents."""
    rng = random.Random(seed)
    words = [f"w{n}" for n in range(300)]
    weights = [1 / (n + 1) for n in range(300)]
    made = RamStorage().create_index(Schema(key=ID, group=ID, body=TEXT, title=TEXT))
    for _ in range(2):
        writer = made.writer()
        for n in range(2000):
            most = 3 if (n // 250) % 2 else 40
            writer.add_document(
                key=str(rng.randrange(9)),
                group=f"g{n * 9 // 2000}",
                body=" ".join(rng.choices(words, weights, k=rng.randint(1, most))),
                title=" ".join(rng.choices(words, weights, k=3)),
            )
        writer.commit(merge=False)
    writer = made.writer()
    writer.delete_by_term("key", "3")
    writer.commit(merge=False)
    return made


def _random_query(rng: random.Random, depth: int = 0):
    """A query of any kind, with boosts."""
    kind = rng.random()
    if depth > 1 or kind < 0.25:
        word = f"w{min(299, int(rng.paretovariate(0.6)) - 1)}"
        return Term(rng.choice(["body", "body", "title"]), word, boost=rng.choice([1, 1, 2.5, 0.5]))
    subs = [_random_query(rng, depth + 1) for _ in range(rng.choice([2, 2, 3, 4, 11]))]
    group = Or([Term("group", f"g{rng.randrange(9)}"), Term("group", "g2")])
    makers = [
        lambda: Or(subs),
        lambda: Or(subs),
        lambda: Or(subs, scale=0.9),
        lambda: Or(subs, boost=rng.choice([0.3, 4])),
        lambda: And(subs[:3]),
        lambda: And(subs[:3]),
        lambda: DisjunctionMax(subs[:3]),
        lambda: AndMaybe(subs[0], subs[1]),
        lambda: AndNot(subs[0], subs[1]),
        lambda: Require(subs[0], group),
        lambda: ConstantScoreQuery(subs[0], rng.choice([0.5, 3, 9])),
        lambda: Prefix("body", "w29"),
    ]
    return rng.choice(makers)()


@pytest.mark.parametrize("seed", range(4))
def test_random_queries(seed: int) -> None:
    rng = random.Random(seed)
    with _random_index(seed).searcher() as searcher:
        for _ in range(25):
            query = _random_query(rng)
            every = [hit.score for hit in searcher.search(query, limit=None)]
            for limit in (1, 10):
                found = searcher.search(query, limit=limit)
                assert [hit.score for hit in found] == pytest.approx(every[:limit]), query
                assert not any(searcher.reader().is_deleted(hit.docnum) for hit in found), query


@pytest.mark.parametrize("limit", [1, 3, 10])
def test_deleted_documents_do_not_come_back(limit: int) -> None:
    """A skip that stops on the first document of a block looks whether it is deleted."""
    index = RamStorage().create_index(Schema(key=ID(stored=True, unique=True), body=TEXT))
    writer = index.writer()
    for n in range(1300):
        best = n and n % 128 == 0  # the first document of each block
        writer.add_document(key=str(n), body="aa " * (9 if best else 1) + "zz " * (n * 7 % 30))
    writer.commit()
    writer = index.writer()
    for n in range(128, 1300, 128):
        writer.delete_by_term("key", str(n))
    writer.commit(merge=False)
    with index.searcher() as searcher:
        hits = searcher.search(Term("body", "aa"), limit=limit)
        assert len(hits) == limit or hits.scored_length() == limit
        assert not [hit["key"] for hit in hits if int(hit["key"]) and not int(hit["key"]) % 128]


@pytest.mark.parametrize("limit", [1, 7, None])
@pytest.mark.parametrize("seed", [1, 2])
def test_filters_and_counts(seed: int, limit: int | None) -> None:
    """A filter in the matcher, or tested document by document, gives the same."""
    rng = random.Random(seed)
    with _random_index(seed).searcher() as searcher:
        for _ in range(12):
            query = _random_query(rng)
            every = [(hit.score, hit.docnum) for hit in searcher.search(query, limit=None)]
            few = Term("group", f"g{rng.randrange(9)}")
            many = Term("body", "w0")
            for keep in (few, many, set(searcher.docs_for_query(few)), {5}, set()):
                kept = keep if isinstance(keep, set) else set(searcher.docs_for_query(keep))
                hide = {docnum for _, docnum in every[:3]}
                expected = [s for s, docnum in every if docnum in kept and docnum not in hide]
                found = searcher.search(query, limit=limit, filter=keep, mask=hide)
                assert [hit.score for hit in found] == pytest.approx(expected[:limit]), query
                assert len(found) == len(expected), query
                assert found.filtered_count == len(every) - len(expected), query


def test_allowed_matcher() -> None:
    from whoosh.idsets import BitSet
    from whoosh.matching import ListMatcher
    from whoosh.matching.wrappers import AllowedMatcher

    allowed = BitSet([3, 4, 9, 60, 61, 200], size=201).bits.tobytes()
    child = [0, 3, 5, 9, 10, 59, 61, 150, 300]
    matcher = AllowedMatcher(ListMatcher(child), allowed)
    assert list(matcher.copy().all_ids()) == [3, 9, 61]
    matcher.skip_to(10)
    assert matcher.id() == 61
    matcher.reset()
    assert matcher.id() == 3
    assert list(AllowedMatcher(ListMatcher([1, 2, 7, 8]), allowed, offset=2).all_ids()) == [1, 2, 7]
    assert not AllowedMatcher(ListMatcher([1]), b"").is_active()
