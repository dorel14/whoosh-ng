"""Coverage tests for ``whoosh_modern.data_sources.rest`` using a fake HTTP client (no network)."""

from __future__ import annotations

import asyncio
import io
import json
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest

from whoosh_modern.data_sources import rest
from whoosh_modern.data_sources.rest import RESTSource
from whoosh_modern.exceptions import DataSourceError

Responder = Callable[[str, dict[str, str]], Any]


class FakeClient:
    """Records requests and answers from a callable or a queue of responses."""

    def __init__(self, responder: Responder | list[Any]) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self._responder = responder

    def fetch(self, url: str, headers: dict[str, str]) -> Any:
        self.calls.append((url, headers))
        if callable(self._responder):
            result = self._responder(url, headers)
        else:
            result = self._responder.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _source(client: FakeClient, **kwargs: Any) -> RESTSource:
    src = RESTSource("http://api.test/items", **kwargs)
    src._http_client = client
    return src


def _query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlparse(url).query)


def _http_error(code: int, retry_after: str | None = None) -> HTTPError:
    hdrs: Any = {"Retry-After": retry_after} if retry_after else {}
    from email.message import Message

    msg = Message()
    for k, v in hdrs.items():
        msg[k] = v
    return HTTPError("http://api.test/items", code, "err", msg, io.BytesIO(b""))


# ---------------------------------------------------------------- results / URL / headers


def test_name_and_metadata() -> None:
    src = RESTSource("http://x/y", pagination="offset", page_size=7, timeout=3)
    assert src.name == "rest:http://x/y"
    assert src.metadata() == {
        "type": "rest",
        "url": "http://x/y",
        "method": "GET",
        "pagination": "offset",
        "page_size": 7,
        "timeout": 3,
    }


def test_extract_results_variants() -> None:
    src = RESTSource("http://x")
    assert src._extract_results({"results": [1, 2]}) == [1, 2]
    assert src._extract_results({"data": [3]}) == [3]
    assert src._extract_results({"results": [], "data": [3]}) == [3]
    assert src._extract_results({"results": "nope"}) == []
    assert src._extract_results([1, 2]) == []  # type: ignore[arg-type]
    assert src._extract_results({}) == []

    nested = RESTSource("http://x", document_path="a.b.items")
    assert nested._extract_results({"a": {"b": {"items": [{"id": 1}]}}}) == [{"id": 1}]
    assert nested._extract_results({"a": {"b": {"items": "x"}}}) == []
    assert nested._extract_results({"a": {"zzz": 1}}) == []
    assert nested._extract_results({"a": ["list-not-dict"]}) == []


def test_build_url_strategies() -> None:
    assert RESTSource("http://x")._build_url(page=3) == "http://x"
    page = RESTSource("http://x", pagination="page", page_size=25)._build_url(page=3)
    assert _query(page) == {"page": ["3"], "size": ["25"]}
    off = RESTSource("http://x", pagination="offset", page_size=25)._build_url(offset=50)
    assert _query(off) == {"offset": ["50"], "limit": ["25"]}
    cur = RESTSource("http://x", pagination="cursor", page_size=10)
    assert cur._build_url() == "http://x"  # first request has no cursor
    assert _query(cur._build_url(cursor="abc")) == {"cursor": ["abc"], "size": ["10"]}


def test_headers_auth_variants() -> None:
    assert RESTSource("http://x", headers={"A": "1"})._get_headers() == {"A": "1"}
    bearer = RESTSource("http://x", auth={"type": "bearer", "token": "tok"})
    assert bearer._get_headers() == {"Authorization": "Bearer tok"}
    basic = RESTSource("http://x", auth={"type": "basic", "username": "u", "password": "p"})
    assert basic._get_headers() == {"Authorization": "Basic dTpw"}  # base64("u:p")
    key = RESTSource("http://x", headers={"A": "1"}, auth={"api_key": "k"})
    assert key._get_headers() == {"A": "1", "X-API-Key": "k"}
    assert RESTSource("http://x", auth={"type": "unknown"})._get_headers() == {}
    assert RESTSource("http://x", auth="not-a-dict")._get_headers() == {}


# ---------------------------------------------------------------- iteration


def test_iter_documents_single_request_without_pagination() -> None:
    client = FakeClient([{"results": [{"id": 1}, {"id": 2}], "total": 2}])
    src = _source(client, headers={"X": "y"})
    assert list(src.iter_documents()) == [{"id": 1}, {"id": 2}]
    assert len(client.calls) == 1
    assert client.calls[0] == ("http://api.test/items", {"X": "y"})


def test_iter_documents_page_pagination_stops_on_short_page() -> None:
    client = FakeClient(
        [
            {"results": [{"id": 1}, {"id": 2}]},
            {"results": [{"id": 3}, {"id": 4}]},
            {"results": [{"id": 5}]},  # short page: stop without another request
        ]
    )
    src = _source(client, pagination="page", page_size=2)
    assert [d["id"] for d in src.iter_documents()] == [1, 2, 3, 4, 5]
    assert [_query(u)["page"] for u, _ in client.calls] == [["1"], ["2"], ["3"]]


def test_iter_documents_stops_on_empty_page() -> None:
    client = FakeClient([{"results": [{"id": 1}, {"id": 2}]}, {"results": []}])
    src = _source(client, pagination="page", page_size=2)
    assert [d["id"] for d in src.iter_documents()] == [1, 2]
    assert len(client.calls) == 2


def test_iter_documents_offset_pagination() -> None:
    client = FakeClient(
        [{"data": [{"id": 1}, {"id": 2}]}, {"data": [{"id": 3}, {"id": 4}]}, {"data": [{"id": 5}]}]
    )
    src = _source(client, pagination="offset", page_size=2)
    assert [d["id"] for d in src.iter_documents()] == [1, 2, 3, 4, 5]
    assert [_query(u)["offset"] for u, _ in client.calls] == [["0"], ["2"], ["4"]]


def test_iter_documents_cursor_pagination() -> None:
    client = FakeClient(
        [
            {"results": [{"id": 1}], "next_cursor": "c2"},
            {"results": [{"id": 2}], "next_cursor": "c3"},
            {"results": [{"id": 3}]},
        ]
    )
    src = _source(client, pagination="cursor", page_size=1)
    assert [d["id"] for d in src.iter_documents()] == [1, 2, 3]
    assert [_query(u).get("cursor") for u, _ in client.calls] == [None, ["c2"], ["c3"]]


def test_iter_documents_document_path() -> None:
    client = FakeClient([{"payload": {"rows": [{"id": 9}]}}])
    src = _source(client, document_path="payload.rows")
    assert list(src.iter_documents()) == [{"id": 9}]


def test_iter_documents_max_pages_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rest, "MAX_PAGES", 3)
    client = FakeClient(lambda url, headers: {"results": [{"id": 1}, {"id": 2}]})
    src = _source(client, pagination="page", page_size=2)
    assert len(list(src.iter_documents())) == 6
    assert len(client.calls) == 3
    paged = _source(
        FakeClient(lambda u, h: {"results": [{"id": 1}]}), pagination="page", page_size=1
    )
    batches = list(paged.stream_batches())
    assert len(batches) == 3


@pytest.mark.parametrize("method", ["iter_documents", "stream_batches"])
def test_error_wrapping(method: str) -> None:
    for exc, text in [
        (_http_error(500), "REST API error"),
        (URLError("down"), "REST API error"),
        (_http_error(429), "REST API error"),  # 429 without Retry-After is an error
        (RuntimeError("boom"), "Connection error"),
    ]:
        src = _source(FakeClient([exc]))
        with pytest.raises(DataSourceError, match=text) as info:
            list(getattr(src, method)())
        assert info.value.__cause__ is exc


@pytest.mark.parametrize("method", ["iter_documents", "stream_batches"])
def test_rate_limit_retry_after(method: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    client = FakeClient([_http_error(429, "2"), {"results": [{"id": 1}]}])
    src = _source(client)
    out = list(getattr(src, method)())
    assert sleeps == [2.0]
    assert len(client.calls) == 2
    flat = out if method == "iter_documents" else [d for b in out for d in b]
    assert flat == [{"id": 1}]


def test_total_cached_and_document_count() -> None:
    client = FakeClient([{"results": [{"id": 1}], "total": 42}])
    src = _source(client)
    # No cached total yet: counts by iterating (and caches the API total).
    assert src.document_count() == 1
    assert src._total_count == 42
    assert src.document_count() == 42  # served from the cache, no new request
    assert len(client.calls) == 1


def test_document_count_by_iteration_and_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    src = _source(FakeClient([{"results": [{"id": i} for i in range(5)]}]))
    assert src.document_count() == 5
    monkeypatch.setattr(rest, "MAX_PAGES", 2)
    capped = _source(
        FakeClient(lambda u, h: {"results": [{"id": i} for i in range(3)]}),
        pagination="page",
        page_size=3,
    )
    assert capped.document_count() == 6  # MAX_PAGES * page_size


def test_non_int_total_ignored() -> None:
    src = _source(FakeClient([{"results": [{"id": 1}], "total": "many"}]))
    list(src.iter_documents())
    assert src._total_count is None


# ---------------------------------------------------------------- stream_batches


def test_stream_batches_per_page() -> None:
    client = FakeClient(
        [{"results": [{"id": 1}, {"id": 2}]}, {"results": [{"id": 3}]}, {"results": []}]
    )
    src = _source(client, pagination="page", page_size=2)
    assert list(src.stream_batches()) == [[{"id": 1}, {"id": 2}], [{"id": 3}]]


def test_stream_batches_offset_cursor_and_none() -> None:
    off = _source(
        FakeClient([{"results": [{"id": 1}]}, {"results": [{"id": 2}]}, {"results": []}]),
        pagination="offset",
        page_size=1,
    )
    assert list(off.stream_batches()) == [[{"id": 1}], [{"id": 2}]]

    cur = _source(
        FakeClient([{"results": [{"id": 1}], "next_cursor": "z"}, {"results": [{"id": 2}]}]),
        pagination="cursor",
    )
    assert list(cur.stream_batches()) == [[{"id": 1}], [{"id": 2}]]

    plain = _source(FakeClient([{"results": [{"id": 1}], "total": 1}]))
    assert list(plain.stream_batches()) == [[{"id": 1}]]
    assert plain._total_count == 1


def test_stream_batches_empty_first_page() -> None:
    assert list(_source(FakeClient([{"results": []}])).stream_batches()) == []


# ---------------------------------------------------------------- misc API


def test_health_check() -> None:
    assert _source(FakeClient([{"results": []}])).health_check() is True
    assert _source(FakeClient([URLError("x")])).health_check() is False


def test_discover_schema_and_empty() -> None:
    src = _source(FakeClient([{"results": [{"id": 1, "title": "a"}, {"id": 2, "title": "b"}]}]))
    schema = src.discover_schema()
    assert "id" in schema
    assert "title" in schema
    assert src._schema is schema
    empty = _source(FakeClient([{"results": []}]))
    assert len(empty.discover_schema().names()) == 0


def test_discover_schema_overrides_and_exclude() -> None:
    src = _source(
        FakeClient([{"results": [{"id": 1, "title": "a", "secret": "s"}]}]),
        exclude=["secret"],
    )
    schema = src.discover_schema()
    assert "secret" not in schema
    assert "title" in schema


def test_async_wrappers() -> None:
    async def run() -> tuple[list[Any], Any]:
        src = _source(FakeClient(lambda u, h: {"results": [{"id": 1}, {"id": 2}]}))
        docs = [d async for d in src.aiter_documents()]
        schema = await src.adiscover_schema()
        return docs, schema

    docs, schema = asyncio.run(run())
    assert docs == [{"id": 1}, {"id": 2}]
    assert "id" in schema


# ---------------------------------------------------------------- HTTP clients


def test_get_http_client_prefers_requests_then_urllib(monkeypatch: pytest.MonkeyPatch) -> None:
    class Dummy:
        def __init__(self, timeout: int) -> None:
            self.timeout = timeout

    monkeypatch.setattr(rest, "_HTTPClient", Dummy)
    assert isinstance(rest._get_http_client(5), Dummy)
    monkeypatch.setattr(rest, "_HTTPClient", None)
    client = rest._get_http_client(7)
    assert isinstance(client, rest._UrllibHttpClient)
    assert client._timeout == 7


def test_urllib_client_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class FakeResponse:
        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"results": [1]}).encode()

    def fake_urlopen(request: Any, timeout: float) -> FakeResponse:
        seen["url"] = request.full_url
        seen["headers"] = dict(request.header_items())
        seen["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(rest.urllib.request, "urlopen", fake_urlopen)
    out = rest._UrllibHttpClient(timeout=4).fetch("http://h/x", {"X-A": "b"})
    assert out == {"results": [1]}
    assert seen["url"] == "http://h/x"
    assert seen["headers"] == {"X-a": "b"}
    assert seen["timeout"] == 4


def test_requests_client_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    if rest._HTTPClient is None:
        pytest.skip("requests not installed")

    class FakeResp:
        status = 200

        def raise_for_status(self) -> None:
            if self.status >= 400:
                raise RuntimeError("bad status")

        def json(self) -> dict[str, Any]:
            return {"ok": True}

    class FakeSession:
        def __init__(self) -> None:
            self.args: tuple[Any, ...] = ()
            self.resp = FakeResp()

        def get(self, url: str, headers: dict[str, str], timeout: float) -> FakeResp:
            self.args = (url, headers, timeout)
            return self.resp

    client = rest._HTTPClient(timeout=9)
    session = FakeSession()
    client._session = session
    assert client.fetch("http://h", {"A": "b"}) == {"ok": True}
    assert session.args == ("http://h", {"A": "b"}, 9)
    session.resp.status = 500
    with pytest.raises(RuntimeError):
        client.fetch("http://h", {})
