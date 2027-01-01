"""REST DataSource: JSON documents read page by page from an HTTP API.

The connector sends ``GET`` requests only. It follows the usual paginations
(page number, offset, cursor, link to the next page), waits when the server
asks to, and never leaves the host of the configured URL: a redirection or a
next link to another host is refused, so credentials are not sent elsewhere.

Author: dorel14
Version: 4.0.0
"""

import asyncio
import email.utils
import json
import logging
import time
import urllib.request
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import islice
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit

from whoosh.fields import Schema
from whoosh_modern.data_sources._async_bridge import iter_in_thread
from whoosh_modern.data_sources.contract import ValidationReport
from whoosh_modern.data_sources.secrets import RedactedDict, redact, redact_url
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

logger = logging.getLogger(__name__)

__all__ = ["PAGINATIONS", "RESTProbe", "RESTSource", "find_document_lists"]

DEFAULT_TIMEOUT = 30
#: Pages after which a read is stopped with an error: no real API needs as many.
MAX_PAGES = 100_000
#: Largest response accepted, in bytes.
MAX_RESPONSE_SIZE = 50 * 1024 * 1024
#: Attempts of one request when the server is busy, and longest wait between two.
MAX_ATTEMPTS = 4
MAX_WAIT = 60.0
#: Documents read to discover the schema.
SCHEMA_SAMPLE = 1000
PAGINATIONS = ("page", "offset", "cursor", "next")
"""Paginations of :class:`RESTSource`; ``None`` means that one response holds everything."""

_BUSY = frozenset({429, 502, 503, 504})
_LIST_NAMES = ("results", "data", "items", "value", "records", "rows", "hits")
_NEXT_PATHS = ("next", "@odata.nextLink", "links.next", "_links.next.href", "paging.next")
_TOTAL_PATHS = ("total", "count", "total_count", "totalCount", "@odata.count", "meta.total")

Document = Mapping[str, Any]


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    default = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, (parts.hostname or "").lower(), parts.port or default


def _same_host(source: str, target: str) -> bool:
    """Tell whether ``target`` stays on the server of ``source`` (``http`` may become ``https``)."""
    old, new = _origin(source), _origin(target)
    return old == new or (
        old[0] == "http"
        and new[0] == "https"
        and old[1] == new[1]
        and (old[2], new[2]) == (80, 443)
    )


class _StayOnHost(urllib.request.HTTPRedirectHandler):
    """Follow a redirection on the same server only."""

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        if not _same_host(req.full_url, newurl):
            raise DataSourceError(
                f"REST API error: redirection to another server refused "
                f"({urlsplit(newurl).hostname})",
                source="rest",
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _HttpClient:
    """Reads JSON over HTTP with the standard library.

    Args:
        timeout: Request timeout in seconds.

    Attributes:
        headers: Headers of the last response.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._timeout = timeout
        self._opener = urllib.request.build_opener(_StayOnHost())
        self.headers: Mapping[str, str] = {}

    def fetch(self, url: str, headers: dict[str, str]) -> Any:
        """Fetch a URL and return the parsed JSON.

        Args:
            url: The absolute http(s) URL.
            headers: HTTP headers of the request.

        Raises:
            urllib.error.URLError: If the request fails.
            DataSourceError: If the URL is not http(s), or the response is
                too large or not JSON.
        """
        if urlsplit(url).scheme not in ("http", "https"):
            raise DataSourceError("REST API error: the URL must be http(s)", source="rest")
        request = urllib.request.Request(url, headers={"Accept": "application/json", **headers})
        with self._opener.open(request, timeout=self._timeout) as response:
            raw = response.read(MAX_RESPONSE_SIZE + 1)
            self.headers = response.headers
        if len(raw) > MAX_RESPONSE_SIZE:
            raise DataSourceError(
                f"REST API error: response larger than {MAX_RESPONSE_SIZE // 2**20} MB, "
                "ask for smaller pages",
                source="rest",
            )
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise DataSourceError(
                "REST API error: the response is not JSON", source="rest"
            ) from exc


def _dig(data: Any, path: str) -> Any:
    """Return the value at a dotted ``path``, or ``None``.

    A key holding dots (``@odata.nextLink``) is tried as it is first.
    """
    if isinstance(data, Mapping) and path in data:
        return data[path]
    for part in path.split("."):
        if not isinstance(data, Mapping):
            return None
        data = data.get(part)
    return data


def find_document_lists(data: Any, *, depth: int = 3) -> list[tuple[str, int]]:
    """Find the lists of objects in a JSON response.

    Args:
        data: The parsed response.
        depth: How deep to look into nested objects.

    Returns:
        ``(path, length)`` pairs, the likeliest list of documents first. The
        path suits ``document_path``; it is empty when the response itself is
        the list.
    """
    found: list[tuple[str, int]] = []

    def look(value: Any, path: str, left: int) -> None:
        if isinstance(value, list):
            if value and all(isinstance(item, Mapping) for item in value):
                found.append((path, len(value)))
        elif isinstance(value, Mapping) and left:
            for key, item in value.items():
                look(item, f"{path}.{key}" if path else str(key), left - 1)

    look(data, "", depth)

    def rank(item: tuple[str, int]) -> tuple[int, int, int]:
        path, length = item
        name = path.rpartition(".")[2]
        known = _LIST_NAMES.index(name) if name in _LIST_NAMES else len(_LIST_NAMES)
        return path.count("."), known, -length

    return sorted(found, key=rank)


def _flatten(document: Any, prefix: str = "") -> Any:
    """Return ``document`` with the fields of nested objects as ``parent.child``."""
    if not isinstance(document, Mapping):
        return document
    flat: dict[str, Any] = {}
    for key, value in document.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping) and value:
            flat.update(_flatten(value, f"{name}."))
        else:
            flat[name] = value
    return flat


def _wait(headers: Any, attempt: int) -> float:
    """Return how long to wait before trying again: what the server says, else 1, 2, 4 s."""
    said = headers.get("Retry-After") if headers is not None else None
    if said:
        try:
            return float(said)
        except ValueError:
            try:
                when = email.utils.parsedate_to_datetime(said)
                return max(0.0, (when - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError):
                pass
    return float(2**attempt)


@dataclass(frozen=True)
class RESTProbe:
    """What the first response of an API shows.

    Attributes:
        lists: ``(path, length)`` of each list of objects, likeliest first.
        pagination: ``"next"`` or ``"cursor"`` when the response holds what
            leads to the next page. ``None`` says nothing: an API may number
            its pages without telling it.
        total: Number of documents the API announces, if it does.
    """

    lists: list[tuple[str, int]] = field(default_factory=list)
    pagination: str | None = None
    total: int | None = None


class RESTSource:
    """REST API data source implementing the DataSource protocol.

    Args:
        url: URL of the endpoint; it may hold a query string.
        method: Only ``"GET"``.
        params: Query parameters sent with every request.
        headers: Static HTTP headers.
        auth: Authentication: ``{"type": "bearer", "token": ...}``,
            ``{"type": "basic", "username": ..., "password": ...}`` or
            ``{"type": "api_key", "api_key": ..., "header": "X-API-Key"}``.
        pagination: One of :data:`PAGINATIONS`, or ``None`` when one response
            holds everything. ``"next"`` follows the link to the next page: the
            value at ``next_path``, else the ``Link`` header or the usual names.
        page_size: Number of items requested per page.
        document_path: Dotted path of the list of documents in the response.
            By default the response itself, or its likeliest list.
        incremental_field: Kept for information; incremental reads are not
            supported.
        timeout: Request timeout in seconds.
        overrides: Field name -> Whoosh field type for :meth:`discover_schema`.
        exclude: Field names dropped from the discovered schema.
        page_param: Parameter of the page number.
        size_param: Parameter of the page size (``page``, ``cursor``).
        offset_param: Parameter of the offset.
        limit_param: Parameter of the page size (``offset``).
        cursor_param: Parameter of the cursor.
        cursor_path: Dotted path of the next cursor in the response.
        next_path: Dotted path of the next link in the response.
        first_page: Number of the first page.
        max_pages: Stop after this many pages, on purpose.
        flatten: Turn nested objects into fields called ``parent.child``.
    """

    def __init__(
        self,
        url: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        auth: Any | None = None,
        pagination: str | None = None,
        page_size: int = 100,
        document_path: str | None = None,
        incremental_field: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
        *,
        page_param: str = "page",
        size_param: str = "size",
        offset_param: str = "offset",
        limit_param: str = "limit",
        cursor_param: str = "cursor",
        cursor_path: str = "next_cursor",
        next_path: str | None = None,
        first_page: int = 1,
        max_pages: int | None = None,
        flatten: bool = False,
    ) -> None:
        self.url = url
        self.method = method
        self.params = params or {}
        self.headers = headers or {}
        # RedactedDict compares like a dict but never prints its secrets.
        self.auth = RedactedDict(auth) if isinstance(auth, Mapping) else auth
        self.pagination = pagination
        self.page_size = page_size
        self.document_path = document_path
        self.incremental_field = incremental_field
        self.timeout = timeout
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self.page_param = page_param
        self.size_param = size_param
        self.offset_param = offset_param
        self.limit_param = limit_param
        self.cursor_param = cursor_param
        self.cursor_path = cursor_path
        self.next_path = next_path
        self.first_page = first_page
        self.max_pages = max_pages
        self.flatten = flatten
        self._schema: Schema | None = None
        self._http_client: Any = _HttpClient(timeout)
        self._total_count: int | None = None
        self._found_path: str | None = None

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            A string in the form ``rest:<url>``.
        """
        return f"rest:{redact_url(self.url)}"

    def discover_schema(self) -> Schema:
        """Discover schema from first page of results.

        Fetches the first page of documents and uses
        :class:`SchemaDiscovery` to infer the Whoosh schema.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from
            sample documents.
        """
        documents = list(islice(self.iter_documents(), SCHEMA_SAMPLE))
        if not documents:
            return Schema()
        self._schema = SchemaDiscovery.from_sample(
            documents, overrides=self.overrides, exclude=self.exclude
        )
        return self._schema

    def _extract_results(self, data: Any) -> list[Any]:
        """Return the documents of a response, empty when it holds no list."""
        return self._documents(data) or []

    def _documents(self, data: Any) -> list[Any] | None:
        """Return the list of documents of a response, ``None`` when there is none."""
        if self.document_path:
            found = _dig(data, self.document_path)
            return found if isinstance(found, list) else None
        if isinstance(data, list):
            return data
        if not isinstance(data, Mapping):
            return None
        if self._found_path is None:
            # Chosen once: on an empty page, another list must not take its place.
            named = [name for name in _LIST_NAMES if isinstance(data.get(name), list)]
            lists = find_document_lists(data)
            self._found_path = next(
                (name for name in named if data[name]),
                named[0] if named else lists[0][0] if lists else None,
            )
        found = None if self._found_path is None else _dig(data, self._found_path)
        return found if isinstance(found, list) else None

    def _build_url(
        self,
        page: int | None = None,
        offset: int = 0,
        cursor: str | None = None,
    ) -> str:
        """Return the URL of a page.

        Args:
            page: Page number (``first_page`` by default).
            offset: Offset.
            cursor: Cursor of the page; ``None`` for the first one.
        """
        params: dict[str, Any] = dict(self.params)
        if self.pagination == "page":
            params[self.page_param] = self.first_page if page is None else page
            params[self.size_param] = self.page_size
        elif self.pagination == "offset":
            params[self.offset_param] = offset
            params[self.limit_param] = self.page_size
        elif self.pagination == "cursor" and cursor is not None:
            params[self.cursor_param] = cursor
            params[self.size_param] = self.page_size
        if not params:
            return self.url
        mark = "&" if "?" in self.url else "?"
        return f"{self.url}{mark}{urlencode(params, doseq=True)}"

    def _get_headers(self) -> dict[str, str]:
        """Build headers including auth.

        Merges user-supplied headers with authentication headers
        derived from the ``auth`` configuration.

        Returns:
            A dictionary of HTTP headers for outgoing requests.
        """
        result = dict(self.headers)

        if isinstance(self.auth, dict):
            if self.auth.get("type") == "bearer":
                result["Authorization"] = f"Bearer {self.auth.get('token')}"
            elif self.auth.get("type") == "basic":
                import base64

                creds = f"{self.auth.get('username')}:{self.auth.get('password')}"
                result["Authorization"] = f"Basic {base64.b64encode(creds.encode()).decode()}"
            elif self.auth.get("api_key"):
                result[self.auth.get("header") or "X-API-Key"] = self.auth["api_key"]

        return result

    def _fetch(self, url: str) -> Any:
        """Fetch ``url``, trying again when the server is busy.

        Raises:
            DataSourceError: On an HTTP error, a connection failure, or a
                server still busy after :data:`MAX_ATTEMPTS` attempts.
        """
        if str(self.method).upper() != "GET":
            raise DataSourceError("REST API error: only GET is supported", source="rest")
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self._http_client.fetch(url, self._get_headers())
            except DataSourceError:
                raise
            except HTTPError as exc:
                wait = _wait(exc.headers, attempt)
                if exc.code in _BUSY and attempt < MAX_ATTEMPTS - 1 and wait <= MAX_WAIT:
                    logger.info("REST API busy (%d), next try in %.0f s", exc.code, wait)
                    time.sleep(wait)
                    continue
                raise DataSourceError(f"REST API error: {exc}", source="rest") from exc
            except URLError as exc:
                raise DataSourceError(f"REST API error: {exc}", source="rest") from exc
            except Exception as exc:
                raise DataSourceError(f"Connection error: {exc}", source="rest") from exc
        raise AssertionError("unreachable")  # pragma: no cover

    def _next_link(self, url: str, data: Any) -> str | None:
        """Return the absolute URL of the page after ``url``, if the response gives one.

        Raises:
            DataSourceError: If it leads to another server.
        """
        link: Any = None
        for path in (self.next_path,) if self.next_path else _NEXT_PATHS:
            link = _dig(data, path)
            if isinstance(link, str) and link:
                break
            link = None
        if link is None and not self.next_path:
            header = getattr(self._http_client, "headers", {}).get("Link") or ""
            for item in header.split(","):
                target, _, rest = item.partition(">")
                if 'rel="next"' in rest or "rel=next" in rest:
                    link = target.strip().removeprefix("<")
        if link is None:
            return None
        absolute = urljoin(url, link)
        if not _same_host(self.url, absolute):
            raise DataSourceError(
                "REST API error: the next page is on another server "
                f"({urlsplit(absolute).hostname}), refused",
                source="rest",
            )
        return absolute

    def _note_total(self, data: Any) -> None:
        """Keep the number of documents the response announces, if it does."""
        for path in _TOTAL_PATHS:
            total = _dig(data, path)
            if isinstance(total, int) and not isinstance(total, bool):
                if path == "count" and total <= len(self._documents(data) or ()):
                    continue  # the length of this page, not of the whole
                self._total_count = total
                return

    def _pages(self) -> Iterator[list[Any]]:
        """Yield the documents of each page.

        A short page ends the read only when an earlier one was longer: a
        server may cap the page size below what was asked.

        Raises:
            DataSourceError: If a request fails, if the first response holds no
                list of documents, or after :data:`MAX_PAGES` pages.
        """
        url = self._build_url()
        fetched = seen = longest = 0
        previous: list[Any] | None = None
        visited = {url}
        while True:
            if self.max_pages is not None and fetched >= self.max_pages:
                logger.warning(
                    "RESTSource stopped after max_pages=%d for %s",
                    self.max_pages,
                    redact_url(self.url),
                )
                return
            if fetched >= MAX_PAGES:
                raise DataSourceError(
                    f"REST API error: more than {MAX_PAGES} pages, the read is not complete "
                    "(set max_pages to stop earlier on purpose)",
                    source="rest",
                )
            try:
                data = self._fetch(url)
            except DataSourceError as exc:
                gone = isinstance(exc.__cause__, HTTPError) and exc.__cause__.code == 404
                if gone and fetched and self.pagination in ("page", "offset"):
                    return  # how some servers say that the last page was the last
                raise
            fetched += 1
            found = self._documents(data)
            if found is None and fetched == 1:
                keys = ", ".join(map(str, list(data)[:10])) if isinstance(data, Mapping) else ""
                raise DataSourceError(
                    "REST API error: no list of documents in the response"
                    + (f" at {self.document_path!r}" if self.document_path else "")
                    + (f" (keys: {keys})" if keys else ""),
                    source="rest",
                )
            if not found:
                return
            if found == previous:  # the server ignores what asks for the next page
                if self._total_count is not None and self._total_count > seen:
                    raise DataSourceError(
                        "REST API error: the API sends the same page again, and announces "
                        f"{self._total_count} documents: check the names of the pagination "
                        "parameters",
                        source="rest",
                    )
                return
            self._note_total(data)
            yield [_flatten(item) for item in found] if self.flatten else found
            seen += len(found)
            previous = found
            if self.pagination in ("page", "offset"):
                if len(found) < longest or (
                    len(found) < self.page_size and seen == self._total_count
                ):
                    return
                longest = len(found)
                url = self._build_url(page=self.first_page + fetched, offset=seen)
            elif self.pagination == "cursor":
                cursor = _dig(data, self.cursor_path)
                if cursor in (None, ""):
                    return
                url = self._build_url(cursor=str(cursor))
            elif self.pagination == "next":
                following = self._next_link(url, data)
                if following is None:
                    return
                url = following
            else:
                return
            if url in visited:
                raise DataSourceError(
                    "REST API error: the API leads back to a page already read", source="rest"
                )
            visited.add(url)

    def probe(self) -> RESTProbe:
        """Look at the first response, to choose ``document_path`` and ``pagination``.

        Raises:
            DataSourceError: If the request fails.
        """
        url = self._build_url()
        data = self._fetch(url)
        self._note_total(data)
        pagination = None
        if self._next_link(url, data):
            pagination = "next"
        elif _dig(data, self.cursor_path):
            pagination = "cursor"
        return RESTProbe(find_document_lists(data), pagination, self._total_count)

    def iter_documents(self) -> Iterator[Document]:
        """Yield every document, page after page.

        Yields:
            Individual document dictionaries from the API response.

        Raises:
            DataSourceError: See :meth:`stream_batches`.
        """
        for page in self._pages():
            yield from page

    def stream_batches(self, batch_size: int = 100) -> Iterator[list[dict[str, Any]]]:
        """Yield the documents of each page.

        Args:
            batch_size: Ignored: a batch is a page of the API.

        Yields:
            Lists of document dictionaries.

        Raises:
            DataSourceError: If a request fails, if the response holds no list
                of documents, or if the read cannot be completed.
        """
        yield from self._pages()

    def document_count(self) -> int:
        """Return the total the API announced, else count by reading everything."""
        if self._total_count is not None:
            return self._total_count
        return sum(len(page) for page in self._pages())

    def validate(self, *, check_connection: bool = False) -> ValidationReport:
        """Check the URL, method, pagination and timeouts without any request.

        Args:
            check_connection: Also fetch the first page (see
                :meth:`health_check`).

        Returns:
            The :class:`ValidationReport`; it never raises.
        """
        report = ValidationReport(self.name)
        parts = urlsplit(self.url or "")
        report.add(
            "url",
            parts.scheme in ("http", "https") and bool(parts.netloc),
            "'url' must be an absolute http(s) URL",
            field="url",
        )
        report.add(
            "method",
            str(self.method).upper() == "GET",
            f"Unsupported HTTP method {self.method!r}: only GET",
            field="method",
        )
        report.add(
            "pagination",
            self.pagination in (None, *PAGINATIONS),
            f"Unknown pagination {self.pagination!r} (use {', '.join(PAGINATIONS)})",
            field="pagination",
        )
        report.add("page_size", self.page_size >= 1, "'page_size' must be >= 1", field="page_size")
        report.add("timeout", self.timeout > 0, "'timeout' must be > 0", field="timeout")
        if check_connection and report.ok:
            report.add("reachable", self.health_check(), f"Cannot fetch {self.name}")
        return report

    def health_check(self) -> bool:
        """Return True if the REST endpoint is reachable.

        Returns:
            ``True`` if the first page request succeeds, ``False``
            otherwise.
        """
        try:
            url = self._build_url()
            self._http_client.fetch(url, self._get_headers())
            return True
        except Exception:
            return False

    async def adiscover_schema(self) -> Schema:
        """Async equivalent of :meth:`discover_schema` via ``asyncio.to_thread``.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from
            sample documents.
        """
        return await asyncio.to_thread(self.discover_schema)

    async def aiter_documents(self) -> AsyncIterator[Document]:
        """Stream documents from a worker thread, a chunk at a time.

        Yields:
            Document dictionaries from the REST API.
        """
        async for doc in iter_in_thread(self.iter_documents()):
            yield doc

    def __repr__(self) -> str:
        """Return a representation without credentials.

        Returns:
            A string such as ``RESTSource(url='https://host/api')``.
        """
        return f"RESTSource(url={redact_url(self.url)!r}, auth={redact(self.auth)!r})"

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this REST source.

        Returns:
            A dictionary with keys ``type``, ``url``, ``method``,
            ``pagination``, ``page_size``, and ``timeout``.
        """
        return {
            "type": "rest",
            "url": redact_url(self.url),
            "method": self.method,
            "pagination": self.pagination,
            "page_size": self.page_size,
            "timeout": self.timeout,
        }
