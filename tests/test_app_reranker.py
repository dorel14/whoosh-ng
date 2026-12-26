"""Tests for the reranker wired into ``SearchApplication``, the config block and the HTTP route.

Uses a keyword-scoring fake reranker and a NumpyProvider: no model, no network.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from pydantic import ValidationError

pytest.importorskip("numpy")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from whoosh.fields import ID, TEXT, Schema
from whoosh_fastapi import create_app
from whoosh_modern import SearchApplication
from whoosh_modern.config.engine import ConfigEngine
from whoosh_modern.config.engines import RerankingEngine
from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.reranking import (
    BaseReranker,
    CachingReranker,
    ChunkedReranker,
    LibEmbeddingReranker,
)
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    {"id": "doc1", "title": "python search", "content": "python is great"},
    {"id": "doc2", "title": "java search", "content": "java is verbose"},
    {"id": "doc3", "title": "python java", "content": "both languages java java"},
    {"id": "doc4", "title": "rust", "content": "systems language"},
]
VECTORS = {"doc1": [1.0, 0.0], "doc2": [0.0, 1.0], "doc3": [0.707, 0.707], "doc4": [0.6, 0.8]}


class _Source:
    name = "fake"

    def discover_schema(self) -> Schema:
        return Schema(id=ID(stored=True), title=TEXT(stored=True), content=TEXT(stored=True))

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter(DOCS)

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        yield list(DOCS)

    def health_check(self) -> bool:
        return True


class _Embedder:
    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0]


class _JavaReranker(BaseReranker):
    """Scores a document by the number of 'java' words."""

    def __init__(self) -> None:
        self.calls = 0

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        self.calls += 1
        return [float(d.split().count("java")) for d in documents]


def _application(tmp_path: Any, reranker: BaseReranker | None, **kwargs: Any) -> SearchApplication:
    provider = NumpyProvider()
    application = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        vector_provider=provider,
        embedding_provider=_Embedder(),
        reranker=reranker,
        **kwargs,
    )
    application.build()
    provider.add(list(VECTORS.items()))
    return application


@pytest.fixture
def application(tmp_path: Any) -> Iterator[SearchApplication]:
    app = _application(tmp_path, _JavaReranker())
    yield app
    app.close()


def _ids(results: Any) -> list[str]:
    return [r.doc_id for r in results]


# -- constructor wiring -------------------------------------------------------


def test_reranker_property(application: SearchApplication, tmp_path: Any) -> None:
    assert isinstance(application.reranker, _JavaReranker)
    plain = _application(tmp_path / "plain", None)
    try:
        assert plain.reranker is None
    finally:
        plain.close()


def test_rerank_changes_order(application: SearchApplication) -> None:
    plain = _ids(application.hybrid_search("python OR java", limit=4, rerank=False))
    reranked = _ids(application.hybrid_search("python OR java", limit=4))
    assert reranked[0] == "doc3"  # two 'java' words
    assert plain != reranked


def test_rerank_false_skips_reranker(application: SearchApplication) -> None:
    reranker = application.reranker
    application.hybrid_search("python", rerank=False, rerank_top_n=3, rerank_min_score=5.0)
    assert reranker.calls == 0  # type: ignore[union-attr]


def test_rerank_true_without_reranker_raises(tmp_path: Any) -> None:
    app = _application(tmp_path, None)
    try:
        with pytest.raises(ValueError, match="reranker"):
            app.hybrid_search("python", rerank=True)
        # options are ignored without a reranker
        assert app.hybrid_search("python", rerank_top_n=2, rerank_min_score=1.0)
    finally:
        app.close()


def test_rerank_min_score_filters(application: SearchApplication) -> None:
    results = application.hybrid_search("python OR java", limit=4, rerank_min_score=1.0)
    assert set(_ids(results)) == {"doc2", "doc3"}


def test_rerank_top_n_limits_candidates(application: SearchApplication) -> None:
    application.hybrid_search("python OR java", limit=1, rerank_top_n=4)
    assert application.reranker.calls == 1  # type: ignore[union-attr]


def test_explanation_has_rerank_stage(application: SearchApplication) -> None:
    pairs = application.hybrid_search_explained("python OR java", limit=4)
    top, explanation = pairs[0]
    assert top.doc_id == "doc3"
    assert explanation.rerank is not None
    assert explanation.rerank.reranked is True
    assert explanation.rerank.score == top.score == 2.0
    assert "rerank" in explanation.to_dict()


def test_no_rerank_stage_without_reranker(tmp_path: Any) -> None:
    app = _application(tmp_path, None)
    try:
        _, explanation = app.hybrid_search_explained("python", limit=2)[0]
        assert explanation.rerank is None
    finally:
        app.close()


def test_rerank_field_argument(tmp_path: Any) -> None:
    reranker = _JavaReranker()
    app = _application(tmp_path, reranker, rerank_field="title")
    try:
        results = app.hybrid_search("python OR java", limit=4)
        assert reranker.calls == 1
        assert _ids(results)[0] == "doc3"  # title "python java": one 'java'
    finally:
        app.close()


# -- config block -------------------------------------------------------------


def _fake_libembedding(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    created: list[tuple[Any, ...]] = []

    class _Reranker:
        def __init__(self, name: str, **kwargs: Any) -> None:
            created.append((name, kwargs))

        def rerank(self, query: str, documents: list[str]) -> list[Any]:
            return [types.SimpleNamespace(index=i, score=float(i)) for i in range(len(documents))]

    module = types.ModuleType("libembedding")
    module.Reranker = _Reranker  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "libembedding", module)
    return created


def _engine(**reranking: Any) -> RerankingEngine:
    return RerankingEngine(WhooshNGConfig(reranking=reranking))


def test_no_block_no_reranker() -> None:
    assert RerankingEngine(WhooshNGConfig()).build() is None


def test_block_builds_libembedding_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    created = _fake_libembedding(monkeypatch)
    reranker = _engine(
        model="m",
        batch_size=8,
        max_length=256,
        quantization="int8",
        threads=2,
        backend="llamacpp",
        top_n=20,
        min_score=0.1,
    ).build()
    assert isinstance(reranker, LibEmbeddingReranker)
    assert reranker.score("q", ["a", "b"]) == [0.0, 1.0]
    assert created == [
        (
            "m",
            {
                "batch_size": 8,
                "max_length": 256,
                "quantization": "int8",
                "threads": 2,
                "backend": "llamacpp",
            },
        )
    ]


def test_defaults_do_not_forward_unset_options(monkeypatch: pytest.MonkeyPatch) -> None:
    created = _fake_libembedding(monkeypatch)
    _engine().build().score("q", ["a"])
    assert created == [("BAAI/bge-reranker-base", {})]


def test_missing_extra_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "libembedding", None)  # import raises ImportError
    with pytest.raises(ImportError, match=r"whoosh-ng\[libembedding\]"):
        _engine().build()


def test_cache_wraps_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    created = _fake_libembedding(monkeypatch)
    reranker = _engine(cache=True).build()
    assert isinstance(reranker, CachingReranker)
    first = reranker.score("q", ["a", "b"])
    assert reranker.score("q", ["a", "b"]) == first
    assert len(created) == 1


def test_cache_uses_cache_block_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_libembedding(monkeypatch)
    config = WhooshNGConfig(reranking={"cache": True}, cache={"backend": "memory", "ttl": 30})
    reranker = RerankingEngine(config).build()
    assert isinstance(reranker, CachingReranker)
    assert reranker._ttl == 30


def test_chunk_wraps_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_libembedding(monkeypatch)
    reranker = _engine(
        chunk={"max_words": 4, "overlap": 1, "aggregate": "mean"}, cache=True
    ).build()
    assert isinstance(reranker, ChunkedReranker)
    assert isinstance(reranker._reranker, CachingReranker)
    assert reranker.score("q", ["one two three four five six seven"])


@pytest.mark.parametrize(
    "block",
    [
        {"provider": "cohere"},
        {"unknown": 1},
        {"batch_size": 0},
        {"max_length": -1},
        {"top_n": 0},
        {"chunk": {"max_words": 0}},
        {"chunk": {"max_words": 4, "overlap": 4}},
        {"chunk": {"aggregate": "min"}},
        {"chunk": {"bogus": 1}},
    ],
)
def test_invalid_block(block: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        WhooshNGConfig(reranking=block)


def test_config_engine_wires_reranker(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    _fake_libembedding(monkeypatch)
    csv = tmp_path / "d.csv"
    csv.write_text("id,content\n1,a cat\n2,a dog\n", encoding="utf-8")
    engine = ConfigEngine()
    engine.merge(
        {
            "data_source": {"type": "csv", "path": str(csv), "id_field": "id"},
            "storage": {"type": "file", "path": str(tmp_path / "idx")},
            "fields": {
                "id": {"type": "id", "stored": True},
                "content": {"type": "text", "stored": True},
            },
            "reranking": {"top_n": 7, "min_score": 0.5, "field": "content"},
        }
    )
    application = engine.build()
    assert isinstance(application.reranker, LibEmbeddingReranker)
    kwargs: dict[str, Any] = {}
    assert application._resolve_reranker(kwargs) is application.reranker
    assert kwargs == {"rerank_top_n": 7, "rerank_min_score": 0.5}
    explicit: dict[str, Any] = {"rerank_top_n": 3}
    application._resolve_reranker(explicit)
    assert explicit["rerank_top_n"] == 3


# -- HTTP ---------------------------------------------------------------------

URL = "/api/v1/hybrid-search"


def _client(application: SearchApplication) -> TestClient:
    return TestClient(create_app(application.index, application=application))


def test_http_reranks_by_default(application: SearchApplication) -> None:
    with _client(application) as client:
        hits = client.post(URL, json={"q": "python OR java", "limit": 4}).json()["hits"]
    assert hits[0]["id"] == "doc3"


def test_http_rerank_false(application: SearchApplication) -> None:
    with _client(application) as client:
        response = client.post(URL, json={"q": "python", "rerank": False})
    assert response.status_code == 200
    assert application.reranker.calls == 0  # type: ignore[union-attr]


def test_http_min_score_and_top_n(application: SearchApplication) -> None:
    body = {"q": "python OR java", "limit": 4, "rerank_top_n": 4, "rerank_min_score": 1.0}
    with _client(application) as client:
        hits = client.post(URL, json=body).json()["hits"]
    assert {h["id"] for h in hits} == {"doc2", "doc3"}


def test_http_explain_shows_rerank(application: SearchApplication) -> None:
    with _client(application) as client:
        hits = client.post(URL, json={"q": "python OR java", "explain": True}).json()["hits"]
    assert hits[0]["explanation"]["rerank"]["reranked"] is True


def test_http_rerank_unavailable(tmp_path: Any) -> None:
    app = _application(tmp_path, None)
    try:
        with _client(app) as client:
            response = client.post(URL, json={"q": "python", "rerank": True})
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "rerank_unavailable"
            assert client.post(URL, json={"q": "python"}).status_code == 200
    finally:
        app.close()


@pytest.mark.parametrize(
    "extra",
    [{"rerank_top_n": 0}, {"rerank_top_n": -1}, {"rerank": "maybe"}, {"rerank_min_score": "x"}],
)
def test_http_validation(application: SearchApplication, extra: dict[str, Any]) -> None:
    with _client(application) as client:
        assert client.post(URL, json={"q": "python", **extra}).status_code == 422


# -- per-stage channels (Search Studio, G1) ---------------------------------------


def test_channels_list_only_the_stages_that_found_the_document(
    application: SearchApplication,
) -> None:
    results = {r.doc_id: r for r in application.hybrid_search("python", rerank=False, limit=4)}
    # doc1 and doc3 contain "python": found by the text search; doc2 is not.
    assert "lexical" in results["doc1"].channels
    assert "lexical" in results["doc3"].channels
    assert "lexical" not in results["doc2"].channels
    assert results["doc2"].bm25_score == 0.0  # legacy field: 0.0 means "absent" here
    for result in results.values():
        assert "vector" in result.channels
        assert "rerank" not in result.channels
        assert result.channels["fusion"].score == result.score
        assert result.channels["fusion"].rank == result.rank
    lexical_ranks = sorted(
        r.channels["lexical"].rank for r in results.values() if "lexical" in r.channels
    )
    assert lexical_ranks == [0, 1]


def test_channels_keep_the_fused_score_when_reranked(application: SearchApplication) -> None:
    results = application.hybrid_search("java", rerank=True, limit=4)
    reranked = [r for r in results if "rerank" in r.channels]
    assert reranked
    for result in reranked:
        assert result.channels["rerank"].score == result.score
        assert "fusion" in result.channels  # the score before reranking stays visible
    # doc3 has the most "java" words: first for the reranker.
    best = min(reranked, key=lambda r: r.channels["rerank"].rank)
    assert best.doc_id == "doc3"
