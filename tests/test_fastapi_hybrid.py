"""Tests for the ``/hybrid-search`` route of the FastAPI app.

Uses a fake embedding provider and a NumpyProvider: no network, no model.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Sequence
from typing import Any

import pytest

pytest.importorskip("numpy")
pytest.importorskip("fastapi")

from fastapi import HTTPException
from fastapi.testclient import TestClient

from whoosh.fields import ID, TEXT, Schema
from whoosh_fastapi import create_app
from whoosh_modern import SearchApplication
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    {"id": "doc1", "title": "python search", "content": "python is great"},
    {"id": "doc2", "title": "java search", "content": "java is verbose"},
    {"id": "doc3", "title": "python java", "content": "both languages"},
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
    """Maps every query to the "python" direction."""

    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0]


def _application(
    tmp_path: Any, *, embedder: bool = True, vectors: bool = True
) -> SearchApplication:
    provider = NumpyProvider() if vectors else None
    application = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        vector_provider=provider,
        embedding_provider=_Embedder() if embedder else None,
    )
    application.build()
    if provider is not None:
        provider.add(list(VECTORS.items()))
    return application


@pytest.fixture
def application(tmp_path: Any) -> Iterator[SearchApplication]:
    app = _application(tmp_path)
    yield app
    app.close()


def _client(application: SearchApplication, **kwargs: Any) -> TestClient:
    return TestClient(create_app(application.index, application=application, **kwargs))


URL = "/api/v1/hybrid-search"


def test_happy_path(application: SearchApplication) -> None:
    with _client(application) as client:
        response = client.post(URL, json={"q": "python", "limit": 3})
    assert response.status_code == 200
    body = response.json()
    assert body["method"] == "weighted"
    assert body["limit"] == 3
    assert body["total"] == len(body["hits"]) <= 3
    top = body["hits"][0]
    assert top["id"] == "doc1"
    assert top["rank"] == 0
    assert top["fields"]["title"] == "python search"
    assert {"score", "bm25_score", "vector_score"} <= set(top)
    assert "explanation" not in top
    scores = [hit["score"] for hit in body["hits"]]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("method", ["weighted", "rrf"])
def test_explain_payload(application: SearchApplication, method: str) -> None:
    with _client(application) as client:
        body = client.post(
            URL, json={"q": "python OR java", "method": method, "explain": True}
        ).json()
    assert body["hits"]
    for hit in body["hits"]:
        explanation = hit["explanation"]
        assert explanation["doc_id"] == hit["id"]
        assert explanation["rank"] == hit["rank"]
        assert explanation["score"] == pytest.approx(hit["score"])
        assert explanation["lexical"]["score"] == pytest.approx(hit["bm25_score"])
        assert explanation["vector"]["score"] == pytest.approx(hit["vector_score"])
        assert explanation["lexical_tree"] is not None
        fusion = explanation["fusion"]
        assert fusion["method"] == method
        assert fusion["lexical_part"] + fusion["vector_part"] == pytest.approx(hit["score"])
        assert explanation["rerank"] is None


def test_explicit_query_vector(tmp_path: Any) -> None:
    app = _application(tmp_path, embedder=False)
    try:
        with _client(app) as client:
            toward_java = client.post(
                URL, json={"q": "search", "query_vector": [0.0, 1.0], "method": "rrf"}
            ).json()
            toward_python = client.post(
                URL, json={"q": "search", "query_vector": [1.0, 0.0], "method": "rrf"}
            ).json()
    finally:
        app.close()
    assert toward_java["hits"][0]["id"] == "doc2"
    assert toward_python["hits"][0]["id"] == "doc1"


def test_fields_and_group(application: SearchApplication) -> None:
    with _client(application) as client:
        body = client.post(
            URL, json={"q": "python java", "fields": ["title"], "group": "or"}
        ).json()
    assert {"doc1", "doc2", "doc3"} <= {hit["id"] for hit in body["hits"]}


def test_expand_without_expansion_is_ignored(application: SearchApplication) -> None:
    # Regression: ``expand`` used to reach Searcher.search() when no
    # query_expansion block was configured.
    hits = application.hybrid_search("python", expand=True)
    assert hits[0].doc_id == "doc1"
    with _client(application) as client:
        response = client.post(URL, json={"q": "python", "expand": True})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"q": ""},
        {},
        {"q": "python", "method": "bogus"},
        {"q": "python", "alpha": 1.5},
        {"q": "python", "group": "xor"},
        {"q": "python", "query_vector": []},
        {"q": "python", "limit": 0},
        {"q": "python", "limit": 101},
        {"q": "python", "fields": []},
        {"q": "python", "fields": ["nope"]},
        {"q": "x" * 1001},
    ],
)
def test_validation_errors(application: SearchApplication, payload: dict[str, Any]) -> None:
    with _client(application) as client:
        assert client.post(URL, json=payload).status_code == 422


def test_unknown_field_among_valid_ones(tmp_path: Any) -> None:
    app = _application(tmp_path)
    try:
        with _client(app) as client:
            response = client.post(URL, json={"q": "python", "fields": ["id", "ghost"]})
        assert response.status_code == 422
        assert "ghost" in response.json()["detail"]
    finally:
        app.close()


def test_no_vector_provider(tmp_path: Any) -> None:
    app = _application(tmp_path, vectors=False)
    try:
        with _client(app) as client:
            response = client.post(URL, json={"q": "python"})
        assert response.status_code == 400
        assert response.json() == {
            "error": {
                "code": "vector_search_unavailable",
                "message": "Hybrid search needs a vector provider",
            }
        }
    finally:
        app.close()


def test_no_embedding_provider_and_no_query_vector(tmp_path: Any) -> None:
    app = _application(tmp_path, embedder=False)
    try:
        with _client(app) as client:
            response = client.post(URL, json={"q": "python"})
    finally:
        app.close()
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "query_vector_required"


def test_wrong_vector_size_is_a_400(application: SearchApplication) -> None:
    with _client(application) as client:
        response = client.post(URL, json={"q": "python", "query_vector": [1.0, 0.0, 0.0]})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


def test_auth_guard(application: SearchApplication) -> None:
    def auth() -> None:
        raise HTTPException(status_code=401, detail="no")

    with _client(application, auth=auth) as client:
        assert client.post(URL, json={"q": "python"}).status_code == 401


def test_route_absent_without_application(application: SearchApplication) -> None:
    with TestClient(create_app(application.index)) as client:
        assert client.post(URL, json={"q": "python"}).status_code == 404
        assert client.post("/api/v1/search", json={"q": "python"}).status_code == 200


def test_custom_prefix(application: SearchApplication) -> None:
    with _client(application, prefix="/x") as client:
        assert client.post("/x/hybrid-search", json={"q": "python"}).status_code == 200


class _SlowEmbedder:
    """Embeds after a delay."""

    def __init__(self, delay: float) -> None:
        self.delay = delay

    def embed(self, text: str) -> Sequence[float]:
        time.sleep(self.delay)
        return [1.0, 0.0]


def test_timeout_stops_the_worker(tmp_path: Any) -> None:
    application = _application(tmp_path)
    application._embedding_provider = _SlowEmbedder(0.3)
    with _client(application, search_timeout=0.1) as client:
        started = time.monotonic()
        response = client.post(URL, json={"q": "python"})
        elapsed = time.monotonic() - started
    application.close()
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "search_timeout"
    # The inner deadline fired after the embedding: the worker raised
    # TimeLimit instead of running the text and vector searches.
    assert elapsed < 1.0


def test_timelimit_raises_once_spent(tmp_path: Any) -> None:
    from whoosh.searching import TimeLimit

    application = _application(tmp_path)
    application._embedding_provider = _SlowEmbedder(0.2)
    try:
        with pytest.raises(TimeLimit):
            application.hybrid_search("python", timelimit=0.05)
        assert application.hybrid_search("python", timelimit=5.0)
    finally:
        application.close()


def test_explained_keeps_stale_vector_hits(application: SearchApplication) -> None:
    application.vector_provider.add([("gone", [1.0, 0.0])])
    plain = application.hybrid_search("python", limit=10)
    pairs = application.hybrid_search_explained("python", limit=10)
    assert [r.doc_id for r in plain] == [r.doc_id for r, _ in pairs]
    stale = next(e for r, e in pairs if r.doc_id == "gone")
    assert stale.lexical_tree is None
    with _client(application) as client:
        hits = client.post(URL, json={"q": "python", "limit": 10, "explain": True}).json()["hits"]
    assert [h["rank"] for h in hits] == list(range(len(hits)))  # no gap


def test_metrics_count_successes_only(application: SearchApplication) -> None:
    prometheus = pytest.importorskip("prometheus_client")
    registry = prometheus.CollectorRegistry()
    with _client(application, metrics=True, metrics_registry=registry) as client:
        assert client.post(URL, json={"q": "python"}).status_code == 200
        assert client.post(URL, json={"q": "python", "query_vector": [1.0]}).status_code == 400
        text = client.get("/metrics").text
    counts = [line for line in text.splitlines() if line.startswith("whoosh_searches_total")]
    assert counts
    assert all(line.endswith(" 1.0") for line in counts)


def test_hybrid_search_explained_matches_explain(application: SearchApplication) -> None:
    pairs = application.hybrid_search_explained("python OR java", limit=4)
    assert pairs
    for result, explanation in pairs:
        assert explanation.rank == result.rank
        assert explanation.score == pytest.approx(result.score)


def test_hits_carry_the_channels_that_scored_them(application: SearchApplication) -> None:
    client = TestClient(create_app(application.index, application=application))
    hits = client.post("/api/v1/hybrid-search", json={"q": "python", "limit": 4}).json()["hits"]
    by_id = {hit["id"]: hit for hit in hits}
    assert set(by_id["doc1"]["channels"]) == {"lexical", "vector", "fusion"}
    assert "lexical" not in by_id["doc2"]["channels"]
    assert by_id["doc1"]["channels"]["fusion"] == {
        "score": by_id["doc1"]["score"],
        "rank": by_id["doc1"]["rank"],
    }
