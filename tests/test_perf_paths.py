"""Behaviour checks for the hot-path optimizations of the performance lot.

Each test compares the optimized path with a straightforward reference.
"""

from __future__ import annotations

import random

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.formats import Positions
from whoosh.matching import ReadTooFar
from whoosh.query import Term
from whoosh.util.numlists import delta_decode, delta_encode


def _index(n_docs: int = 3000, seed: int = 5):
    rng = random.Random(seed)
    schema = fields.Schema(
        id=fields.ID(stored=True),
        body=fields.TEXT,
        price=fields.NUMERIC(int, stored=True),
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i in range(n_docs):
            words = ["common"] * rng.randint(1, 3)
            if i % 3 == 0:
                words.append("third")
            if i % 7 == 0:
                words.append("seventh")
            w.add_document(id=str(i), body=" ".join(words), price=i)
    return ix


def test_skip_to_matches_linear_reference() -> None:
    ix = _index()
    with ix.searcher() as s:
        all_ids = list(Term("body", "third").matcher(s).all_ids())
        assert len(all_ids) == 1000
        rng = random.Random(1)
        for _ in range(200):
            m = Term("body", "third").matcher(s)
            targets = sorted(rng.sample(range(3000), 5))
            for target in targets:
                if not m.is_active():
                    break
                m.skip_to(target)
                expected = next((d for d in all_ids if d >= target), None)
                if expected is None:
                    assert not m.is_active()
                else:
                    assert m.is_active()
                    assert m.id() == expected


def test_skip_to_past_end_and_inactive() -> None:
    ix = _index()
    with ix.searcher() as s:
        m = Term("body", "seventh").matcher(s)
        m.skip_to(10_000)
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.skip_to(1)


def test_skip_to_backwards_is_noop() -> None:
    ix = _index()
    with ix.searcher() as s:
        m = Term("body", "third").matcher(s)
        m.skip_to(300)
        assert m.id() == 300
        m.skip_to(10)
        assert m.id() == 300


def test_and_query_results_match_set_intersection() -> None:
    ix = _index()
    with ix.searcher() as s:
        from whoosh.query import And

        got = sorted(
            hit["id"]
            for hit in s.search(And([Term("body", "third"), Term("body", "seventh")]), limit=None)
        )
        assert got == sorted(str(i) for i in range(0, 3000, 21))


def test_doc_field_length_cached_and_missing_column() -> None:
    ix = _index(200)
    with ix.reader() as r:
        lengths = [r.doc_field_length(i, "body") for i in range(200)]
        assert lengths == [r.doc_field_length(i, "body") for i in range(200)]
        assert all(n >= 1 for n in lengths)
        # "id" has no length column: default is returned, repeatedly.
        assert r.doc_field_length(0, "id", 7) == 7
        assert r.doc_field_length(1, "id", 7) == 7


def test_positions_encode_fast_path_matches_varint() -> None:
    fmt = Positions()
    small = [0, 3, 10, 127]  # every delta < 128
    big = [0, 200, 201]
    assert fmt.encode(small)[4:] == bytes([0, 3, 7, 117])
    assert fmt.decode_positions(fmt.encode(small)) == small
    assert fmt.decode_positions(fmt.encode(big)) == big
    assert fmt.decode_positions(fmt.encode([])) == []


def test_delta_decode_roundtrip() -> None:
    nums = [0, 5, 5, 9, 1000]
    assert list(delta_decode(delta_encode(nums))) == nums
    assert list(delta_decode([])) == []


def test_numpy_provider_incremental_index_last_wins() -> None:
    np = pytest.importorskip("numpy")
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    p = NumpyProvider()
    p.add([("a", np.array([1.0, 0.0], dtype=np.float32))])
    p.add([("b", np.array([0.0, 1.0], dtype=np.float32))])
    p.add([("a", np.array([0.0, 1.0], dtype=np.float32))])
    assert p._doc_index == {"a": 2, "b": 1}
    hits = p.search([0.0, 1.0], k=3, filter_ids=["a"])
    assert [h.doc_id for h in hits] == ["a"]
    assert hits[0].score == pytest.approx(1.0)
