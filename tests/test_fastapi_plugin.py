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


def _patch_search(monkeypatch, fn):
    import whoosh_fastapi

    monkeypatch.setattr(whoosh_fastapi, "_run_search", fn)


def _assert_error(resp, status, code):
    assert resp.status_code == status
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


def test_search_timeout_returns_504(monkeypatch):
    import time

    def slow(index, query, timelimit=None, **kwargs):
        time.sleep(1.0)
        return [], 0

    _patch_search(monkeypatch, slow)
    monkeypatch.setattr("whoosh_fastapi._TIMEOUT_GRACE", 0.0)
    client = _client(search_timeout=0.1)
    _assert_error(client.post("/api/v1/search", json={"q": "hello"}), 504, "search_timeout")


def test_search_timelimit_collector_returns_504(monkeypatch):
    from whoosh.searching import TimeLimit

    def raiser(index, query, timelimit=None, **kwargs):
        raise TimeLimit

    _patch_search(monkeypatch, raiser)
    _assert_error(_client().post("/api/v1/search", json={"q": "hello"}), 504, "search_timeout")


def test_search_with_and_without_timeout_real_path():
    for timeout in (None, 5.0):
        resp = _client(search_timeout=timeout).post("/api/v1/search", json={"q": "hello"})
        assert resp.status_code == 200
        assert resp.json()["hits"][0]["fields"]["title"] == "hello world"


def test_invalid_query_returns_400(monkeypatch):
    from whoosh.qparser.common import QueryParserError

    def bad(index, query, timelimit=None, **kwargs):
        raise QueryParserError("bad")

    _patch_search(monkeypatch, bad)
    _assert_error(_client().post("/api/v1/search", json={"q": "x"}), 400, "invalid_query")


def test_unknown_field_returns_400(monkeypatch):
    from whoosh.fields import UnknownFieldError

    def bad(index, query, timelimit=None, **kwargs):
        raise UnknownFieldError("nofield")

    _patch_search(monkeypatch, bad)
    _assert_error(_client().post("/api/v1/search", json={"q": "x"}), 400, "invalid_query")


@pytest.mark.parametrize("exc_name", ["IndexCorruptedError", "EmptyIndexError", "IndexError"])
def test_index_unavailable_returns_503(monkeypatch, exc_name):
    import whoosh.index as wi

    exc_cls = getattr(wi, exc_name)

    def broken(index, query, timelimit=None, **kwargs):
        raise exc_cls("segment missing /secret/path")

    _patch_search(monkeypatch, broken)
    resp = _client().post("/api/v1/search", json={"q": "x"})
    _assert_error(resp, 503, "index_unavailable")
    assert "secret" not in resp.text


def test_lock_error_returns_503(monkeypatch):
    from whoosh.index import LockError

    def locked(index, query, timelimit=None, **kwargs):
        raise LockError("held")

    _patch_search(monkeypatch, locked)
    _assert_error(_client().post("/api/v1/search", json={"q": "x"}), 503, "index_locked")


def test_unexpected_error_hides_details(monkeypatch, caplog):
    def boom(index, query, timelimit=None, **kwargs):
        raise RuntimeError("db password hunter2")

    _patch_search(monkeypatch, boom)
    resp = _client().post("/api/v1/search", json={"q": "x"})
    _assert_error(resp, 500, "internal_error")
    assert "hunter2" not in resp.text
    assert "Traceback" not in resp.text
    assert "hunter2" in caplog.text


def test_suggest_error_mapped():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from whoosh_fastapi import create_app

    ix = _make_index()
    ix.close = lambda: None  # type: ignore[method-assign]

    def _broken_searcher(*a, **k):
        from whoosh.index import IndexCorruptedError

        raise IndexCorruptedError("gone")

    ix.searcher = _broken_searcher  # type: ignore[method-assign]
    resp = TestClient(create_app(ix)).get("/api/v1/suggest?q=hel")
    _assert_error(resp, 503, "index_unavailable")


def test_auth_checked_before_search(monkeypatch):
    called = []

    def spy(index, query, timelimit=None, **kwargs):
        called.append(1)
        return [], 0

    _patch_search(monkeypatch, spy)
    client = _client(auth=_deny)
    assert client.post("/api/v1/search", json={"q": "x"}).status_code == 403
    assert not called


def test_search_covers_every_text_field():
    from fastapi.testclient import TestClient

    from whoosh.fields import ID, TEXT, Schema
    from whoosh.filedb.filestore import RamStorage
    from whoosh_fastapi import create_app

    ix = RamStorage().create_index(Schema(id=ID(stored=True), body=TEXT, title=TEXT))
    with ix.writer() as w:
        w.add_document(id="1", body="alpha", title="beta")
    client = TestClient(create_app(ix))
    for q in ("alpha", "beta"):
        assert client.post("/api/v1/search", json={"q": q}).json()["total"] == 1


def test_mount_serves_routes_under_prefix():
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from whoosh_fastapi import mount

    app = FastAPI()
    mount(app, _make_index())
    client = TestClient(app)
    assert client.get("/api/v1/health").status_code == 200
    assert client.post("/api/v1/search", json={"q": "hello"}).status_code == 200
    assert client.get("/api/v1/api/v1/health").status_code == 404



def test_http_connection_auth_guards_http_and_websocket():
    pytest.importorskip("fastapi")
    from fastapi import HTTPException
    from fastapi.requests import HTTPConnection
    from starlette.websockets import WebSocketDisconnect

    def key_auth(conn):
        if conn.headers.get("x-key") != "secret":
            raise HTTPException(status_code=401)

    # Set at runtime: the string annotation of this module cannot see a local import.
    key_auth.__annotations__ = {"conn": HTTPConnection, "return": None}
    client = _client(autocomplete=_provider(), auth=key_auth)
    ok = {"x-key": "secret"}
    assert client.get("/api/v1/autocomplete?q=ma", headers=ok).status_code == 200
    assert client.get("/api/v1/autocomplete?q=ma").status_code == 401
    with client.websocket_connect("/api/v1/autocomplete/ws", headers=ok) as ws:
        ws.send_json({"q": "mach"})
        assert "suggestions" in ws.receive_json()
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/v1/autocomplete/ws"):
        pass


def test_blocking_routes_run_off_the_event_loop():
    import asyncio

    loops = []

    class Provider:
        def search(self, q, limit=10):
            try:
                loops.append(asyncio.get_running_loop())
            except RuntimeError:
                loops.append(None)  # worker thread: no event loop here
            return []

    client = _client(autocomplete=Provider())
    assert client.get("/api/v1/autocomplete?q=ma").status_code == 200
    assert client.get("/api/v1/suggest?q=helo").status_code == 200
    assert loops == [None]


def test_openapi_version_is_the_package_version():
    pytest.importorskip("fastapi")
    from whoosh import __version_string__

    assert _client().get("/openapi.json").json()["info"]["version"] == __version_string__
