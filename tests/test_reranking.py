"""Tests for the reranking package and the HybridSearcher reranker hook."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import pytest

from whoosh import fields
from whoosh.fields import TEXT
from whoosh.index import create_in
from whoosh_modern.reranking import BaseReranker, LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.vector.numpy_provider import NumpyProvider


class KeywordReranker(BaseReranker):
    """Score = number of occurrences of the keyword 'gold' in the document."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []
        self.closed = False

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        self.calls.append((query, list(documents)))
        return [float(d.count("gold")) for d in documents]

    def close(self) -> None:
        self.closed = True


class TestBaseReranker:
    def test_sorted_desc_with_input_index(self) -> None:
        out = KeywordReranker().rerank("q", ["a", "gold", "gold gold"])
        assert out == [(2, 2.0), (1, 1.0), (0, 0.0)]

    def test_top_k(self) -> None:
        out = KeywordReranker().rerank("q", ["a", "gold", "gold gold"], top_k=2)
        assert [i for i, _ in out] == [2, 1]

    def test_ties_keep_input_order(self) -> None:
        out = KeywordReranker().rerank("q", ["x", "y", "z"])
        assert [i for i, _ in out] == [0, 1, 2]

    def test_empty(self) -> None:
        r = KeywordReranker()
        assert r.rerank("q", []) == []
        assert r.calls == []

    def test_context_manager_closes(self) -> None:
        with KeywordReranker() as r:
            assert not r.closed
        assert r.closed

    def test_wrong_score_count_raises(self) -> None:
        class Bad(BaseReranker):
            def score(self, query: str, documents: Sequence[str]) -> list[float]:
                return [1.0]

        with pytest.raises(ValueError, match="scores for"):
            Bad().rerank("q", ["a", "b"])


@dataclass
class _FakeResult:
    index: int
    score: float


class _FakeModel:
    instances: list[_FakeModel] = []

    def __init__(self, model_name: str = "", **kwargs: Any) -> None:
        self.model_name = model_name
        self.kwargs = kwargs
        self.closed = False
        _FakeModel.instances.append(self)

    def rerank(self, query: str, documents: list[str]) -> list[_FakeResult]:
        # Returned sorted by score desc, so indexes differ from input order.
        res = [_FakeResult(i, float(len(d))) for i, d in enumerate(documents)]
        return sorted(res, key=lambda r: r.score, reverse=True)

    def close(self) -> None:
        self.closed = True


class _FakeModule:
    Reranker = _FakeModel


class TestLibEmbeddingReranker:
    def test_score_maps_back_to_input_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _FakeModel.instances.clear()
        monkeypatch.setitem(sys.modules, "libembedding", _FakeModule)
        r = LibEmbeddingReranker("my-model", threads=2)
        assert _FakeModel.instances == []  # lazy
        assert r.score("q", ["aa", "a", "aaaa"]) == [2.0, 1.0, 4.0]
        model = _FakeModel.instances[0]
        assert model.model_name == "my-model"
        assert model.kwargs == {"threads": 2}
        assert r.rerank("q", ["aa", "a", "aaaa"], top_k=1) == [(2, 4.0)]

    def test_close_calls_model_close(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _FakeModel.instances.clear()
        monkeypatch.setitem(sys.modules, "libembedding", _FakeModule)
        r = LibEmbeddingReranker()
        r.score("q", ["a"])
        r.close()
        assert _FakeModel.instances[0].closed
        r.close()  # idempotent

    def test_empty_does_not_load(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "libembedding", None)
        assert LibEmbeddingReranker().score("q", []) == []

    def test_import_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "libembedding", None)
        with pytest.raises(ImportError, match=r"pip install whoosh-ng\[libembedding\]"):
            LibEmbeddingReranker().score("q", ["a"])


def _build(tmp_path: Any, with_content: bool = True) -> tuple[Any, NumpyProvider]:
    idx_dir = tmp_path / "index"
    idx_dir.mkdir()
    schema = fields.Schema(id=TEXT(stored=True), body=TEXT, content=TEXT(stored=True))
    ix = create_in(str(idx_dir), schema)
    w = ix.writer()
    # BM25 would favour doc1 (more 'python'); the reranker favours doc3 (gold).
    w.add_document(id="doc1", body="python python python", content="python plain text")
    w.add_document(id="doc2", body="python python", content="python more text")
    w.add_document(id="doc3", body="python", content="python gold gold gold")
    if with_content:
        w.add_document(id="doc4", body="python", content="python gold")
    else:
        w.add_document(id="doc4", body="python")
    w.commit()
    provider = NumpyProvider()
    provider.add([(f"doc{i}", [1.0, 0.0]) for i in range(1, 5)])
    return ix.searcher(), provider


class TestHybridRerank:
    def test_none_keeps_old_behaviour(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        base = HybridSearcher(searcher, provider).search("python", [1.0, 0.0], limit=4)
        explicit = HybridSearcher(searcher, provider, reranker=None).search(
            "python", [1.0, 0.0], limit=4, rerank_top_n=2
        )
        assert [r.doc_id for r in base] == [r.doc_id for r in explicit]
        assert [r.score for r in base] == [r.score for r in explicit]

    def test_reranker_changes_order(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        hs = HybridSearcher(searcher, provider, reranker=rr)
        base = HybridSearcher(searcher, provider).search("python", [1.0, 0.0], limit=4)
        out = hs.search("python", [1.0, 0.0], limit=4)
        assert [r.doc_id for r in out] == ["doc3", "doc4", *[r.doc_id for r in out[2:]]]
        assert [r.doc_id for r in out] != [r.doc_id for r in base]
        assert out[0].score == 3.0
        assert out[1].score == 1.0
        assert [r.rank for r in out] == [0, 1, 2, 3]
        assert rr.calls[0][0] == "python"
        assert len(rr.calls[0][1]) == 4

    def test_rerank_top_n_widens_candidates(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        hs = HybridSearcher(searcher, provider, reranker=rr)
        out = hs.search("python", [1.0, 0.0], limit=1, rerank_top_n=4, vector_k=4)
        assert len(out) == 1
        assert out[0].doc_id == "doc3"
        assert len(rr.calls[0][1]) == 4

    def test_default_candidates_is_limit(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        out = HybridSearcher(searcher, provider, reranker=rr).search("python", [1.0, 0.0], limit=2)
        assert len(out) == 2
        assert len(rr.calls[0][1]) == 2

    def test_missing_field_kept_after_reranked(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path, with_content=False)
        rr = KeywordReranker()
        out = HybridSearcher(searcher, provider, reranker=rr).search("python", [1.0, 0.0], limit=4)
        ids = [r.doc_id for r in out]
        assert ids[0] == "doc3"
        assert ids[-1] == "doc4"
        assert len(rr.calls[0][1]) == 3
        assert [r.rank for r in out] == [0, 1, 2, 3]

    def test_custom_rerank_field(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        out = HybridSearcher(searcher, provider, reranker=rr, rerank_field="id").search(
            "python", [1.0, 0.0], limit=4
        )
        assert sorted(rr.calls[0][1]) == ["doc1", "doc2", "doc3", "doc4"]
        assert len(out) == 4

    def test_query_object_gives_its_terms_not_its_syntax(self, tmp_path: Any) -> None:
        from whoosh.query import Or, Term

        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        query = Or([Term("body", "python"), Term("body", "gold"), Term("content", "python")])
        HybridSearcher(searcher, provider, reranker=rr).search(query, [1.0, 0.0], limit=4)
        assert rr.calls[0][0] == "python gold"

    def test_rerank_query_overrides_the_query(self, tmp_path: Any) -> None:
        from whoosh.query import Term

        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        hs = HybridSearcher(searcher, provider, reranker=rr)
        hs.search(Term("body", "python"), [1.0, 0.0], limit=4, rerank_query="Python and gold?")
        hs.search("python", [1.0, 0.0], limit=4, rerank_query="original text")
        assert [call[0] for call in rr.calls] == ["Python and gold?", "original text"]

    def test_rerank_query_reaches_explain(self, tmp_path: Any) -> None:
        from whoosh.query import Term

        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        hs = HybridSearcher(searcher, provider, reranker=rr)
        hs.search_explained(Term("body", "python"), [1.0, 0.0], limit=4, rerank_query="gold")
        hs.explain(Term("body", "python"), "doc3", [1.0, 0.0], limit=4, rerank_query="gold")
        assert [call[0] for call in rr.calls] == ["gold", "gold"]

    def test_query_without_terms_falls_back_to_str(self, tmp_path: Any) -> None:
        from whoosh.query import Every

        searcher, provider = _build(tmp_path)
        rr = KeywordReranker()
        HybridSearcher(searcher, provider, reranker=rr).search(Every(), [1.0, 0.0], limit=4)
        assert rr.calls[0][0] == str(Every())

    def test_out_of_range_indexes_are_ignored(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        class _BadIndexModel(_FakeModel):
            def rerank(self, query: str, documents: list[str]) -> list[_FakeResult]:
                return [_FakeResult(1, 0.9), _FakeResult(5, 0.8), _FakeResult(-1, 0.7)]

        class _BadModule:
            Reranker = _BadIndexModel

        monkeypatch.setitem(sys.modules, "libembedding", _BadModule)
        with caplog.at_level("WARNING"):
            assert LibEmbeddingReranker().score("q", ["a", "b"]) == [0.0, 0.9]
        assert sum("ignored" in r.getMessage() for r in caplog.records) == 2

    def test_concurrent_first_calls_load_one_model(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import threading
        import time

        class _SlowModel(_FakeModel):
            def __init__(self, model_name: str = "", **kwargs: Any) -> None:
                time.sleep(0.05)  # widen the race window
                super().__init__(model_name, **kwargs)

        class _SlowModule:
            Reranker = _SlowModel

        _FakeModel.instances.clear()
        monkeypatch.setitem(sys.modules, "libembedding", _SlowModule)
        r = LibEmbeddingReranker()
        threads = [threading.Thread(target=r.score, args=("q", ["a"])) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(_FakeModel.instances) == 1


class TestRerankMinScore:
    def test_drops_low_scores(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        hs = HybridSearcher(searcher, provider, reranker=KeywordReranker())
        out = hs.search("python", [1.0, 0.0], limit=4, rerank_min_score=1.0)
        assert [r.doc_id for r in out] == ["doc3", "doc4"]
        assert [r.rank for r in out] == [0, 1]
        assert all(r.score >= 1.0 for r in out)

    def test_none_keeps_all(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        hs = HybridSearcher(searcher, provider, reranker=KeywordReranker())
        assert len(hs.search("python", [1.0, 0.0], limit=4, rerank_min_score=None)) == 4

    def test_not_reranked_tail_unaffected(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path, with_content=False)
        hs = HybridSearcher(searcher, provider, reranker=KeywordReranker())
        out = hs.search("python", [1.0, 0.0], limit=4, rerank_min_score=100.0)
        # doc4 has no content: it was not reranked, so it is kept.
        assert [r.doc_id for r in out] == ["doc4"]

    def test_ignored_without_reranker(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        out = HybridSearcher(searcher, provider).search(
            "python", [1.0, 0.0], limit=4, rerank_min_score=100.0
        )
        assert len(out) == 4

    def test_explain_marks_dropped_document(self, tmp_path: Any) -> None:
        searcher, provider = _build(tmp_path)
        hs = HybridSearcher(searcher, provider, reranker=KeywordReranker())
        exp = hs.explain("python", "doc1", [1.0, 0.0], limit=4, rerank_min_score=1.0)
        assert exp.rank is None
        assert exp.rerank is not None
        assert exp.rerank.reranked
