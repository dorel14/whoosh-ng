"""Authentication middleware and the loopback rule."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from whoosh_ng_studio import AuthMiddleware, LocalBackend, run
from whoosh_ng_studio.app import is_loopback


def _token_ok(conn: HTTPConnection) -> bool:
    return conn.headers.get("authorization") == "Bearer s3cret"


async def _ws(websocket: WebSocket) -> None:
    await websocket.accept()
    await websocket.send_text("hello")
    await websocket.close()


def _client() -> TestClient:
    app = Starlette(
        routes=[Route("/", lambda _r: PlainTextResponse("ok")), WebSocketRoute("/ws", _ws)]
    )
    app.add_middleware(AuthMiddleware, auth=_token_ok)
    return TestClient(app)


def test_http_without_credentials_gets_401() -> None:
    assert _client().get("/").status_code == 401


def test_http_with_credentials_passes() -> None:
    response = _client().get("/", headers={"authorization": "Bearer s3cret"})
    assert response.status_code == 200
    assert response.text == "ok"


def test_websocket_without_credentials_is_refused() -> None:
    with pytest.raises(WebSocketDisconnect) as info, _client().websocket_connect("/ws"):
        pass
    assert info.value.code == 1008


def test_websocket_with_credentials_passes() -> None:
    with _client().websocket_connect("/ws", headers={"authorization": "Bearer s3cret"}) as ws:
        assert ws.receive_text() == "hello"


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),
        ("192.168.1.10", False),
        ("studio.example", False),
    ],
)
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected


def test_run_refuses_network_host_without_auth() -> None:
    with pytest.raises(ValueError, match="needs auth"):
        run(LocalBackend.__new__(LocalBackend), host="0.0.0.0")
