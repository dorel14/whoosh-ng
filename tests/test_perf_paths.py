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
    assert p._doc_index == {"a": 0, "b": 1}  # replaced in place, no duplicate row
    assert p._doc_ids == ["a", "b"]
    hits = p.search([0.0, 1.0], k=3, filter_ids=["a"])
    assert [h.doc_id for h in hits] == ["a"]
    assert hits[0].score == pytest.approx(1.0)


def _phrase_index(seed: int = 11):
    rng = random.Random(seed)
    vocab = ["red", "green", "blue", "gold"]
    schema = fields.Schema(
        id=fields.ID(stored=True), body=fields.TEXT, chars=fields.TEXT(chars=True)
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i in range(400):
            text = " ".join(rng.choice(vocab) for _ in range(rng.randint(1, 30)))
            w.add_document(id=str(i), body=text, chars=text)
    return ix


@pytest.mark.parametrize(
    "phrase",
    [
        "red green",
        "green red",
        "red red",
        "red green blue",
        "blue blue blue",
        "red green red green",
        "gold",
    ],
)
def test_exact_phrase_fast_path_matches_general(phrase: str) -> None:
    from whoosh.query import Phrase

    ix = _phrase_index()
    words = phrase.split()
    with ix.searcher() as s:
        q = Phrase("body", words)
        if len(words) == 1:
            q = Term("body", words[0])
        fast = [(h.docnum, round(h.score, 9)) for h in s.search(q, limit=None)]
        if len(words) > 1:
            m = q.matcher(s)
            assert m._exact is True
            m._exact = False  # force the general algorithm
            slow = []
            while m.is_active():
                slow.append(m.id())
                m.next()
            assert sorted(d for d, _ in fast) == slow
        # Same documents as the characters field, which always takes the general path.
        qc = Phrase("chars", words) if len(words) > 1 else Term("chars", words[0])
        mc = qc.matcher(s)
        assert not getattr(mc, "_exact", False)
        assert sorted(d for d, _ in fast) == sorted(h.docnum for h in s.search(qc, limit=None))


def test_exact_phrase_spans_match_general() -> None:
    from whoosh.query import Phrase

    ix = _phrase_index(3)
    with ix.searcher() as s:
        for words in (["red", "green"], ["red", "green", "blue"], ["green", "green"]):
            m = Phrase("body", words).matcher(s)
            while m.is_active():
                fast = [(sp.start, sp.end) for sp in m._get_exact_spans()]
                general = [(sp.start, sp.end) for sp in m._get_spans_general()]
                assert fast == general
                m.next()


def test_prefix_query_block_quality_cached() -> None:
    from whoosh.matching.combo import ArrayUnionMatcher
    from whoosh.query import Prefix

    ix = _index(500)
    with ix.searcher() as s:
        hits = s.search(Prefix("body", "c"), limit=None)
        assert len(hits) == 500
        subs = [Term("body", t).matcher(s) for t in ("common", "third", "seventh")]
        m = ArrayUnionMatcher(subs, 500, partsize=64)
        first = m.supports_block_quality()
        assert m._block_quality is first
        ids = []
        while m.is_active():
            ids.append(m.id())
            m.next()
        assert ids == list(range(500))


def _wide_or_index(n_docs: int = 6000):
    rng = random.Random(9)
    vocab = [f"w{i}" for i in range(40)]
    schema = fields.Schema(body=fields.TEXT)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for _ in range(n_docs):
            w.add_document(body=" ".join(rng.choices(vocab, k=8)))
    return ix, vocab


def test_wide_or_preloads_on_large_index() -> None:
    from whoosh.matching import ArrayUnionMatcher, UnionMatcher
    from whoosh.query import Or

    ix, vocab = _wide_or_index()
    with ix.searcher() as s:
        ctx = s.boolean_context().set(weighting=s.weighting)
        narrow = Or([Term("body", t) for t in vocab[: Or.ARRAY_MIN_CLAUSES - 1]])
        wide = Or([Term("body", t) for t in vocab[:12]])
        assert isinstance(narrow.matcher(s, ctx), UnionMatcher)
        assert isinstance(wide.matcher(s, ctx), ArrayUnionMatcher)


def test_wide_or_results_match_tree() -> None:
    from whoosh.query import Or

    ix, vocab = _wide_or_index()
    q = Or([Term("body", t) for t in vocab[:12]])
    with ix.searcher() as s:
        auto = [(h.docnum, round(h.score, 6)) for h in s.search(q, limit=25)]
        try:
            Or.matcher_type = Or.DEFAULT_MATCHER
            tree = [(h.docnum, round(h.score, 6)) for h in s.search(q, limit=25)]
        finally:
            Or.matcher_type = Or.AUTO_MATCHER
    assert auto == tree


def test_hybrid_ties_ordered_by_doc_id() -> None:
    from whoosh_modern.searching.hybrid import HybridSearcher
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    schema = fields.Schema(id=fields.ID(stored=True, unique=True), body=fields.TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    ids = ["d7", "d2", "d9", "d1", "d5"]
    with ix.writer() as w:
        for doc_id in ids:
            w.add_document(id=doc_id, body="same text")
    vp = NumpyProvider()
    vp.add([(doc_id, [1.0, 0.0, 0.0]) for doc_id in ids])
    with ix.searcher() as s:
        hs = HybridSearcher(s, vp, id_field="id")
        for method in ("weighted", "rrf"):
            res = hs.search("same", query_vector=[1.0, 0.0, 0.0], limit=3, method=method)
            scores = [r.score for r in res]
            assert scores == sorted(scores, reverse=True)
            assert [r.rank for r in res] == [0, 1, 2]
            assert all(r.fields["id"] == r.doc_id for r in res)
        weighted = hs.search("same", query_vector=[1.0, 0.0, 0.0], limit=5, method="weighted")
        assert [r.doc_id for r in weighted] == sorted(ids)
