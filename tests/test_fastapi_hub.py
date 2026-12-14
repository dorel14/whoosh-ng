"""Tests for the multi-index FastAPI app (create_hub_app)."""

from __future__ import annotations

import time
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi import HTTPException
from fastapi.testclient import TestClient

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh_fastapi import create_hub_app
from whoosh_modern.searching.hub import SearchHub

URL = "/api/v1/multi-search"


def _index(docs: list[dict[str, Any]]) -> Index:
    schema = Schema(sku=ID(stored=True), name=TEXT(stored=True), brand=KEYWORD(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for doc in docs:
            writer.add_document(**doc)
    return ix


@pytest.fixture
def hub() -> SearchHub:
    hub = SearchHub()
    hub.register(
        "shop",
        _index(
            [
                {"sku": "s1", "name": "iphone case", "brand": "acme"},
                {"sku": "s2", "name": "iphone cable", "brand": "zeta"},
            ]
        ),
        weight=2.0,
    )
    hub.register("outlet", _index([{"sku": "o1", "name": "iphone case", "brand": "acme"}]))
    hub.create_collection("all", ["shop", "outlet"])
    return hub


def _client(hub: SearchHub, **kwargs: Any) -> TestClient:
    return TestClient(create_hub_app(hub, **kwargs))


def test_multi_search(hub: SearchHub) -> None:
    body = _client(hub).post(URL, json={"q": "iphone", "facets": ["brand"]}).json()
    assert body["total"] == 3
    assert body["counts"] == {"shop": 2, "outlet": 1}
    assert body["facets"] == {"brand": {"acme": 2, "zeta": 1}}
    assert body["errors"] == {}
    assert body["fusion"] == "rrf"
    assert body["hits"][0]["index"] == "shop"
    assert "explanation" not in body["hits"][0]


def test_multi_search_options(hub: SearchHub) -> None:
    client = _client(hub)
    body = client.post(
        URL, json={"q": "case", "indexes": ["outlet"], "explain": True, "fusion": "raw"}
    ).json()
    assert [hit["index"] for hit in body["hits"]] == ["outlet"]
    assert body["hits"][0]["explanation"]["score"] == pytest.approx(body["hits"][0]["raw_score"])
    body = client.post(URL, json={"q": "iphone", "collection": "all", "limit": 1}).json()
    assert len(body["hits"]) == 1


def test_list_indexes(hub: SearchHub) -> None:
    body = _client(hub).get("/api/v1/indexes").json()
    assert body["indexes"] == {"shop": 2.0, "outlet": 1.0}
    assert body["collections"] == {"all": ["shop", "outlet"]}


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        ({"q": "x", "indexes": ["nope"]}, 404, "unknown_index"),
        ({"q": "x", "collection": "nope"}, 404, "unknown_index"),
        ({"q": "x", "collection": "all", "indexes": ["shop"]}, 400, "invalid_request"),
        ({"q": "x", "weights": {"shop": -1}}, 400, "invalid_request"),
    ],
)
def test_request_errors(hub: SearchHub, payload: dict[str, Any], status: int, code: str) -> None:
    resp = _client(hub).post(URL, json=payload)
    assert resp.status_code == status
    assert resp.json() == {"error": {"code": code, "message": resp.json()["error"]["message"]}}


@pytest.mark.parametrize(
    "payload",
    [
        {"q": "x", "limit": 0},
        {"q": "x", "limit": 101},
        {"q": "x", "per_index_limit": 500},
        {"q": "x" * 1001},
        {"q": "x", "fusion": "best"},
    ],
)
def test_validation(hub: SearchHub, payload: dict[str, Any]) -> None:
    assert _client(hub).post(URL, json=payload).status_code == 422


def test_failing_index_reports_a_code(hub: SearchHub) -> None:
    class Broken:
        schema = Schema(name=TEXT)

        def searcher(self) -> Any:
            raise RuntimeError("secret path /data/broken")

    hub.register("broken", Broken())
    body = _client(hub).post(URL, json={"q": "iphone"}).json()
    assert body["errors"] == {"broken": "internal_error"}
    assert body["total"] == 3


def test_timeout(hub: SearchHub, monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*args: Any, **kwargs: Any) -> Any:
        time.sleep(0.5)

    monkeypatch.setattr(hub, "search", slow)
    resp = _client(hub, search_timeout=0.05).post(URL, json={"q": "iphone"})
    assert resp.status_code == 504
    assert resp.json()["error"]["code"] == "search_timeout"


def test_no_timeout(hub: SearchHub) -> None:
    assert _client(hub, search_timeout=None).post(URL, json={"q": "iphone"}).status_code == 200


def test_auth_guard(hub: SearchHub) -> None:
    def deny() -> None:
        raise HTTPException(status_code=401, detail="no")

    client = _client(hub, auth=deny)
    assert client.post(URL, json={"q": "iphone"}).status_code == 401
    assert client.get("/api/v1/indexes").status_code == 401
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_facet_keys_follow_json_and_sum_collisions() -> None:
    from whoosh_fastapi import _string_keys

    assert _string_keys({1: 2, "1": 3, None: 4, b"x": 1}) == {"1": 5, "null": 4, "x": 1}
    assert _string_keys({True: 1, "True": 2}) == {"True": 2, "true": 1}


def test_hub_weights_snapshot(hub: SearchHub) -> None:
    assert hub.weights() == {"shop": 2.0, "outlet": 1.0}
