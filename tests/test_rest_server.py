"""The REST source against a real HTTP server, with the habits of real APIs."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from whoosh_modern.data_sources import rest
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.registry import get_registry
from whoosh_modern.data_sources.rest import RESTSource, find_document_lists
from whoosh_modern.datasets import DatasetError, SourceRef
from whoosh_modern.exceptions import DataSourceError

DOCS = [{"id": n, "name": f"item {n}"} for n in range(25)]
Answer = tuple[int, dict[str, str], Any]


class Api:
    """A server whose answers are given by ``routes`` (path -> function of the query)."""

    def __init__(self) -> None:
        self.routes: dict[str, Callable[[dict[str, str], Any], Answer]] = {}
        self.calls: list[str] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                api.calls.append(self.path)
                parts = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(parts.query).items()}
                status, headers, body = api.routes[parts.path](query, self.headers)
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def api() -> Iterator[Api]:
    made = Api()
    yield made
    made.server.shutdown()
    made.server.server_close()


def _ids(source: RESTSource) -> list[int]:
    return [doc["id"] for doc in source.iter_documents()]


def _slice(start: int, size: int) -> list[dict[str, Any]]:
    return DOCS[start : start + size]


def test_a_list_at_the_root_and_a_query_in_the_url(api: Api) -> None:
    api.routes["/docs"] = lambda q, h: (200, {}, _slice((int(q["page"]) - 1) * 10, 10))
    source = RESTSource(f"{api.url}/docs?active=1", params={"sort": "id"}, pagination="page")
    source.page_size = 10
    assert _ids(source) == list(range(25))
    assert api.calls[0] == "/docs?active=1&sort=id&page=1&size=10"


def test_a_server_that_caps_the_page_size(api: Api) -> None:
    api.routes["/docs"] = lambda q, h: (200, {}, {"data": _slice(int(q["start"]), 7)})
    source = RESTSource(f"{api.url}/docs", pagination="offset", page_size=100, offset_param="start")
    assert _ids(source) == list(range(25))


def test_the_end_said_with_a_404(api: Api) -> None:
    def answer(query: dict[str, str], _headers: Any) -> Answer:
        found = _slice(int(query["p"]) * 5, 5)
        return (200, {}, {"count": 25, "results": found}) if found else (404, {}, {"detail": "no"})

    api.routes["/docs"] = answer
    source = RESTSource(
        f"{api.url}/docs", pagination="page", page_size=5, page_param="p", first_page=0
    )
    assert _ids(source) == list(range(25))
    assert source.document_count() == 25
    api.routes["/docs"] = lambda q, h: (404, {}, {})
    with pytest.raises(DataSourceError, match="404"):
        _ids(source)  # on the first page, it is an error


def test_a_server_that_ignores_the_page(api: Api) -> None:
    api.routes["/docs"] = lambda q, h: (200, {}, DOCS)
    assert _ids(RESTSource(f"{api.url}/docs", pagination="page", page_size=25)) == list(range(25))
    api.routes["/docs"] = lambda q, h: (200, {}, {"total": 80, "data": DOCS})
    with pytest.raises(DataSourceError, match="same page again"):
        _ids(RESTSource(f"{api.url}/docs", pagination="page", page_size=25))


@pytest.mark.parametrize("way", ["header", "body", "odata"])
def test_links_to_the_next_page(api: Api, way: str) -> None:
    def answer(query: dict[str, str], _headers: Any) -> Answer:
        start = int(query.get("start", 0))
        more = start + 10 < 25
        link = f"/docs?start={start + 10}"
        if way == "header":
            return 200, {"Link": f'<{link}>; rel="next"'} if more else {}, _slice(start, 10)
        name = {"body": "next", "odata": "@odata.nextLink"}[way]
        return 200, {}, {"value": _slice(start, 10), name: link if more else None}

    api.routes["/docs"] = answer
    source = RESTSource(f"{api.url}/docs", pagination="next")
    assert source.probe().pagination == "next"
    assert _ids(source) == list(range(25))


def test_another_server_never_sees_the_token(api: Api) -> None:
    other = Api()
    other.routes["/docs"] = lambda q, h: (200, {}, DOCS)
    auth = {"type": "bearer", "token": "s3cret"}
    api.routes["/moved"] = lambda q, h: (302, {"Location": f"{other.url}/docs"}, b"")
    api.routes["/next"] = lambda q, h: (200, {}, {"data": DOCS, "next": f"{other.url}/docs"})
    for path, text in (("moved", "redirection to another"), ("next", "on another server")):
        with pytest.raises(DataSourceError, match=text):
            _ids(RESTSource(f"{api.url}/{path}", pagination="next", auth=auth))
    assert other.calls == []
    api.routes["/here"] = lambda q, h: (302, {"Location": "/docs"}, b"")
    api.routes["/docs"] = lambda q, h: (200, {}, [{"id": h["Authorization"]}])
    assert _ids(RESTSource(f"{api.url}/here", auth=auth)) == ["Bearer s3cret"]
    other.server.shutdown()
    other.server.server_close()


def test_a_busy_server_is_asked_again(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(rest.time, "sleep", waits.append)
    answers: list[Answer] = [(429, {"Retry-After": "3"}, {}), (503, {}, {}), (200, {}, DOCS)]
    api.routes["/docs"] = lambda q, h: answers.pop(0)
    assert len(_ids(RESTSource(f"{api.url}/docs"))) == 25
    assert waits == [3.0, 2.0]
    api.routes["/docs"] = lambda q, h: (503, {}, {})
    with pytest.raises(DataSourceError, match="503"):
        _ids(RESTSource(f"{api.url}/docs"))
    assert len(waits) == 2 + rest.MAX_ATTEMPTS - 1


def test_responses_that_are_refused(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    api.routes["/html"] = lambda q, h: (200, {}, b"<html>")
    api.routes["/error"] = lambda q, h: (200, {}, {"error": "no such key", "code": 7})
    api.routes["/big"] = lambda q, h: (200, {}, b" " * 200)
    api.routes["/loop"] = lambda q, h: (
        200,
        {},
        {"data": [{"id": len(api.calls)}], "next": "/loop"},
    )
    monkeypatch.setattr(rest, "MAX_RESPONSE_SIZE", 100)
    for path, text in (
        ("html", "not JSON"),
        ("error", r"no list of documents.*error, code"),
        ("big", "larger than"),
        ("loop", "already read"),
    ):
        with pytest.raises(DataSourceError, match=text):
            list(RESTSource(f"{api.url}/{path}", pagination="next").iter_documents())
    with pytest.raises(DataSourceError, match="http"):
        list(RESTSource("file:///etc/passwd").iter_documents())


def test_an_empty_page_does_not_bring_another_list(api: Api) -> None:
    def answer(query: dict[str, str], _headers: Any) -> Answer:
        found = _slice((int(query["page"]) - 1) * 5, 5)
        return 200, {}, {"products": found, "facets": {"brands": [{"id": "x"}]}}

    api.routes["/docs"] = answer
    assert _ids(RESTSource(f"{api.url}/docs", pagination="page", page_size=5)) == list(range(25))


def test_probe_and_flatten(api: Api) -> None:
    body = {
        "meta": {"total": 90},
        "payload": {"rows": [{"id": 1, "owner": {"name": "Ann", "at": {"city": "Caen"}}}]},
        "brands": [{"x": 1}, {"x": 2}],
    }
    api.routes["/docs"] = lambda q, h: (200, {}, body)
    probe = RESTSource(f"{api.url}/docs").probe()
    assert probe.lists == [("brands", 2), ("payload.rows", 1)]
    assert (probe.pagination, probe.total) == (None, 90)
    source = RESTSource(f"{api.url}/docs", document_path="payload.rows", flatten=True)
    assert list(source.iter_documents()) == [
        {"id": 1, "owner.name": "Ann", "owner.at.city": "Caen"}
    ]
    assert find_document_lists([{"a": 1}]) == [("", 1)]
    assert find_document_lists({"tags": ["a"], "n": 1}) == []


def test_from_a_configuration(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    api.routes["/docs"] = lambda q, h: (200, {}, _slice(int(q["from"]), int(q["max"])))
    config = DataSourceConfig(
        type="rest",
        url=f"{api.url}/docs",
        pagination="offset",
        page_size=10,
        options={"offset_param": "from", "limit_param": "max"},
    )
    assert _ids(get_registry().create(config)) == list(range(25))


def test_a_dataset_holds_references_only() -> None:
    good = {"type": "api_key", "header": "X-Token", "api_key": "env:KEY"}
    assert SourceRef("rest", {"url": "https://h/x", "auth": good}).options["auth"] == good
    for wrong in ({"type": "bearer", "token": "abc"}, {"type": "x", "value": "abc"}, "abc"):
        with pytest.raises(DatasetError, match="references"):
            SourceRef("rest", {"url": "https://h/x", "auth": wrong})
