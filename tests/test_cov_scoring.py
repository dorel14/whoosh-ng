"""Coverage tests for ``whoosh.scoring`` (weighting models and scorers).

Expected scores are computed in the tests from document frequencies, term
frequencies and field lengths, using the textbook formulas.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

import pytest

from whoosh import analysis, fields, query, scoring
from whoosh.filedb.filestore import RamStorage

DOCS = ["alpha beta", "alpha alpha beta gamma", "gamma delta epsilon zeta eta", "beta"]
N = len(DOCS)
FIELD_LENGTHS = [2, 4, 5, 1]
TOTAL_LEN = sum(FIELD_LENGTHS)
AVG_LEN = TOTAL_LEN / N
# term "alpha": tf per doc, df
ALPHA_TF = {"0": 1, "1": 2}
ALPHA_FL = {"0": 2, "1": 4}
ALPHA_DF = 2


@pytest.fixture
def ix() -> Iterator[Any]:
    schema = fields.Schema(
        id=fields.ID(stored=True),
        body=fields.TEXT(stored=True),
    )
    index = RamStorage().create_index(schema)
    w = index.writer()
    for i, d in enumerate(DOCS):
        w.add_document(id=str(i), body=d)
    w.commit()
    yield index
    index.close()


def scores(
    ix: Any, model: scoring.WeightingModel, q: query.Query | None = None
) -> dict[str, float]:
    q = q or query.Term("body", "alpha")
    with ix.searcher(weighting=model) as s:
        return {h["id"]: h.score for h in s.search(q, limit=None)}


def bm25_ref(idf: float, tf: float, fl: float, avgfl: float, b: float, k1: float) -> float:
    return idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * fl / avgfl))


ALPHA_IDF = math.log(N / (ALPHA_DF + 1)) + 1


# ------------------------------------------------------------------ bases


def test_weighting_model_abstract_and_defaults() -> None:
    m = scoring.WeightingModel()
    with pytest.raises(NotImplementedError):
        m.scorer(None, "f", "t")
    assert m.final(None, 3, 1.5) == 1.5
    assert m.use_final is False


def test_weighting_model_idf(ix: Any) -> None:
    with ix.searcher() as s:
        assert scoring.WeightingModel().idf(s, "body", "alpha") == pytest.approx(ALPHA_IDF)


def test_base_scorer_abstract() -> None:
    b = scoring.BaseScorer()
    assert b.supports_block_quality() is False
    with pytest.raises(NotImplementedError):
        b.score(None)
    with pytest.raises(NotImplementedError):
        b.max_quality()
    with pytest.raises(NotImplementedError):
        b.block_quality(None)


def test_weight_length_scorer_abstract_score() -> None:
    with pytest.raises(NotImplementedError):
        scoring.WeightLengthScorer()._score(1, 1)


def test_weight_scorer_basic() -> None:
    class M:
        def weight(self) -> float:
            return 3.0

        def block_max_weight(self) -> float:
            return 5.0

    ws = scoring.WeightScorer(7.0)
    assert ws.supports_block_quality()
    assert ws.score(M()) == 3.0
    assert ws.max_quality() == 7.0
    assert ws.block_quality(M()) == 5.0


def test_weight_scorer_for(ix: Any) -> None:
    with ix.searcher() as s:
        ws = scoring.WeightScorer.for_(s, "body", "alpha")
        assert ws.max_quality() == 2.0


# ----------------------------------------------------------------- BM25F


def test_bm25_function_matches_formula() -> None:
    assert scoring.bm25(1.5, 2, 4, 3.0, 0.75, 1.2) == pytest.approx(
        bm25_ref(1.5, 2, 4, 3.0, 0.75, 1.2)
    )


def test_bm25f_scores_match_reference(ix: Any) -> None:
    got = scores(ix, scoring.BM25F())
    for docid, tf in ALPHA_TF.items():
        expected = bm25_ref(ALPHA_IDF, tf, ALPHA_FL[docid], AVG_LEN, 0.75, 1.2)
        assert got[docid] == pytest.approx(expected)
    assert set(got) == set(ALPHA_TF)


def test_bm25f_custom_parameters_and_field_b(ix: Any) -> None:
    got = scores(ix, scoring.BM25F(B=0.3, K1=2.0))
    for docid, tf in ALPHA_TF.items():
        assert got[docid] == pytest.approx(
            bm25_ref(ALPHA_IDF, tf, ALPHA_FL[docid], AVG_LEN, 0.3, 2.0)
        )
    got = scoring.BM25F(B=0.3, body_B=0.9)
    assert got._field_B == {"body": 0.9}
    got2 = scores(ix, got)
    for docid, tf in ALPHA_TF.items():
        assert got2[docid] == pytest.approx(
            bm25_ref(ALPHA_IDF, tf, ALPHA_FL[docid], AVG_LEN, 0.9, 1.2)
        )


def test_bm25f_b_zero_ignores_length(ix: Any) -> None:
    got = scores(ix, scoring.BM25F(B=0.0))
    for docid, tf in ALPHA_TF.items():
        assert got[docid] == pytest.approx(ALPHA_IDF * tf * 2.2 / (tf + 1.2))


def test_bm25f_scorer_quality_bounds(ix: Any) -> None:
    model = scoring.BM25F()
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha")
        assert isinstance(sc, scoring.BM25FScorer)
        assert sc.supports_block_quality()
        # max weight 2, min field length 2 among docs containing the term
        assert sc.max_quality() == pytest.approx(bm25_ref(ALPHA_IDF, 2, 2, AVG_LEN, 0.75, 1.2))
        m = s.reader().postings("body", "alpha", scorer=sc)
        seen = []
        while m.is_active():
            seen.append(sc.score(m))
            assert sc.block_quality(m) >= sc.score(m) - 1e-12
            assert sc.max_quality() >= sc.score(m) - 1e-12
            m.next()
        assert len(seen) == 2
        assert model.supports_block_quality()


def test_bm25f_qf_stored(ix: Any) -> None:
    model = scoring.BM25F()
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha", qf=3)
        assert sc.qf == 3


def test_bm25f_non_scorable_field_uses_weight(ix: Any) -> None:
    got = scores(ix, scoring.BM25F(), query.Term("id", "1"))
    assert got == {"1": 1.0}
    model = scoring.BM25F()
    with ix.searcher(weighting=model) as s:
        assert isinstance(model.scorer(s, "id", "1"), scoring.WeightScorer)


# ------------------------------------------------------- tfn-IDF, Frequency


def test_tf_idf(ix: Any) -> None:
    got = scores(ix, scoring.TF_IDF())
    assert got == pytest.approx({d: tf * ALPHA_IDF for d, tf in ALPHA_TF.items()})
    model = scoring.TF_IDF()
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha")
        assert sc.supports_block_quality()
        assert sc.max_quality() == pytest.approx(2 * ALPHA_IDF)
        m = s.reader().postings("body", "alpha", scorer=sc)
        assert sc.block_quality(m) == pytest.approx(2 * ALPHA_IDF)
        assert sc.score(m) == pytest.approx(1 * ALPHA_IDF)


def test_frequency(ix: Any) -> None:
    got = scores(ix, scoring.Frequency())
    assert got == {"0": 1.0, "1": 2.0}
    model = scoring.Frequency()
    with ix.searcher(weighting=model) as s:
        assert model.scorer(s, "body", "alpha").max_quality() == 2.0


# ------------------------------------------------------------- PL2, DFree


def pl2_ref(tf: float, cf: float, qf: float, dc: float, fl: float, avgfl: float, c: float) -> float:
    tfn = tf * math.log(1.0 + (c * avgfl) / fl)
    norm = 1.0 / (tfn + 1.0)
    f = cf / dc
    rec = 1.0 / math.log(2)
    return (
        norm
        * qf
        * (
            tfn * math.log(1.0 / f)
            + f * rec
            + 0.5 * math.log(2 * math.pi * tfn)
            + tfn * (math.log(tfn) - rec)
        )
    )


def dfree_ref(tf: float, cf: float, qf: float, dl: float, fl: float) -> float:
    prior = tf / dl
    post = (tf + 1.0) / (dl + 1.0)
    inv = fl / cf
    norm = tf * math.log(post / prior)
    return (
        qf
        * norm
        * (
            tf * math.log(prior * inv)
            + (tf + 1.0) * math.log(post * inv)
            + 0.5 * math.log(post / prior)
        )
    )


def test_pl2_matches_reference(ix: Any) -> None:
    cf = sum(ALPHA_TF.values())
    for c in (1.0, 2.5):
        got = scores(ix, scoring.PL2(c=c))
        for docid, tf in ALPHA_TF.items():
            assert got[docid] == pytest.approx(pl2_ref(tf, cf, 1, N, ALPHA_FL[docid], AVG_LEN, c))


def test_pl2_quality_and_nonscorable(ix: Any) -> None:
    model = scoring.PL2()
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha")
        assert isinstance(sc, scoring.PL2Scorer)
        assert sc.supports_block_quality()
        m = s.reader().postings("body", "alpha", scorer=sc)
        assert sc.block_quality(m) >= sc.score(m) - 1e-12
        assert isinstance(model.scorer(s, "id", "0"), scoring.WeightScorer)


def test_dfree_matches_reference(ix: Any) -> None:
    cf = sum(ALPHA_TF.values())
    got = scores(ix, scoring.DFree())
    for docid, tf in ALPHA_TF.items():
        assert got[docid] == pytest.approx(dfree_ref(tf, cf, 1, ALPHA_FL[docid], TOTAL_LEN))


def test_dfree_quality(ix: Any) -> None:
    model = scoring.DFree()
    assert model.supports_block_quality()
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha", qf=2)
        assert isinstance(sc, scoring.DFreeScorer)
        assert sc.qf == 2
        assert sc.max_quality() == pytest.approx(dfree_ref(2, 3, 2, 2, TOTAL_LEN))


def test_dfree_nonscorable_field_uses_weight(ix: Any) -> None:
    model = scoring.DFree()
    with ix.searcher(weighting=model) as s:
        assert isinstance(model.scorer(s, "id", "0"), scoring.WeightScorer)


# -------------------------------------------------------- compat/function


def test_debug_model_logs_scoring(ix: Any) -> None:
    model = scoring.DebugModel()
    got = scores(ix, model)
    assert got == {"0": 1.0, "1": 2.0}
    assert {(f, t, w, ln) for f, t, _d, w, ln in model.log} == {
        ("body", b"alpha", 1.0, 2),
        ("body", b"alpha", 2.0, 4),
    }
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha")
        assert sc.supports_block_quality()
        assert sc.max_quality() == 2.0
        m = s.reader().postings("body", "alpha", scorer=sc)
        assert sc.block_quality(m) == 2.0


def test_weighting_compat_class(ix: Any) -> None:
    calls: list[tuple[str, str, int, float]] = []

    class W(scoring.Weighting):
        def score(
            self, searcher: Any, fieldname: str, text: str, docnum: int, weight: float
        ) -> float:
            calls.append((fieldname, text, docnum, weight))
            return weight * 10

    got = scores(ix, W())
    assert got == {"0": 10.0, "1": 20.0}
    assert len(calls) >= 2
    with pytest.raises(NotImplementedError):
        scoring.Weighting().score(None, "f", "t", 0, 1.0)


def test_function_weighting(ix: Any) -> None:
    seen: list[Any] = []

    def fn(searcher: Any, fieldname: str, text: Any, matcher: Any) -> float:
        seen.append(text)
        return 100.0 - matcher.id()

    model = scoring.FunctionWeighting(fn)
    got = scores(ix, model)
    assert got == {"0": 100.0, "1": 99.0}
    assert set(seen) == {b"alpha"}
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha", qf=4)
        assert sc.qf == 4
        assert not sc.supports_block_quality()


def test_multi_weighting(ix: Any) -> None:
    mw = scoring.MultiWeighting(scoring.Frequency(), body=scoring.TF_IDF())
    got = scores(ix, mw)
    assert got == pytest.approx({d: tf * ALPHA_IDF for d, tf in ALPHA_TF.items()})
    got = scores(ix, mw, query.Term("id", "1"))
    assert got == {"1": 1.0}
    mw2 = scoring.MultiWeighting(scoring.Frequency())
    assert scores(ix, mw2) == {"0": 1.0, "1": 2.0}


def test_reverse_weighting(ix: Any) -> None:
    base = scores(ix, scoring.TF_IDF())
    rev = scores(ix, scoring.ReverseWeighting(scoring.TF_IDF()))
    assert rev == pytest.approx({k: -v for k, v in base.items()})
    model = scoring.ReverseWeighting(scoring.TF_IDF())
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "body", "alpha")
        assert sc.supports_block_quality()
        assert sc.max_quality() == pytest.approx(-2 * ALPHA_IDF)
        m = s.reader().postings("body", "alpha", scorer=sc)
        assert sc.block_quality(m) == pytest.approx(-2 * ALPHA_IDF)
        assert sc.score(m) == pytest.approx(-ALPHA_IDF)


def test_reverse_scorer_delegates_block_support() -> None:
    sub = scoring.BaseScorer()
    assert scoring.ReverseWeighting.ReverseScorer(sub).supports_block_quality() is False


# ------------------------------------------------------ weighting_from_name


@pytest.mark.parametrize(
    ("name", "cls"),
    [
        ("bm25f", scoring.BM25F),
        ("BM25", scoring.BM25F),
        ("TFIDF", scoring.TF_IDF),
        ("tf_idf", scoring.TF_IDF),
        ("tf-idf", scoring.TF_IDF),
        ("PL2", scoring.PL2),
        ("dfree", scoring.DFree),
        ("Frequency", scoring.Frequency),
    ],
)
def test_weighting_from_name_strings(name: str, cls: type) -> None:
    assert type(scoring.weighting_from_name(name)) is cls


def test_weighting_from_name_kwargs_class_and_instance() -> None:
    w = scoring.weighting_from_name("bm25f", B=0.5, K1=1.7)
    assert (w.B, w.K1) == (0.5, 1.7)
    w = scoring.weighting_from_name(scoring.PL2, c=3.0)
    assert w.c == 3.0
    inst = scoring.Frequency()
    assert scoring.weighting_from_name(inst) is inst


def test_weighting_from_name_errors() -> None:
    with pytest.raises(ValueError, match="Unknown weighting"):
        scoring.weighting_from_name("nope")
    with pytest.raises(ValueError, match="Cannot interpret"):
        scoring.weighting_from_name(42)
    with pytest.raises(ValueError, match="Cannot interpret"):
        scoring.weighting_from_name(dict)


def test_entry_point_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as md

    class Good(scoring.WeightingModel):
        pass

    class FakeEP:
        def __init__(self, name: str, obj: Any, fail: bool = False) -> None:
            self.name = name
            self._obj = obj
            self._fail = fail

        def load(self) -> Any:
            if self._fail:
                raise RuntimeError("boom")
            return self._obj

    eps = [FakeEP("MyGood", Good), FakeEP("bad", None, fail=True), FakeEP("notmodel", int)]
    monkeypatch.setattr(md, "entry_points", lambda **kw: eps)
    monkeypatch.setitem(scoring._WEIGHTINGS, "bm25f", scoring.BM25F)
    try:
        assert isinstance(scoring.weighting_from_name("mygood"), Good)
        assert "bad" not in scoring._WEIGHTINGS
        assert "notmodel" not in scoring._WEIGHTINGS
    finally:
        scoring._WEIGHTINGS.pop("mygood", None)


def test_entry_point_loading_survives_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as md

    def boom(**kw: Any) -> Any:
        raise RuntimeError("no metadata")

    monkeypatch.setattr(md, "entry_points", boom)
    assert isinstance(scoring.weighting_from_name("pl2"), scoring.PL2)


# --------------------------------------------------------- position boost


def test_is_multiword() -> None:
    assert scoring._is_multiword("new york")
    assert scoring._is_multiword(b"new york")
    assert not scoring._is_multiword("york")
    assert not scoring._is_multiword(b"york")
    assert not scoring._is_multiword(3)


def test_position_boost_single_term_delegates_to_bm25f(ix: Any) -> None:
    model = scoring.PositionBoostWeighting(phrase_boost=2.0, B=0.5)
    assert model.use_final is False
    assert model.final(None, 0, 1.25) == 1.25
    got = scores(ix, model)
    for docid, tf in ALPHA_TF.items():
        assert got[docid] == pytest.approx(
            bm25_ref(ALPHA_IDF, tf, ALPHA_FL[docid], AVG_LEN, 0.5, 1.2)
        )
    with ix.searcher(weighting=model) as s:
        assert isinstance(model.scorer(s, "body", "alpha"), scoring.BM25FScorer)
        assert isinstance(model.scorer(s, "id", "0"), scoring.WeightScorer)


class _Span:
    def __init__(self, start: int) -> None:
        self.start = start


class _FakeMatcher:
    def __init__(
        self, positions: list[int] | None, supports: bool = True, raises: bool = False
    ) -> None:
        self._positions = positions
        self._supports = supports
        self._raises = raises

    def supports(self, name: str) -> bool:
        return self._supports

    def spans(self) -> list[_Span]:
        if self._raises:
            raise RuntimeError("no spans")
        return [_Span(p) for p in self._positions or []]


class _FixedBase(scoring.BaseScorer):
    def score(self, matcher: Any) -> float:
        return 1.0

    def max_quality(self) -> float:
        return 4.0

    def block_quality(self, matcher: Any) -> float:
        return 3.0


def _bare_position_scorer(boost: float = 2.0, k: float = 1.0) -> scoring.PositionBoostScorer:
    sc = object.__new__(scoring.PositionBoostScorer)
    sc._base = _FixedBase()
    sc.phrase_boost = boost
    sc.k = k
    return sc


def test_position_boost_scorer_distance_logic() -> None:
    sc = _bare_position_scorer()
    assert sc.supports_block_quality()
    assert sc._min_distance(_FakeMatcher([5])) == 1.0
    assert sc._min_distance(_FakeMatcher([0, 4, 5, 9])) == 1.0
    assert sc._min_distance(_FakeMatcher([9, 0, 3])) == 3.0
    assert sc._min_distance(_FakeMatcher([], supports=True)) is None
    assert sc._min_distance(_FakeMatcher([1, 2], supports=False)) is None
    assert sc._min_distance(_FakeMatcher([1, 2], raises=True)) is None


def test_position_boost_scorer_scores() -> None:
    sc = _bare_position_scorer(boost=2.0, k=1.0)
    # single occurrence -> distance 1 -> full boost
    assert sc.score(_FakeMatcher([3])) == pytest.approx(1.0 + 2.0)
    # min gap 3 -> bonus 2 / (1 + 1*(3-1)) = 2/3
    assert sc.score(_FakeMatcher([0, 3, 9])) == pytest.approx(1.0 + 2.0 / 3.0)
    # no positions -> base only
    assert sc.score(_FakeMatcher(None, supports=False)) == 1.0
    assert sc.max_quality() == 6.0
    assert sc.block_quality(_FakeMatcher([1])) == 5.0
    sc2 = _bare_position_scorer(boost=4.0, k=0.5)
    assert sc2.score(_FakeMatcher([0, 5])) == pytest.approx(1.0 + 4.0 / (1.0 + 0.5 * 4.0))


def test_position_boost_multiword_scorer_construction() -> None:
    """Multi-word terms must be scoreable: the scorer cannot be built today."""
    schema = fields.Schema(
        id=fields.ID(stored=True),
        t=fields.TEXT(analyzer=analysis.KeywordAnalyzer(commas=True)),
    )
    ix = RamStorage().create_index(schema)
    w = ix.writer()
    w.add_document(id="0", t="new york,x,new york")
    w.add_document(id="1", t="new york")
    w.commit()
    model = scoring.PositionBoostWeighting(phrase_boost=2.0)
    with ix.searcher(weighting=model) as s:
        sc = model.scorer(s, "t", "new york")
        assert isinstance(sc, scoring.PositionBoostScorer)
        assert sc.max_quality() > 0
    ix.close()


# ------------------------------------------------------- WeightLengthScorer


def test_weight_length_scorer_custom_subclass(ix: Any) -> None:
    class MyScorer(scoring.WeightLengthScorer):
        def __init__(self, searcher: Any, fieldname: str, text: str) -> None:
            self.setup(searcher, fieldname, text)

        def _score(self, weight: float, length: float) -> float:
            return weight / (length + 1)

    with ix.searcher() as s:
        sc = MyScorer(s, "body", "alpha")
        assert sc.supports_block_quality()
        assert sc.max_quality() == pytest.approx(2 / 3)
        m = s.reader().postings("body", "alpha", scorer=sc)
        assert sc.score(m) == pytest.approx(1 / 3)
        assert sc.block_quality(m) == pytest.approx(2 / 3)
        m.next()
        assert sc.score(m) == pytest.approx(2 / 5)
