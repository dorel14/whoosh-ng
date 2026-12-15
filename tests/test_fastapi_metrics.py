"""Tests for the opt-in ``/metrics`` route of :func:`whoosh_fastapi.create_app`."""

from __future__ import annotations

import sys
import tempfile
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import HTTPException
from fastapi.testclient import TestClient

from whoosh import fields
from whoosh.index import create_in
from whoosh_fastapi import create_app


def _index() -> Any:
    ix = create_in(tempfile.mkdtemp(), fields.Schema(title=fields.TEXT(stored=True)))
    with ix.writer() as w:
        w.add_document(title="hello world")
    return ix


def _deny() -> None:
    raise HTTPException(status_code=403, detail="nope")


def test_no_metrics_route_by_default() -> None:
    client = TestClient(create_app(_index()))
    assert client.get("/metrics").status_code == 404


def test_missing_prometheus_client_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "prometheus_client", None)
    with pytest.raises(ImportError, match="metrics"):
        create_app(_index(), metrics=True)


class TestWithPrometheus:
    @pytest.fixture(autouse=True)
    def _needs_prometheus(self) -> None:
        pytest.importorskip("prometheus_client")

    @staticmethod
    def _registry() -> Any:
        from prometheus_client import CollectorRegistry

        return CollectorRegistry()

    def test_metrics_text_format_and_search_counter(self) -> None:
        client = TestClient(create_app(_index(), metrics=True, metrics_registry=self._registry()))
        assert client.post("/api/v1/search", json={"q": "hello"}).status_code == 200
        assert client.post("/api/v1/search", json={"q": "hello"}).status_code == 200
        response = client.get("/metrics")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        assert "whoosh_searches_total 2.0" in response.text

    def test_error_responses_not_counted(self) -> None:
        client = TestClient(create_app(_index(), metrics=True, metrics_registry=self._registry()))
        assert client.post("/api/v1/search", json={"q": "a", "limit": 0}).status_code == 422
        assert "whoosh_searches_total 0.0" in client.get("/metrics").text

    def test_auth_guards_metrics(self) -> None:
        app = create_app(_index(), metrics=True, metrics_registry=self._registry(), auth=_deny)
        client = TestClient(app)
        assert client.get("/metrics").status_code == 403
        assert client.get("/api/v1/health").status_code == 200
