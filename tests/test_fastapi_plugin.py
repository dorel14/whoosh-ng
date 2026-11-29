"""Tests for whoosh-fastapi plugin."""

from __future__ import annotations

import pytest


def test_fastapi_module_structure():
    """Test that whoosh_fastapi module has expected exports."""
    pytest.importorskip("fastapi")

    from whoosh_fastapi import create_app

    assert callable(create_app)


def test_fastapi_websocket_autocomplete():
    """Test that the WebSocket autocomplete endpoint is registered."""
    pytest.importorskip("fastapi")

    from whoosh_fastapi import create_app

    app = create_app(None)  # type: ignore[arg-type]

    routes = [route.path for route in app.routes]  # type: ignore[attr-defined]
    assert "/api/v1/autocomplete/ws" in routes


def _make_index():
    import tempfile

    from whoosh import fields
    from whoosh.index import create_in

    ix = create_in(tempfile.mkdtemp(), fields.Schema(title=fields.TEXT(stored=True)))
    with ix.writer() as w:
        w.add_document(title="hello world")
    return ix


def _deny() -> None:
    from fastapi import HTTPException

    raise HTTPException(status_code=403, detail="nope")


def _provider():
    from whoosh_modern.autocomplete.factory import create_autocomplete

    provider = create_autocomplete("inverted")
    provider.add(["machine learning", "machine vision", "hello world"])
    return provider


def _client(**kwargs):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from whoosh_fastapi import create_app

    return TestClient(create_app(_make_index(), **kwargs))


def test_auth_protects_routes_but_not_health():
    client = _client(auth=_deny)
    assert client.get("/api/v1/health").status_code == 200
    assert client.post("/api/v1/search", json={"q": "hello"}).status_code == 403
    assert client.get("/api/v1/autocomplete?q=a").status_code == 403
    assert client.get("/api/v1/suggest?q=a").status_code == 403


def test_auth_accepts():
    client = _client(auth=lambda: None)
    assert client.post("/api/v1/search", json={"q": "hello"}).status_code == 200


def test_limit_clamp_and_query_length():
    client = _client(max_limit=5)
    assert client.post("/api/v1/search", json={"q": "hello", "limit": 5}).status_code == 200
    assert client.post("/api/v1/search", json={"q": "hello", "limit": 6}).status_code == 422
    assert client.post("/api/v1/search", json={"q": "hello", "limit": 0}).status_code == 422
    assert client.post("/api/v1/search", json={"q": "a" * 1001}).status_code == 422
    assert client.get("/api/v1/autocomplete?q=a&limit=6").status_code == 422
    assert client.get("/api/v1/suggest?q=" + "a" * 1001).status_code == 422


def test_websocket_autocomplete_roundtrip():
    client = _client(autocomplete=_provider(), max_limit=20)
    with client.websocket_connect("/api/v1/autocomplete/ws") as ws:
        ws.send_json({"q": "mach"})
        assert any("machine" in s for s in ws.receive_json()["suggestions"])
        ws.send_json({"q": "mach", "limit": 99})
        assert "error" in ws.receive_json()
        ws.send_json({"q": "mach", "limit": "x"})
        assert "error" in ws.receive_json()


def test_websocket_auth_rejects():
    from starlette.websockets import WebSocketDisconnect

    client = _client(autocomplete=_provider(), auth=_deny)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/v1/autocomplete/ws"):
        pass
