"""Tests for whoosh_modern.query_expansion."""

from __future__ import annotations

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Or, Term
from whoosh_modern.query_expansion import (
    BaseExpander,
    DictionaryExpander,
    ExpandedTerm,
    ExpansionExplanation,
    MultiSourceExpander,
    PseudoRelevanceFeedbackExpander,
    QueryExpander,
)

DOCS = [
    "car engine repair",
    "automobile engine maintenance",
    "car engine oil change",
    "fruit salad recipe",
    "vegetable soup recipe",
    "garden flowers",
]


@pytest.fixture
def ix():
    schema = Schema(id=ID(stored=True), body=TEXT(stored=True, vector=True))
    index = RamStorage().create_index(schema)
    with index.writer() as w:
        for i, text in enumerate(DOCS):
            w.add_document(id=str(i), body=text)
    return index


class Fixed(BaseExpander):
    def __init__(self, items):
        self.items = items

    def expand(self, terms, *, searcher=None, fieldname=None):
        return list(self.items)


def test_dictionary_basic_dedupe_and_order():
    exp = DictionaryExpander({"car": ["Vehicle", "automobile", "auto", "car", "auto"]})
    out = exp.expand(["Car"])
    assert [t.term for t in out] == ["auto", "automobile", "vehicle"]
    assert all(t.source == "dictionary" and t.original == "Car" for t in out)
    assert all(t.weight == 0.5 for t in out)


def test_dictionary_skips_originals_and_max_per_term():
    exp = DictionaryExpander({"a": ["b", "c", "d"], "b": ["a", "z"]}, max_per_term=1)
    out = exp.expand(["a", "b"])
    assert [(t.term, t.original) for t in out] == [("c", "a"), ("z", "b")]


def test_dictionary_bad_weight():
    with pytest.raises(ValueError, match="weight|requires"):
        DictionaryExpander({}, weight=0)


def test_prf_adds_cooccurring_term(ix):
    exp = PseudoRelevanceFeedbackExpander(top_docs=3, max_terms=3)
    with ix.searcher() as s:
        out = exp.expand(["car"], searcher=s, fieldname="body")
    terms = [t.term for t in out]
    assert "engine" in terms
    assert "car" not in terms
    assert len(terms) <= 3
    assert all(0 < t.weight <= 0.5 and t.source == "prf" and t.original is None for t in out)


def test_prf_max_terms(ix):
    exp = PseudoRelevanceFeedbackExpander(top_docs=3, max_terms=1)
    with ix.searcher() as s:
        assert len(exp.expand(["car"], searcher=s, fieldname="body")) == 1


def test_prf_no_match_and_errors(ix):
    exp = PseudoRelevanceFeedbackExpander()
    with ix.searcher() as s:
        assert exp.expand(["nothinghere"], searcher=s, fieldname="body") == []
        with pytest.raises(ValueError, match="weight|requires"):
            exp.expand(["car"], fieldname="body")
        with pytest.raises(ValueError, match="weight|requires"):
            exp.expand(["car"], searcher=s)


def test_multi_source_merge_and_truncate():
    a = Fixed([ExpandedTerm("x", 0.3, "a", "q"), ExpandedTerm("y", 0.9, "a", "q")])
    b = Fixed([ExpandedTerm("x", 0.6, "b", "q"), ExpandedTerm("w", 0.3, "b", None)])
    out = MultiSourceExpander([a, b]).expand(["q"])
    assert [(t.term, t.weight, t.source) for t in out] == [
        ("y", 0.9, "a"),
        ("x", 0.6, "a"),
        ("w", 0.3, "b"),
    ]
    out2 = MultiSourceExpander([a, b], max_terms=2).expand(["q"])
    assert [t.term for t in out2] == ["y", "x"]


def test_expand_query_retrieves_missed_doc(ix):
    qe = QueryExpander(DictionaryExpander({"car": ["automobile"]}), "body")
    original = Term("body", "car")
    with ix.searcher() as s:
        base_ids = {h["id"] for h in s.search(original)}
        assert "1" not in base_ids
        results, expl = qe.search(s, original)
        ids = {h["id"] for h in results}
    assert "1" in ids
    assert base_ids <= ids
    assert expl.original_terms == ["car"]
    assert [t.term for t in expl.added] == ["automobile"]


def test_expand_query_structure_and_unchanged():
    qe = QueryExpander(DictionaryExpander({"car": ["auto"]}), "body", original_boost=2.0)
    q, _ = qe.expand_query(Term("body", "car"))
    assert isinstance(q, Or)
    assert q.subqueries[0].boost == 2.0
    assert q.subqueries[1] == Term("body", "auto", boost=0.5)
    orig = Term("body", "zzz")
    q2, expl = qe.expand_query(orig)
    assert q2 is orig
    assert expl.added == []


def test_expand_query_ignores_other_fields():
    qe = QueryExpander(DictionaryExpander({"car": ["auto"]}), "body")
    q = Term("title", "car")
    assert qe.expand_query(q)[0] is q


def test_explanation_str_and_dict():
    e = ExpansionExplanation(["car"], [ExpandedTerm("auto", 0.5, "dictionary", "car")])
    text = str(e)
    assert "auto" in text
    assert "dictionary" in text
    assert "0.500" in text
    assert e.to_dict() == {
        "original_terms": ["car"],
        "added": [{"term": "auto", "weight": 0.5, "source": "dictionary", "original": "car"}],
    }
    assert str(ExpansionExplanation()) == "no terms added"
