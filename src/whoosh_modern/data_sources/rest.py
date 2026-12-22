"""REST DataSource implementation with pagination and authentication.

Author: dorel14
Version: 3.1.0
"""

import asyncio
import json
import logging
import urllib.request
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from typing import Any
from urllib.parse import urlsplit

from whoosh.fields import Schema
from whoosh_modern.data_sources._async_bridge import iter_in_thread
from whoosh_modern.data_sources.contract import ValidationReport
from whoosh_modern.data_sources.secrets import RedactedDict, redact, redact_url
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30
MAX_PAGES = 1000
_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"})

Document = Mapping[str, Any]

try:
    import requests as _requests

    class _HTTPClient:
        """HTTP client using the requests library.

        Args:
            timeout: Request timeout in seconds.
        """

        def __init__(self, timeout: int = DEFAULT_TIMEOUT) -> None:
            self._session = _requests.Session()
            self._timeout = timeout

        def fetch(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
            """Fetch a URL and return parsed JSON.

            Args:
                url: The fully-qualified URL to request.
                headers: HTTP headers to include in the request.

            Returns:
                The parsed JSON response body as a dictionary.

            Raises:
                requests.HTTPError: If the server returns an error
                    status code.
            """
            response = self._session.get(url, headers=headers, timeout=self._timeout)
            response.raise_for_status()
            result: dict[str, Any] = response.json()
            return result

except ImportError:
    _HTTPClient = None  # type: ignore[assignment,misc]


class _UrllibHttpClient:
    """HTTP client using urllib.request as fallback.

    Used when the ``requests`` library is not installed.

    Args:
        timeout: Request timeout in seconds.
    """

    def __init__(self, timeout: int = DEFAULT_TIMEOUT) -> None:
        self._timeout = timeout

    def fetch(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        """Fetch a URL and return parsed JSON.

        Args:
            url: The fully-qualified URL to request.
            headers: HTTP headers to include in the request.

        Returns:
            The parsed JSON response body as a dictionary.

        Raises:
            urllib.error.URLError: If the request fails.
        """
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            result: dict[str, Any] = json.loads(response.read().decode("utf-8"))
            return result


def _get_http_client(timeout: int) -> Any:
    """Return the best available HTTP client.

    Prefers ``requests`` if installed, falls back to ``urllib``.

    Args:
        timeout: Request timeout in seconds.

    Returns:
        An HTTP client instance with a matching ``fetch`` method.
    """
    if _HTTPClient is not None:
        return _HTTPClient(timeout)
    return _UrllibHttpClient(timeout)


class RESTSource:
    """REST API data source implementing the DataSource protocol.

    Fetches documents from a REST endpoint, supporting page-based,
    offset-based, or cursor-based pagination, plus bearer/basic/API-key
    authentication.

    Args:
        url: Base URL of the REST endpoint.
        method: HTTP method (default ``"GET"``).
        params: Optional query parameters sent with every request.
        headers: Optional static HTTP headers.
        auth: Optional authentication configuration. May be a dict
            with ``type`` set to ``"bearer"`` and ``token``,
            ``"basic"`` and ``username``/``password``, or
            ``"api_key"`` and an ``api_key`` value.
        pagination: Pagination strategy — ``"page"``, ``"offset"``,
            ``"cursor"``, or ``None`` (no pagination).
        page_size: Number of items requested per page.
        document_path: Dotted path within the JSON response that
            points to the list of documents.
        incremental_field: Optional field name for incremental syncs.
        timeout: Request timeout in seconds.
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
        self._schema: Schema | None = None
        self._http_client = _get_http_client(timeout)
        self._total_count: int | None = None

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
        documents = list(self.iter_documents())
        if not documents:
            return Schema()
        self._schema = SchemaDiscovery.from_sample(
            documents, overrides=self.overrides, exclude=self.exclude
        )
        return self._schema

    def _extract_results(self, data: dict[str, Any]) -> list[Any]:
        """Extract results list from API response.

        If ``document_path`` is set, navigates the response using the
        dotted path. Otherwise looks for ``"results"`` or ``"data"``
        keys.

        Args:
            data: The parsed JSON response body.

        Returns:
            A list of result items (may contain non-dict entries).
        """
        if not isinstance(data, dict):
            return []

        if self.document_path:
            result: Any = data
            for part in self.document_path.split("."):
                if isinstance(result, dict):
                    result = result.get(part, [])
                else:
                    return []
            return result if isinstance(result, list) else []

        raw_results = data.get("results") or data.get("data")
        if isinstance(raw_results, list):
            return raw_results
        return []

    def _build_url(
        self,
        page: int = 1,
        offset: int = 0,
        cursor: str | None = None,
    ) -> str:
        """Build URL with pagination parameters.

        Args:
            page: Page number (used when ``pagination`` is
                ``"page"``).
            offset: Offset value (used when ``pagination`` is
                ``"offset"``).
            cursor: Cursor string (used when ``pagination`` is
                ``"cursor"``).

        Returns:
            The full URL with query parameters appended.
        """
        from urllib.parse import urlencode

        url = self.url
        params: dict[str, Any] = {}

        if self.pagination == "page":
            params["page"] = page
            params["size"] = self.page_size
        elif self.pagination == "offset":
            params["offset"] = offset
            params["limit"] = self.page_size
        elif self.pagination == "cursor" and cursor is not None:
            params["cursor"] = cursor
            params["size"] = self.page_size

        if params:
            url = f"{url}?{urlencode(params)}"
        return url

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
                result["X-API-Key"] = self.auth["api_key"]

        return result

    def iter_documents(self) -> Iterator[Document]:
        """Yield documents from the REST API with pagination.

        Iterates through pages using the configured pagination
        strategy until no more results are returned or the
        ``MAX_PAGES`` limit is reached.

        Yields:
            Individual document dictionaries from the API response.

        Raises:
            DataSourceError: On HTTP errors (non-429) or connection
                failures.
        """
        page = 1
        offset = 0
        cursor: str | None = None
        has_more = True
        pages_fetched = 0

        while has_more:
            pages_fetched += 1
            if pages_fetched > MAX_PAGES:
                logger.warning(
                    "RESTSource iter_documents hit max_pages=%d limit, stopping pagination for %s",
                    MAX_PAGES,
                    redact_url(self.url),
                )
                break

            url = self._build_url(page=page, offset=offset, cursor=cursor)

            try:
                data = self._http_client.fetch(url, self._get_headers())
            except Exception as e:
                from urllib.error import HTTPError, URLError

                if isinstance(e, HTTPError | URLError):
                    if isinstance(e, HTTPError) and e.code == 429:
                        retry_after = e.headers.get("Retry-After")
                        if retry_after:
                            import time

                            time.sleep(float(retry_after))
                            continue
                    raise DataSourceError(
                        f"REST API error: {e}",
                        source="rest",
                    ) from e
                raise DataSourceError(
                    f"Connection error: {e}",
                    source="rest",
                ) from e

            results = self._extract_results(data)

            if not results:
                has_more = False
                break

            if "total" in data and isinstance(data["total"], int):
                self._total_count = data["total"]

            yield from results

            if self.pagination == "page":
                page += 1
                has_more = len(results) >= self.page_size
            elif self.pagination == "offset":
                offset += len(results)
                has_more = len(results) >= self.page_size
            elif self.pagination == "cursor":
                cursor = data.get("next_cursor") if isinstance(data, dict) else None
                has_more = cursor is not None
            else:
                has_more = False

    def stream_batches(self, batch_size: int = 100) -> Iterator[list[dict[str, Any]]]:
        """Yield documents from the REST API in batches.

        Batches documents per page for efficient bulk indexing.

        Args:
            batch_size: Maximum number of documents per batch. Each
                batch may contain fewer items if a page boundary is
                reached.

        Yields:
            Lists of document dictionaries.

        Raises:
            DataSourceError: On HTTP errors (non-429) or connection
                failures.
        """
        page = 1
        offset = 0
        cursor: str | None = None
        has_more = True
        pages_fetched = 0

        while has_more:
            pages_fetched += 1
            if pages_fetched > MAX_PAGES:
                logger.warning(
                    "RESTSource stream_batches hit max_pages=%d limit",
                    MAX_PAGES,
                )
                break

            url = self._build_url(page=page, offset=offset, cursor=cursor)

            try:
                data = self._http_client.fetch(url, self._get_headers())
            except Exception as e:
                from urllib.error import HTTPError, URLError

                if isinstance(e, HTTPError | URLError):
                    if isinstance(e, HTTPError) and e.code == 429:
                        retry_after = e.headers.get("Retry-After")
                        if retry_after:
                            import time

                            time.sleep(float(retry_after))
                            continue
                    raise DataSourceError(
                        f"REST API error: {e}",
                        source="rest",
                    ) from e
                raise DataSourceError(
                    f"Connection error: {e}",
                    source="rest",
                ) from e

            results = self._extract_results(data)

            if not results:
                has_more = False
                break

            if "total" in data and isinstance(data["total"], int):
                self._total_count = data["total"]

            yield results

            if self.pagination == "page":
                page += 1
                has_more = len(results) >= self.page_size
            elif self.pagination == "offset":
                offset += len(results)
                has_more = len(results) >= self.page_size
            elif self.pagination == "cursor":
                cursor = data.get("next_cursor") if isinstance(data, dict) else None
                has_more = cursor is not None
            else:
                has_more = False

    def document_count(self) -> int:
        """Return approximate document count.

        Returns the cached total (if the API provided one) or falls
        back to counting documents via iteration.

        Returns:
            An approximate or exact document count.
        """
        if hasattr(self, "_total_count") and self._total_count is not None:
            return self._total_count
        count = 0
        for _ in self.iter_documents():
            count += 1
            if count >= MAX_PAGES * self.page_size:
                break
        return count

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
            str(self.method).upper() in _HTTP_METHODS,
            f"Unsupported HTTP method {self.method!r}",
            field="method",
        )
        report.add(
            "pagination",
            self.pagination in (None, "page", "offset", "cursor"),
            f"Unknown pagination {self.pagination!r} (use page, offset or cursor)",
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
            url = self._build_url(page=1, offset=0, cursor=None)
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
