"""Tests for Searcher.explain: the explained score equals the real score."""

from __future__ import annotations

import json

import pytest

from whoosh import scoring
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import MultifieldParser, QueryParser
from whoosh.query import And, AndMaybe, AndNot, DisjunctionMax, Or, Phrase, Prefix, Term
from whoosh.scoring import bm25
from whoosh.searching.explain import Explanation, explain

DOCS = [
    ("1", "Blue sky", "the blue sky over the blue sea"),
    ("2", "Red sea", "a red sea and a blue boat"),
    ("3", "Green field", "green grass in a green field near the sea"),
    ("4", "Blue boat", "blue boat on the sea, blue paint"),
    ("5", "Night", "dark night without stars"),
]


@pytest.fixture(params=["one_segment", "many_segments"])
def index(request: pytest.FixtureRequest):
    schema = Schema(id=ID(stored=True), title=TEXT(stored=True), body=TEXT)
    ix = RamStorage().create_index(schema)
    if request.param == "one_segment":
        with ix.writer() as writer:
            for doc_id, title, body in DOCS:
                writer.add_document(id=doc_id, title=title, body=body)
    else:
        for doc_id, title, body in DOCS:
            writer = ix.writer()
            writer.add_document(id=doc_id, title=title, body=body)
            writer.commit(merge=False)
    return ix


QUERIES = [
    Term("body", "blue"),
    Term("body", "blue", boost=2.5),
    And([Term("body", "blue"), Term("body", "sea")]),
    Or([Term("body", "blue"), Term("title", "sea"), Term("body", "green")]),
    AndMaybe(Term("body", "sea"), Term("body", "blue")),
    AndNot(Term("body", "sea"), Term("body", "red")),
    DisjunctionMax([Term("body", "blue"), Term("title", "blue")], tiebreak=0.2),
    Phrase("body", ["blue", "boat"]),
    Prefix("body", "gr"),
]


@pytest.mark.parametrize("q", QUERIES, ids=repr)
def test_explained_score_equals_hit_score(index, q) -> None:
    with index.searcher() as searcher:
        hits = searcher.search(q, limit=None)
        assert len(hits) > 0
        for hit in hits:
            explanation = searcher.explain(q, hit.docnum)
            assert explanation.matched
            assert explanation.score == pytest.approx(hit.score)


def test_parsed_multifield_query(index) -> None:
    q = MultifieldParser(["title", "body"], index.schema).parse("blue sea")
    with index.searcher() as searcher:
        for hit in searcher.search(q, limit=None):
            assert searcher.explain(q, hit.docnum).score == pytest.approx(hit.score)


def test_bm25_leaf_values_rebuild_the_score(index) -> None:
    q = Term("body", "blue")
    with index.searcher() as searcher:
        hit = searcher.search(q)[0]
        leaf = searcher.explain(q, hit.docnum)
        while leaf.children:
            leaf = leaf.children[0]
        d = leaf.details
        assert leaf.description == "bm25 term body:'blue'"
        rebuilt = bm25(d["idf"], d["tf"], d["field_length"], d["avg_field_length"], d["B"], d["K1"])
        assert rebuilt == pytest.approx(leaf.score)
        assert leaf.score == pytest.approx(hit.score)


def test_and_children_sum_to_parent(index) -> None:
    q = And([Term("body", "blue"), Term("body", "sea")])
    with index.searcher() as searcher:
        hit = searcher.search(q)[0]
        root = searcher.explain(q, hit.docnum)
        assert root.description == "sum of (all required)"
        assert sum(child.score for child in root.children) == pytest.approx(root.score)


def test_or_reports_unmatched_children(index) -> None:
    q = Or([Term("body", "night"), Term("body", "blue")])
    with index.searcher() as searcher:
        docnum = next(h.docnum for h in searcher.search(q, limit=None) if h["id"] == "5")
        root = searcher.explain(q, docnum)
        assert [child.matched for child in root.children].count(False) == 1


def test_three_clause_or_reports_matched_children(index) -> None:
    q = Or([Term("body", "blue"), Term("body", "sea"), Term("body", "night")])
    with index.searcher() as searcher:
        for hit in searcher.search(q, limit=None):
            root = searcher.explain(q, hit.docnum)
            matched = [c for c in root.children if c.matched]
            assert matched
            assert sum(c.score for c in matched) == pytest.approx(hit.score)


def test_three_clause_or_on_document_before_first_match(index) -> None:
    q = Or([Term("body", "night"), Term("body", "dark"), Term("body", "stars")])
    with index.searcher() as searcher:
        result = searcher.explain(q, searcher.document_number(id="1"))
        assert not result.matched


def test_scaled_or(index) -> None:
    q = Or([Term("body", "blue"), Term("body", "sea"), Term("body", "boat")], scale=0.9)
    with index.searcher() as searcher:
        for hit in searcher.search(q, limit=None):
            assert searcher.explain(q, hit.docnum).score == pytest.approx(hit.score)


def test_final_receives_top_level_docnum(index) -> None:
    class ByDocnum(scoring.BM25F):
        use_final = True

        def final(self, searcher, docnum, score):
            return score + searcher.stored_fields(docnum)["id"].__len__() + docnum

    q = Term("body", "blue")
    with index.searcher(weighting=ByDocnum()) as searcher:
        for hit in searcher.search(q, limit=None):
            assert searcher.explain(q, hit.docnum).score == pytest.approx(hit.score)


def test_boost_node(index) -> None:
    q = Term("body", "blue", boost=3.0)
    with index.searcher() as searcher:
        root = searcher.explain(q, searcher.search(q)[0].docnum)
        assert root.description == "boost x3.0"
        assert root.children[0].score * 3.0 == pytest.approx(root.score)


def test_document_without_match(index) -> None:
    q = Term("body", "night")
    with index.searcher() as searcher:
        docnum = searcher.document_number(id="1")
        result = searcher.explain(q, docnum)
        assert not result.matched
        assert result.score == 0.0
        assert "no match" in str(result)


def test_unknown_document_raises(index) -> None:
    with index.searcher() as searcher, pytest.raises(ValueError, match="not in the index"):
        searcher.explain(Term("body", "blue"), 99)


def test_other_weighting_models(index) -> None:
    q = QueryParser("body", index.schema).parse("blue OR sea")
    for weighting in (scoring.TF_IDF(), scoring.PL2(), scoring.Frequency()):
        with index.searcher(weighting=weighting) as searcher:
            for hit in searcher.search(q, limit=None):
                result = explain(searcher, q, hit.docnum)
                assert result.score == pytest.approx(hit.score)


def test_final_score_adjustment(index) -> None:
    class Halved(scoring.BM25F):
        use_final = True

        def final(self, searcher, docnum, score):
            return score / 2

    q = Term("body", "blue")
    with index.searcher(weighting=Halved()) as searcher:
        hit = searcher.search(q)[0]
        result = searcher.explain(q, hit.docnum)
        assert result.description == "final score adjustment"
        assert result.score == pytest.approx(hit.score)
        assert result.children[0].score == pytest.approx(hit.score * 2)


def test_to_dict_and_str(index) -> None:
    q = And([Term("body", "blue"), Term("body", "sea")])
    with index.searcher() as searcher:
        result = searcher.explain(q, searcher.search(q)[0].docnum)
        data = result.to_dict()
        json.dumps(data)
        assert data["children"][0]["details"]["tf"] >= 1
        text = str(result)
        assert text.splitlines()[0].endswith("sum of (all required)")
        assert "  " in text.splitlines()[1]
        assert "idf=" in text


def test_explanation_defaults() -> None:
    node = Explanation(1.0, "x")
    assert node.matched
    assert node.children == []
    assert node.details == {}


def test_list_matcher_copy_keeps_term() -> None:
    from whoosh.matching import ListMatcher

    m = ListMatcher([1, 2], term=("body", b"blue"), terminfo="info")
    copied = m.copy()
    assert copied.term() == ("body", b"blue")
    assert copied._terminfo == "info"


def test_term_nodes_carry_field_and_term() -> None:
    """Leaves and unmatched terms give their (field, text) as data."""
    from whoosh import fields
    from whoosh.filedb.filestore import RamStorage
    from whoosh.qparser import MultifieldParser
    from whoosh.searching.explain import explain

    schema = fields.Schema(title=fields.TEXT(), body=fields.TEXT())
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(title="novak", body="other words")
        w.add_document(title="filler", body="novak filler")
    query = MultifieldParser(["title", "body"], schema).parse("novak")
    with ix.searcher() as s:
        tree = explain(s, query, 0)
    nodes = []
    stack = [tree]
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack.extend(node.children)
    terms = {(n.term, n.matched) for n in nodes if n.term is not None}
    assert (("title", "novak"), True) in terms
    assert (("body", "novak"), False) in terms
    leaf = next(n for n in nodes if n.term == ("title", "novak"))
    assert leaf.to_dict()["term"] == ["title", "novak"]
