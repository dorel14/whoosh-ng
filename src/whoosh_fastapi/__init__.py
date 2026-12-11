"""FastAPI plugin for Whoosh-NG.

Provides HTTP endpoints for search, autocomplete, suggest, health, and metrics.
All blocking core calls are executed off the event loop via
:func:`whoosh.utils.async_utils.run_sync` so the async server stays responsive.

This module is part of the optional ``api`` extra. ``fastapi`` and ``pydantic``
are **not** installed by default. The ``try/except ImportError`` guard ensures
that importing ``whoosh_fastapi`` without the extra produces a clear error
message pointing to ``pip install whoosh-ng[api]``. This keeps the core
``whoosh``/``whoosh_modern`` packages free of mandatory ASG/HTTP dependencies.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from typing import Any

from whoosh.index import Index, LockError
from whoosh.index import IndexError as WhooshIndexError
from whoosh.searching.thread_local import ThreadLocalSearchers
from whoosh.util.async_utils import run_sync

logger = logging.getLogger(__name__)

try:
    from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel

    class SearchRequest(BaseModel):
        """Request model for search endpoint.

        Attributes:
            q: The search query string.
            limit: Maximum number of hits to return.
            offset: Number of initial hits to skip.
        """

        q: str
        limit: int = 10
        offset: int = 0

    class SearchResponse(BaseModel):
        """Response model for search endpoint.

        Attributes:
            hits: List of matching document hits.
            total: Total number of matching documents.
            limit: Maximum number of hits requested.
            offset: Number of hits skipped.
        """

        hits: list[dict[str, Any]]
        total: int
        limit: int
        offset: int

    class AutocompleteResponse(BaseModel):
        """Response model for autocomplete endpoint.

        Attributes:
            suggestions: List of autocomplete suggestion strings.
        """

        suggestions: list[str]

    class HealthResponse(BaseModel):
        """Response model for health endpoint.

        Attributes:
            status: Current service health status.
        """

        status: str

    def _run_search(
        index: Index,
        query: str,
        timelimit: float | None = None,
        searchers: ThreadLocalSearchers | None = None,
        **kwargs: Any,
    ) -> tuple[list[dict[str, Any]], int]:
        """Execute a Whoosh search query and return hits with total count.

        Args:
            index: An open Whoosh Index instance to search.
            query: The query string to parse and execute.
            timelimit: Optional time budget in seconds. When exceeded, the
                collector stops the search and ``whoosh.searching.TimeLimit``
                is raised (partial results are discarded).
            **kwargs: Additional keyword arguments forwarded to the searcher
                (e.g. ``limit``, ``offset``).
            searchers: Optional per-thread searchers to reuse; without it a
                searcher is opened and closed for this call.

        Returns:
            A tuple of ``(hits, total)`` where ``hits`` is a list of dicts
            containing ``docnum``, ``score``, and ``fields`` keys, and
            ``total`` is the total number of matching documents.
        """
        from whoosh.qparser import QueryParser

        opened: Any = nullcontext(searchers.get()) if searchers is not None else index.searcher()
        with opened as searcher:
            default_field = index.schema.names()[0] if index.schema.names() else "content"
            parser = QueryParser(default_field, index.schema)
            parsed_query = parser.parse(query)
            if timelimit is None:
                results = searcher.search(parsed_query, **kwargs)
            else:
                from whoosh.collectors import TimeLimitCollector

                # use_alarm=False: signal handlers can only be set in the main
                # thread, and this runs in a worker thread.
                collector = TimeLimitCollector(
                    searcher.collector(**kwargs), timelimit, use_alarm=False
                )
                searcher.search_with_collector(parsed_query, collector)
                results = collector.results()
            hits = [
                {"docnum": hit.docnum, "score": hit.score, "fields": dict(hit)} for hit in results
            ]
            return hits, len(results)

    #: Maximum accepted length of a query string.
    MAX_QUERY_LENGTH = 1000

    def _check_query(q: str) -> None:
        """Reject over-long query strings with HTTP 422."""
        if len(q) > MAX_QUERY_LENGTH:
            raise HTTPException(
                status_code=422, detail=f"Query too long (max {MAX_QUERY_LENGTH} characters)"
            )

    def _check_limit(limit: int, max_limit: int) -> None:
        """Reject a ``limit`` outside ``1..max_limit`` with HTTP 422."""
        if limit < 1 or limit > max_limit:
            raise HTTPException(status_code=422, detail=f"limit must be between 1 and {max_limit}")

    #: Extra seconds the event loop waits beyond ``search_timeout`` so the
    #: collector-level ``TimeLimit`` normally fires first.
    _TIMEOUT_GRACE = 1.0

    def _error(status: int, code: str, message: str) -> JSONResponse:
        """Build the stable error body ``{"error": {"code", "message"}}``."""
        return JSONResponse(
            status_code=status, content={"error": {"code": code, "message": message}}
        )

    def _map_exception(exc: Exception) -> JSONResponse:
        """Translate a core exception into a stable, non-leaking JSON error."""
        from whoosh.fields import UnknownFieldError
        from whoosh.qparser.common import QueryParserError
        from whoosh.searching import TimeLimit

        if isinstance(exc, TimeLimit | TimeoutError):
            return _error(504, "search_timeout", "Search timed out")
        if isinstance(exc, QueryParserError | UnknownFieldError):
            return _error(400, "invalid_query", "Invalid query")
        if isinstance(exc, WhooshIndexError | FileNotFoundError):
            logger.error("Index unavailable: %s", exc)
            return _error(503, "index_unavailable", "Index unavailable")
        if isinstance(exc, LockError):
            logger.error("Index locked: %s", exc)
            return _error(503, "index_locked", "Index is locked, retry later")
        logger.error("Unexpected error", exc_info=exc)
        return _error(500, "internal_error", "Internal server error")

    def create_app(
        index: Index,
        *,
        prefix: str = "/api/v1",
        autocomplete: Any = None,
        auth: Callable[..., Any] | None = None,
        max_limit: int = 100,
        search_timeout: float | None = 10.0,
    ) -> FastAPI:
        """Create a FastAPI application for Whoosh-NG.

        Args:
            index: An Index instance to expose via API.
            prefix: API endpoint prefix (default: ``/api/v1``).
            autocomplete: Optional AutocompleteProvider for the autocomplete
                endpoint.
            auth: Optional FastAPI dependency applied to every route except
                ``/health``. It should raise ``HTTPException`` (401/403) to
                reject a request.
            max_limit: Upper bound for ``limit`` parameters; larger or
                non-positive values are rejected with HTTP 422.
            search_timeout: Seconds allowed for a search (default 10.0,
                ``None`` disables). The search runs in a worker thread under a
                whoosh ``TimeLimitCollector`` and an outer ``asyncio`` timeout.
                On expiry the response is HTTP 504 ``search_timeout``; partial
                results are never returned.

        Search and suggest errors use the shape
        ``{"error": {"code": ..., "message": ...}}``: 400 ``invalid_query``,
        503 ``index_unavailable`` / ``index_locked``, 504 ``search_timeout``,
        500 ``internal_error`` (details are logged, never returned).
        Auth and validation errors keep FastAPI's ``{"detail": ...}`` shape.

        Returns:
            A configured FastAPI application with search, autocomplete,
            suggest, and health routes mounted under the given prefix.
        """
        # One reusable searcher per worker thread (searchers are not
        # thread-safe), closed when the app shuts down.
        searchers = ThreadLocalSearchers(index)

        @asynccontextmanager
        async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
            try:
                yield
            finally:
                searchers.close()

        app = FastAPI(title="Whoosh-NG API", version="5.1.0", lifespan=lifespan)
        app.state.searchers = searchers
        guard: list[Any] = [Depends(auth)] if auth is not None else []

        @app.get(f"{prefix}/health", response_model=HealthResponse)
        async def health_check() -> dict[str, str]:
            """Health check endpoint.

            summary: Health Check
            description: Returns the current health status of the Whoosh-NG API service.
            """
            return {"status": "ok"}

        @app.post(f"{prefix}/search", response_model=SearchResponse, dependencies=guard)
        async def search_endpoint(request: SearchRequest) -> Any:
            """Search endpoint.

            summary: Search
            description: Executes a search query against the configured Whoosh-NG
                index and returns matching documents with scores and total count.
            """
            _check_query(request.q)
            _check_limit(request.limit, max_limit)
            kwargs: dict[str, Any] = {"limit": request.limit}
            try:
                if search_timeout is None:
                    hits, total = await run_sync(
                        _run_search, index, request.q, searchers=searchers, **kwargs
                    )
                else:
                    hits, total = await asyncio.wait_for(
                        run_sync(
                            _run_search,
                            index,
                            request.q,
                            search_timeout,
                            searchers=searchers,
                            **kwargs,
                        ),
                        timeout=search_timeout + _TIMEOUT_GRACE,
                    )
            except Exception as exc:
                return _map_exception(exc)
            return {"hits": hits, "total": total, "limit": request.limit, "offset": request.offset}

        @app.get(f"{prefix}/autocomplete", response_model=AutocompleteResponse, dependencies=guard)
        async def autocomplete_endpoint(q: str, limit: int = 10) -> dict[str, Any]:
            """Autocomplete endpoint.

            summary: Autocomplete
            description: Returns autocomplete suggestions for the given query
                prefix using the configured AutocompleteProvider.
            """
            _check_query(q)
            _check_limit(limit, max_limit)
            if autocomplete is None:
                return {"suggestions": []}
            hits = autocomplete.search(q, limit=limit)
            return {"suggestions": [hit.text for hit in hits]}

        @app.websocket(f"{prefix}/autocomplete/ws", dependencies=guard)
        async def autocomplete_ws(websocket: WebSocket) -> None:
            """WebSocket autocomplete endpoint.

            Accepts persistent WebSocket connections. The client sends JSON
            payloads with a ``q`` key containing the query prefix, and the
            server responds with JSON payloads containing a ``suggestions``
            list.

            Example client message::

                {"q": "pyth"}

            Example client message with custom limit::

                {"q": "pyth", "limit": 5}

            Example server response::

                {"suggestions": ["python", "pythagorean"]}
            """
            await websocket.accept()
            try:
                while True:
                    payload = await websocket.receive_json()
                    query = payload.get("q", "")
                    limit_raw = payload.get("limit", 10)
                    try:
                        limit = int(limit_raw)
                    except (TypeError, ValueError):
                        logger.warning("Invalid 'limit' value in WebSocket: %s", limit_raw)
                        await websocket.send_json(
                            {"error": "Invalid 'limit' value. Must be an integer."}
                        )
                        continue
                    if not 1 <= limit <= max_limit:
                        await websocket.send_json(
                            {"error": f"'limit' must be between 1 and {max_limit}."}
                        )
                        continue
                    if not isinstance(query, str) or len(query) > MAX_QUERY_LENGTH:
                        await websocket.send_json({"error": "Invalid or too long 'q'."})
                        continue
                    if autocomplete is None:
                        await websocket.send_json({"suggestions": []})
                    else:
                        hits = await run_sync(autocomplete.search, query, limit=limit)
                        await websocket.send_json({"suggestions": [hit.text for hit in hits]})
            except WebSocketDisconnect:
                logger.info("WebSocket client disconnected from autocomplete.")
            except Exception as exc:  # pragma: no cover - safety net
                logger.error("Unexpected error in autocomplete WebSocket: %s", exc, exc_info=True)
                with suppress(RuntimeError):
                    await websocket.send_json({"error": "Internal server error"})

        @app.get(f"{prefix}/suggest", dependencies=guard)
        async def suggest_endpoint(q: str) -> Any:
            """Suggest endpoint.

            summary: Suggest
            description: Returns spelling suggestions for the given query term
                using the Whoosh-NG spell-checker.
            """
            _check_query(q)
            try:
                searcher = searchers.get()
                fieldname = index.schema.names()[0] if index.schema.names() else "content"
                return {"suggestions": searcher.suggest(fieldname, q)}
            except Exception as exc:
                return _map_exception(exc)

        return app

    def mount(
        app: FastAPI,
        index: Index,
        *,
        prefix: str = "/api/v1",
        auth: Callable[..., Any] | None = None,
        max_limit: int = 100,
        search_timeout: float | None = 10.0,
    ) -> None:
        """Mount Whoosh-NG API routes onto an existing FastAPI application.

        Args:
            app: Existing FastAPI application to mount routes on.
            index: Index instance to expose via the mounted routes.
            prefix: API endpoint prefix (default: ``/api/v1``).
            auth: Optional auth dependency, see :func:`create_app`.
            max_limit: Upper bound for ``limit`` parameters.
            search_timeout: Search time budget, see :func:`create_app`.
        """
        api_app = create_app(
            index, prefix=prefix, auth=auth, max_limit=max_limit, search_timeout=search_timeout
        )
        app.mount(prefix, api_app)

except ImportError as exc:
    raise ImportError(
        "FastAPI plugin requires fastapi. Install with: pip install whoosh-ng[api]"
    ) from exc


__all__ = [
    "create_app",
    "mount",
    "SearchRequest",
    "SearchResponse",
    "AutocompleteResponse",
    "HealthResponse",
]
