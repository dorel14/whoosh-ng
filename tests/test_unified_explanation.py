"""Tests for SearchExplanation: hybrid, lexical, application and FastAPI explain."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pytest

pytest.importorskip("numpy")

from whoosh import fields
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import create_in
from whoosh_modern import SearchApplication
from whoosh_modern.fields.vector import VECTOR
from whoosh_modern.reranking import BaseReranker
from whoosh_modern.searching.explanation import SearchExplanation, explain_lexical, query_terms
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.searching.parsing import parse_query
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    ("doc1", "python search", "python is great", [1.0, 0.0]),
    ("doc2", "java search", "java is verbose gold", [0.0, 1.0]),
    ("doc3", "python java", "both languages gold gold", [0.707, 0.707]),
    ("doc4", "rust", "systems language", [0.6, 0.8]),
]


class GoldReranker(BaseReranker):
    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        return [float(d.count("gold")) for d in documents]


def _provider_searcher(
    tmp_path: Any, reranker: BaseReranker | None = None, query_expander: Any = None
) -> HybridSearcher:
    tmp_path.mkdir(parents=True, exist_ok=True)
    schema = Schema(id=ID(stored=True), title=TEXT(stored=True), content=TEXT(stored=True))
    ix = create_in(str(tmp_path), schema)
    with ix.writer() as writer:
        for doc_id, title, content, _ in DOCS:
            writer.add_document(id=doc_id, title=title, content=content)
    provider = NumpyProvider()
    provider.add([(doc_id, vec) for doc_id, _, _, vec in DOCS])
    return HybridSearcher(ix.searcher(), provider, reranker=reranker, query_expander=query_expander)


def _native_searcher(tmp_path: Any) -> HybridSearcher:
    schema = fields.Schema(
        id=ID(stored=True),
        title=TEXT(stored=True),
        content=TEXT,
        embedding=VECTOR(dimension=2, dtype="float32", normalized=True),
    )
    ix = create_in(str(tmp_path), schema)
    with ix.writer() as writer:
        for doc_id, title, content, vec in DOCS:
            writer.add_document(id=doc_id, title=title, content=content, embedding=vec)
    return HybridSearcher(ix.searcher(), vector_column="embedding")


@pytest.mark.parametrize("build", [_provider_searcher, _native_searcher])
@pytest.mark.parametrize("method", ["weighted", "rrf"])
def test_explanation_matches_search(tmp_path: Any, build: Any, method: str) -> None:
    hybrid = build(tmp_path)
    vector = [0.8, 0.6]
    results = hybrid.search("python OR java", query_vector=vector, method=method, alpha=0.3)
    assert results
    for result in results:
        explanation = hybrid.explain(
            "python OR java", result.doc_id, query_vector=vector, method=method, alpha=0.3
        )
        assert explanation.rank == result.rank
        assert explanation.score == pytest.approx(result.score)
        fusion = explanation.fusion
        assert fusion is not None
        assert fusion.method == method
        assert fusion.score == pytest.approx(result.score)
        assert fusion.lexical_part + fusion.vector_part == pytest.approx(result.score)
        assert explanation.lexical is not None
        assert explanation.lexical.score == pytest.approx(result.bm25_score)
        assert explanation.vector is not None
        assert explanation.vector.score == pytest.approx(result.vector_score)
        assert explanation.rerank is None
        json.dumps(explanation.to_dict())


def test_weighted_parts_and_tree(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    explanation = hybrid.explain("python", "doc1", query_vector=[1.0, 0.0], alpha=0.25)
    fusion = explanation.fusion
    assert fusion is not None
    assert fusion.lexical_norm is not None
    assert fusion.lexical_part == pytest.approx(0.25 * fusion.lexical_norm)
    assert fusion.params["alpha"] == 0.25
    assert explanation.lexical_tree is not None
    assert explanation.lexical_tree.score == pytest.approx(explanation.lexical.score)  # type: ignore[union-attr]
    assert {"title", "content"} <= set(explanation.terms)
    text = str(explanation)
    assert "fusion (weighted)" in text
    assert "doc1" in text


def test_rrf_parts(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    explanation = hybrid.explain("python", "doc3", query_vector=[1.0, 0.0], method="rrf", rrf_k=10)
    fusion = explanation.fusion
    assert fusion is not None
    lexical, vector = explanation.lexical, explanation.vector
    assert lexical is not None
    assert vector is not None
    assert lexical.rank is not None
    assert vector.rank is not None
    assert fusion.lexical_part == pytest.approx(1 / (10 + lexical.rank))
    assert fusion.vector_part == pytest.approx(1 / (10 + vector.rank))
    assert fusion.params == {"rrf_k": 10}


def test_document_missing_from_one_list(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    explanation = hybrid.explain("rust", "doc1", query_vector=[1.0, 0.0])
    assert explanation.lexical is not None
    assert explanation.lexical.rank is None
    assert explanation.lexical.score == 0.0
    assert explanation.lexical_tree is not None
    assert not explanation.lexical_tree.matched
    assert explanation.vector is not None
    assert explanation.vector.rank == 0


def test_lexical_only_and_not_in_results(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    explanation = hybrid.explain("python", "doc4")
    assert explanation.vector is None
    assert explanation.fusion is None
    assert explanation.rank is None
    assert explanation.score is None
    assert not explanation.matched
    assert "not in the results" in str(explanation)
    found = hybrid.explain("python", "doc1")
    assert found.matched
    assert found.rank == 0


def test_unknown_document_raises(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    with pytest.raises(ValueError, match="Unknown document"):
        hybrid.explain("python", "nope")
    (tmp_path / "n").mkdir()
    native = _native_searcher(tmp_path / "n")
    with pytest.raises(ValueError, match="Unknown document"):
        native.explain("python", "99")


def test_rerank_stage(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path, reranker=GoldReranker())
    vector = [0.0, 1.0]
    results = hybrid.search("gold OR python", query_vector=vector, limit=3)
    for result in results:
        explanation = hybrid.explain("gold OR python", result.doc_id, query_vector=vector, limit=3)
        rerank = explanation.rerank
        assert rerank is not None
        assert rerank.reranked
        assert rerank.score == pytest.approx(result.score)
        assert explanation.rank == result.rank
        assert rerank.fused_score == pytest.approx(explanation.fusion.score)  # type: ignore[union-attr]
    assert "rerank: fused rank" in str(explanation)


def test_search_still_validates(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path)
    with pytest.raises(ValueError, match="fusion method"):
        hybrid.explain("python", "doc1", method="max")
    with pytest.raises(ValueError, match="alpha"):
        hybrid.search("python", alpha=2.0)


def test_query_terms_dedupes_and_decodes() -> None:
    class Fake:
        def iter_all_terms(self) -> Any:
            return iter([("a", b"x"), ("a", "x"), ("b", "y")])

    assert query_terms(Fake()) == {"a": ["x"], "b": ["y"]}


def test_explain_lexical(tmp_path: Any) -> None:
    schema = Schema(title=TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for title in ("blue car", "blue sky", "red car"):
            writer.add_document(title=title)
    with ix.searcher() as searcher:
        q = parse_query("blue", schema)
        explanation = explain_lexical(searcher, q, 1, doc_id="sky")
        assert explanation.doc_id == "sky"
        assert explanation.rank is not None
        assert explanation.score == pytest.approx(searcher.search(q)[explanation.rank].score)
        assert explain_lexical(searcher, q, 2).rank is None
        with pytest.raises(ValueError, match="42"):
            explain_lexical(searcher, q, 42)


def test_explain_lexical_ranks_within_the_filter() -> None:
    """With a filter, the rank is the one of the filtered search."""
    schema = Schema(title=TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for title in ("blue blue blue", "blue sky"):
            writer.add_document(title=title)
    with ix.searcher() as searcher:
        q = parse_query("blue", schema)
        assert explain_lexical(searcher, q, 1).rank == 1
        assert explain_lexical(searcher, q, 1, filter={1}).rank == 0


class _Source:
    name = "fake"

    def __init__(self) -> None:
        self._schema = Schema(title=TEXT(stored=True))

    def discover_schema(self) -> Schema:
        return self._schema

    def iter_documents(self) -> Any:
        return iter([{"title": "hello world"}, {"title": "hello"}])

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield list(self.iter_documents())

    def health_check(self) -> bool:
        return True


def test_application_explain(tmp_path: Any) -> None:
    app = SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path)))
    with pytest.raises(RuntimeError):
        app.explain("hello", 0)
    app.build()
    hits = app.search("hello")
    explanation = app.explain("hello", hits[1].docnum)
    assert isinstance(explanation, SearchExplanation)
    assert explanation.query == "hello"
    assert explanation.rank == 1
    assert explanation.score == pytest.approx(hits[1].score)
    app.close()


def test_fastapi_explain_and_offset() -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from whoosh_fastapi import create_app

    schema = Schema(title=TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for n in range(5):
            writer.add_document(title="word " * (n + 1))
    with TestClient(create_app(ix)) as client:
        full = client.post("/api/v1/search", json={"q": "word", "limit": 5}).json()
        page = client.post(
            "/api/v1/search", json={"q": "word", "limit": 2, "offset": 2, "explain": True}
        ).json()
        assert [h["docnum"] for h in page["hits"]] == [h["docnum"] for h in full["hits"][2:4]]
        assert page["offset"] == 2
        assert page["total"] == 5
        explanation = page["hits"][0]["explanation"]
        assert explanation["rank"] == 2
        assert explanation["lexical_tree"]["score"] == pytest.approx(page["hits"][0]["score"])
        assert "explanation" not in full["hits"][0]
        bad = client.post("/api/v1/search", json={"q": "word", "offset": -1})
        assert bad.status_code == 422


def test_query_expansion_in_hybrid_search(tmp_path: Any) -> None:
    from whoosh_modern.query_expansion import DictionaryExpander, QueryExpander

    plain = _provider_searcher(tmp_path / "plain")
    expander = QueryExpander(DictionaryExpander({"systems": ["python"]}), "content")
    expanded = _provider_searcher(tmp_path / "expanded", query_expander=expander)
    assert [r.doc_id for r in plain.search("content:systems")] == ["doc4"]
    ids = [r.doc_id for r in expanded.search("content:systems")]
    assert ids[0] == "doc4"
    assert "doc1" in ids

    explanation = expanded.explain("content:systems", "doc1")
    assert explanation.expansion is not None
    assert [t.term for t in explanation.expansion.added] == ["python"]
    assert explanation.terms["content"] == ["systems", "python"]
    assert explanation.rank is not None
    assert explanation.to_dict()["expansion"]["added"][0]["source"] == "dictionary"
    assert "expansion: python (dictionary" in str(explanation)
    assert plain.explain("content:systems", "doc4").expansion is None


def test_query_expander_constructor_argument(tmp_path: Any) -> None:
    from whoosh_modern.query_expansion import DictionaryExpander, QueryExpander

    base = _provider_searcher(tmp_path)
    expander = QueryExpander(DictionaryExpander({"zzz": ["yyy"]}), "content")
    hybrid = HybridSearcher(base._searcher, base._vector_provider, query_expander=expander)
    explanation = hybrid.explain("content:python", "doc1")
    assert explanation.expansion is not None
    assert explanation.expansion.added == []
    assert "no terms added" in str(explanation)


def test_reranked_document_cut_by_limit(tmp_path: Any) -> None:
    hybrid = _provider_searcher(tmp_path, reranker=GoldReranker())
    vector = [0.0, 1.0]
    kept = {r.doc_id for r in hybrid.search("gold OR python", vector, limit=1, rerank_top_n=4)}
    cut = next(d for d, *_ in DOCS if d not in kept and d != "doc4")
    explanation = hybrid.explain("gold OR python", cut, vector, limit=1, rerank_top_n=4)
    assert explanation.rerank is not None
    assert explanation.rerank.reranked
    assert explanation.rerank.score is None
    assert "cut after reranking" in str(explanation)
