"""FastAPI plugin for Whoosh-NG.

Provides HTTP endpoints for search, hybrid search, autocomplete, suggest, health, and metrics,
and (:func:`create_hub_app`) a multi-index search over a
:class:`~whoosh_modern.searching.hub.SearchHub`.
All blocking core calls are executed off the event loop via
:func:`whoosh.utils.async_utils.run_sync` so the async server stays responsive.

This module is part of the optional ``api`` extra. ``fastapi`` and ``pydantic``
are **not** installed by default. The ``try/except ImportError`` guard ensures
that importing ``whoosh_fastapi`` without the extra produces a clear error
message pointing to ``pip install whoosh-ng[api]``. This keeps the core
``whoosh``/``whoosh_modern`` packages free of mandatory ASG/HTTP dependencies.

Author: dorel14
Version: 3.1.0
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from typing import Any, Literal

from whoosh import __version_string__
from whoosh.index import Index, LockError
from whoosh.index import IndexError as WhooshIndexError
from whoosh.middleware.context import MiddlewareContext
from whoosh.searching.thread_local import ThreadLocalSearchers
from whoosh.util.async_utils import run_sync

logger = logging.getLogger(__name__)

try:
    from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
    from fastapi.responses import JSONResponse, Response
    from pydantic import BaseModel, Field

    class SortField(BaseModel):
        """One sort key of a search request.

        Attributes:
            field: A sortable field of the schema (one with a column).
            reverse: Sort descending.
        """

        field: str
        reverse: bool = False

    class SearchRequest(BaseModel):
        """Request model for search endpoint.

        Attributes:
            q: The search query string.
            limit: Maximum number of hits to return.
            offset: Number of initial hits to skip.
            facets: Facet names to count (fields, or facets of the index's
                configuration).
            filters: Facet name -> selected value or list of values. A
                range bucket is named by its key in the response, such as
                ``"0..100"``.
            disjunctive: Count a filtered facet without its own filter.
            aggs: Aggregations, as accepted by
                :func:`whoosh_modern.searching.aggregations.aggregations_from_dict`.
            explain: Attach to each hit the explanation of its score and
                rank (``SearchExplanation.to_dict()``); ignored when facets,
                filters or aggregations are asked.
            fields: Fields searched by the unprefixed terms of ``q``; default
                every TEXT field. Each must be a field of the schema.
            group: ``"and"`` (default, every term must match) or ``"or"``
                (any term matches).
            sort: Sort keys, first one first; default by score. Each field
                must be sortable (HTTP 422 otherwise).
        """

        q: str
        limit: int = 10
        offset: int = 0
        facets: list[str] = Field(default_factory=list)
        filters: dict[str, Any] = Field(default_factory=dict)
        disjunctive: bool = True
        aggs: dict[str, Any] = Field(default_factory=dict)
        explain: bool = False
        fields: list[str] | None = None
        group: Literal["and", "or"] = "and"
        sort: list[SortField] = Field(default_factory=list)

    class SearchResponse(BaseModel):
        """Response model for search endpoint.

        Attributes:
            hits: List of matching document hits.
            total: Total number of matching documents.
            limit: Maximum number of hits requested.
            offset: Number of hits skipped.
            facets: Facet name -> value -> count, when facets were asked.
            aggregations: Aggregation results, when aggregations were asked.
        """

        hits: list[dict[str, Any]]
        total: int
        limit: int
        offset: int
        facets: dict[str, dict[str, int]] | None = None
        aggregations: dict[str, Any] | None = None

    class HybridSearchRequest(BaseModel):
        """Request model for the hybrid search endpoint.

        Attributes:
            q: The query text (required, not empty). It is also embedded to
                get the query vector when ``query_vector`` is not given.
            query_vector: Vector of the query; needed when the application has
                no embedding provider.
            limit: Maximum number of hits.
            offset: Number of best fused hits skipped (paging); ranks stay
                global.
            alpha: Weight of the text score in ``"weighted"`` fusion, in
                ``[0, 1]``.
            method: Fusion method, ``"weighted"`` or ``"rrf"``.
            fields: Fields searched by the unprefixed terms of ``q``; each
                must be an indexed field of the schema.
            group: ``"and"`` (every term must match) or ``"or"``.
            expand: Expand the text query (needs a ``query_expansion`` block);
                ``None`` follows the configured default.
            explain: Attach to each hit its full composite explanation
                (``SearchExplanation.to_dict()``).
            rerank: ``True`` reranks (400 ``rerank_unavailable`` when the
                application has no reranker), ``False`` skips the reranker;
                ``None`` reranks when the application has one.
            rerank_top_n: Number of fused candidates sent to the reranker.
            rerank_min_score: Drop the reranked hits scoring below this value.
        """

        q: str = Field(min_length=1)
        query_vector: list[float] | None = Field(default=None, min_length=1)
        limit: int = 10
        offset: int = Field(default=0, ge=0)
        alpha: float = Field(default=0.5, ge=0.0, le=1.0)
        method: Literal["weighted", "rrf"] = "weighted"
        fields: list[str] | None = None
        group: Literal["and", "or"] = "and"
        expand: bool | None = None
        explain: bool = False
        rerank: bool | None = None
        rerank_top_n: int | None = Field(default=None, gt=0)
        rerank_min_score: float | None = None

    class HybridSearchResponse(BaseModel):
        """Response model for the hybrid search endpoint.

        Attributes:
            hits: Hits, best first: ``id``, ``score`` (fused, or reranked),
                ``rank`` (0-based), ``bm25_score``, ``vector_score``,
                ``channels`` (stage -> ``{"score", "rank"}``, only for the
                stages that scored the hit: ``lexical``, ``vector``,
                ``sparse``, ``fusion``, ``rerank``), ``fields`` and, with
                ``explain``, ``explanation``.
            total: Number of hits returned.
            limit: Maximum number of hits requested.
            method: The fusion method used.
            offset: Number of best fused hits skipped.
        """

        hits: list[dict[str, Any]]
        total: int
        limit: int
        method: str
        offset: int = 0

    class MultiSearchRequest(BaseModel):
        """Request model for the multi-index search endpoint.

        Attributes:
            q: The search query string, parsed for each index.
            limit: Maximum number of fused hits.
            fusion: ``"rrf"``, ``"minmax"`` or ``"raw"``.
            indexes: Names of the indexes to search (default all).
            collection: Name of a hub collection to search instead.
            weights: Index name -> weight, overriding the hub's weights.
            per_index_limit: Hits taken from each index before fusion.
            explain: Attach the score explanation of each hit.
            facets: Fields whose values are counted over all matches.
        """

        q: str
        limit: int = 10
        fusion: Literal["rrf", "minmax", "raw"] = "rrf"
        indexes: list[str] | None = None
        collection: str | None = None
        weights: dict[str, float] | None = None
        per_index_limit: int | None = None
        explain: bool = False
        facets: list[str] = Field(default_factory=list)

    class MultiSearchResponse(BaseModel):
        """Response model for the multi-index search endpoint.

        Attributes:
            hits: Fused hits, best first (``index``, ``docnum``, ``score``,
                ``raw_score``, ``rank``, ``index_rank``, ``fields`` and,
                with ``explain``, ``explanation``).
            total: Matching documents over all indexes.
            counts: Matching documents per index.
            errors: Error code of each index that failed.
            facets: Field -> value -> count.
            fusion: The fusion method used.
        """

        hits: list[dict[str, Any]]
        total: int
        counts: dict[str, int]
        errors: dict[str, str]
        facets: dict[str, dict[str, int]]
        fusion: str

    class IndexesResponse(BaseModel):
        """Response model for the hub's index list.

        Attributes:
            indexes: Index name -> default weight.
            collections: Collection name -> member index names.
        """

        indexes: dict[str, float]
        collections: dict[str, list[str]]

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
        *,
        offset: int = 0,
        explain: bool = False,
        fields: list[str] | None = None,
        group: Literal["and", "or"] = "and",
        limits: Any = None,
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
                (e.g. ``limit``).
            searchers: Optional per-thread searchers to reuse; without it a
                searcher is opened and closed for this call.
            offset: Number of top hits to skip.
            explain: Add an ``explanation`` key to each hit
                (``SearchExplanation.to_dict()``).
            fields: Fields searched by the unprefixed query terms.
            group: ``"and"`` or ``"or"`` combination of the query terms.
            limits: Optional ``QueryLimits`` checked on the parsed query.

        Returns:
            A tuple of ``(hits, total)`` where ``hits`` is a list of dicts
            containing ``docnum``, ``score``, and ``fields`` keys, and
            ``total`` is the total number of matching documents.
        """
        from whoosh_modern.searching.parsing import parse_query

        opened: Any = nullcontext(searchers.get()) if searchers is not None else index.searcher()
        with opened as searcher:
            parsed_query = parse_query(
                query, index.schema, fields=fields, group=group, limits=limits
            )
            if offset:
                # The searcher has no offset: collect offset + limit and skip.
                kwargs["limit"] = kwargs.get("limit", 10) + offset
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
            hits: list[dict[str, Any]] = []
            for rank, hit in enumerate(results):
                if rank < offset:
                    continue
                entry: dict[str, Any] = {
                    "docnum": hit.docnum,
                    "score": hit.score,
                    "fields": dict(hit),
                }
                if explain:
                    entry["explanation"] = _explain_hit(searcher, query, parsed_query, hit, rank)
                hits.append(entry)
            return hits, len(results)

    def _explain_hit(searcher: Any, query: str, parsed: Any, hit: Any, rank: int) -> dict[str, Any]:
        """Return the JSON explanation of one search hit."""
        from whoosh_modern.searching.explanation import (
            SearchExplanation,
            StageScore,
            query_terms,
        )

        tree = searcher.explain(parsed, hit.docnum)
        return SearchExplanation(
            query=query,
            parsed_query=str(parsed),
            terms=query_terms(parsed),
            doc_id=str(hit.docnum),
            score=hit.score,
            rank=rank,
            lexical=StageScore(score=tree.score, rank=rank),
            lexical_tree=tree,
        ).to_dict()

    #: Maximum accepted length of a query string.
    MAX_QUERY_LENGTH = 1000

    def _check_query(q: str) -> None:
        """Reject over-long query strings with HTTP 422."""
        if len(q) > MAX_QUERY_LENGTH:
            raise HTTPException(
                status_code=422, detail=f"Query too long (max {MAX_QUERY_LENGTH} characters)"
            )

    def _check_fields(index: Index, fields: list[str] | None) -> None:
        """Reject an empty ``fields`` list, or one naming a field that cannot be searched.

        A field must exist in the schema (dynamic fields included) and be
        indexed: a ``STORED`` field has no postings to search.
        """
        if fields is None:
            return
        if not fields:
            raise HTTPException(status_code=422, detail="fields must not be empty")
        schema = index.schema
        invalid = []
        for name in fields:
            try:
                field_type = schema[name]
            except KeyError:
                invalid.append(name)
                continue
            if not getattr(field_type, "indexed", True):
                invalid.append(name)
        if invalid:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown or non-searchable field(s): {', '.join(invalid)}",
            )

    #: Largest accepted ``offset`` (deep pages cost offset + limit hits).
    MAX_OFFSET = 10_000

    def _check_offset(offset: int) -> None:
        """Reject an ``offset`` outside ``0..MAX_OFFSET`` with HTTP 422."""
        if offset < 0 or offset > MAX_OFFSET:
            raise HTTPException(
                status_code=422, detail=f"offset must be between 0 and {MAX_OFFSET}"
            )

    def _sort_facets(index: Index, sort: list[Any]) -> list[Any] | None:
        """Turn ``sort`` keys into sort facets; HTTP 422 for an unsortable field."""
        if not sort:
            return None
        from whoosh.sorting import FieldFacet
        from whoosh_modern.fields.vector import VECTOR
        from whoosh_modern.sparse.field import SPARSE

        facets = []
        for key in sort:
            try:
                ftype = index.schema[key.field]
                # vector/sparse columns have a column_type but no sort key
                sortable = ftype.column_type is not None and not isinstance(ftype, VECTOR | SPARSE)
            except KeyError:
                sortable = False
            if not sortable:
                raise HTTPException(
                    status_code=422,
                    detail=f"cannot sort by {key.field!r}: not a sortable field",
                )
            facets.append(FieldFacet(key.field, reverse=key.reverse))
        return facets

    def _check_limit(limit: int, max_limit: int) -> None:
        """Reject a ``limit`` outside ``1..max_limit`` with HTTP 422."""
        if limit < 1 or limit > max_limit:
            raise HTTPException(status_code=422, detail=f"limit must be between 1 and {max_limit}")

    #: Extra seconds the event loop waits beyond ``search_timeout`` so the
    #: collector-level ``TimeLimit`` normally fires first.
    _TIMEOUT_GRACE = 1.0

    class InvalidFacetRequestError(ValueError):
        """A facet, filter or aggregation of a search request is invalid."""

    def _run_faceted(
        index: Index,
        query: str,
        searchers: ThreadLocalSearchers | None = None,
        *,
        limit: int = 10,
        facets: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        disjunctive: bool = True,
        aggs: dict[str, Any] | None = None,
        timelimit: float | None = None,
        fields: list[str] | None = None,
        group: Literal["and", "or"] = "and",
        limits: Any = None,
        sortedby: Any = None,
    ) -> dict[str, Any]:
        """Run a search with facet counts and aggregations.

        Args:
            index: The index to search.
            query: The query string.
            searchers: Optional per-thread searchers to reuse.
            limit: Maximum number of hits.
            facets: Facet names to count.
            filters: Facet name -> selected values.
            disjunctive: Count a filtered facet without its own filter.
            aggs: Aggregations as plain data.
            timelimit: Optional time budget in seconds. The main search runs
                under a ``TimeLimitCollector``; the facet recounts and the
                aggregations check the deadline before they start, so the
                worker stops at the next step once it has passed.
            fields: Fields searched by the unprefixed query terms.
            group: ``"and"`` or ``"or"`` combination of the query terms.
            limits: Optional ``QueryLimits`` checked on the parsed query.
            sortedby: Optional sort facets for the hits.

        Returns:
            ``FacetedResults.to_dict()``: ``total``, ``hits``, ``facets``,
            ``filters`` and ``aggregations``.

        Raises:
            InvalidFacetRequestError: If a facet, filter or aggregation is invalid.
            whoosh.searching.TimeLimit: If ``timelimit`` runs out.
        """
        import time

        from whoosh.searching import TimeLimit
        from whoosh_modern.facets import FacetManager
        from whoosh_modern.searching.aggregations import aggregations_from_dict
        from whoosh_modern.searching.faceted import faceted_search
        from whoosh_modern.searching.parsing import parse_query

        try:
            built = aggregations_from_dict(aggs or {})
        except ValueError as exc:
            raise InvalidFacetRequestError(str(exc)) from None
        deadline = None if timelimit is None else time.monotonic() + timelimit
        opened: Any = nullcontext(searchers.get()) if searchers is not None else index.searcher()
        # Parsed before the try: a QueryTooCostlyError is not a facet error.
        parsed = parse_query(query, index.schema, fields=fields, group=group, limits=limits)
        extra: dict[str, Any] = {"sortedby": sortedby} if sortedby else {}
        with opened as searcher:
            if deadline is not None:
                searcher = _DeadlineSearcher(searcher, deadline, TimeLimit)
            try:
                results = faceted_search(
                    searcher,
                    parsed,
                    facets=facets or [],
                    filters=filters,
                    facet_manager=FacetManager(index.schema),
                    disjunctive=disjunctive,
                    limit=limit,
                    aggs=built,
                    **extra,
                )
            except (ValueError, TypeError) as exc:
                raise InvalidFacetRequestError(str(exc)) from None
            return results.to_dict()

    from whoosh_modern.searching.deadline import DeadlineSearcher as _DeadlineSearcher

    def _error_code(exc: BaseException) -> tuple[int, str, str]:
        """Return the HTTP status, code and public message of a core exception."""
        from whoosh.fields import UnknownFieldError
        from whoosh.qparser.common import QueryParserError
        from whoosh.searching import TimeLimit
        from whoosh_modern.searching.parsing import QueryTooCostlyError

        if isinstance(exc, InvalidFacetRequestError):
            return 400, "invalid_facets", str(exc)
        if isinstance(exc, QueryTooCostlyError):
            return 400, "query_too_costly", str(exc)
        if isinstance(exc, TimeLimit | TimeoutError):
            return 504, "search_timeout", "Search timed out"
        if isinstance(exc, QueryParserError | UnknownFieldError):
            return 400, "invalid_query", "Invalid query"
        if isinstance(exc, WhooshIndexError | FileNotFoundError):
            return 503, "index_unavailable", "Index unavailable"
        if isinstance(exc, LockError):
            return 503, "index_locked", "Index is locked, retry later"
        return 500, "internal_error", "Internal server error"

    def _error(status: int, code: str, message: str) -> JSONResponse:
        """Build the stable error body ``{"error": {"code", "message"}}``."""
        return JSONResponse(
            status_code=status, content={"error": {"code": code, "message": message}}
        )

    def _map_exception(exc: Exception) -> JSONResponse:
        """Translate a core exception into a stable, non-leaking JSON error."""
        status, code, message = _error_code(exc)
        if code == "internal_error":
            logger.error("Unexpected error", exc_info=exc)
        elif status == 503:
            logger.error("%s: %s", message, exc)
        return _error(status, code, message)

    def _run_hybrid(
        application: Any, request: HybridSearchRequest, kwargs: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Run a hybrid search and return JSON-ready hits (with explanations if asked)."""
        if request.explain:
            pairs = application.hybrid_search_explained(request.q, **kwargs)
        else:
            pairs = [(r, None) for r in application.hybrid_search(request.q, **kwargs)]
        hits: list[dict[str, Any]] = []
        for result, explanation in pairs:
            hit: dict[str, Any] = {
                "id": result.doc_id,
                "score": result.score,
                "rank": result.rank,
                "bm25_score": result.bm25_score,
                "vector_score": result.vector_score,
                "channels": {
                    name: {"score": channel.score, "rank": channel.rank}
                    for name, channel in result.channels.items()
                },
                "fields": result.fields,
            }
            if explanation is not None:
                hit["explanation"] = explanation.to_dict()
            hits.append(hit)
        return hits

    def _mount_enrichment(app: FastAPI, store: Any, base: str, guard: list[Any]) -> None:
        """Mount the enrichment queue routes (status, pause, resume, retry-failed)."""

        @app.get(f"{base}/status", dependencies=guard)
        async def enrichment_status(index_id: str | None = None) -> dict[str, Any]:
            """Queue state per index and kind: ``queues`` and the generic ``jobs`` view."""
            queues = await run_sync(store.status, index_id)
            return {
                "queues": [q.to_dict() for q in queues],
                "jobs": [q.report().to_dict() for q in queues],
            }

        @app.post(f"{base}/pause", dependencies=guard)
        async def enrichment_pause(index_id: str, kind: str | None = None) -> dict[str, Any]:
            """Stop runners from claiming the queue; nothing is dropped."""
            await run_sync(store.pause, index_id, kind)
            return {"index_id": index_id, "kind": kind, "paused": True}

        @app.post(f"{base}/resume", dependencies=guard)
        async def enrichment_resume(index_id: str, kind: str | None = None) -> dict[str, Any]:
            """Let runners claim the queue again (all kinds when ``kind`` is omitted)."""
            await run_sync(store.resume, index_id, kind)
            return {"index_id": index_id, "kind": kind, "paused": False}

        @app.post(f"{base}/retry-failed", dependencies=guard)
        async def enrichment_retry(index_id: str) -> dict[str, Any]:
            """Send the dead-lettered jobs of the index back to ``ready``."""
            return {
                "index_id": index_id,
                "requeued": await run_sync(store.requeue_failed, index_id),
            }

    def create_app(
        index: Index,
        *,
        prefix: str = "/api/v1",
        autocomplete: Any = None,
        auth: Callable[..., Any] | None = None,
        max_limit: int = 100,
        search_timeout: float | None = 10.0,
        metrics: bool = False,
        metrics_registry: Any = None,
        application: Any = None,
        enrichment: Any = None,
        query_limits: Any = None,
    ) -> FastAPI:
        """Create a FastAPI application for Whoosh-NG.

        Args:
            index: An Index instance to expose via API.
            prefix: API endpoint prefix (default: ``/api/v1``).
            autocomplete: Optional AutocompleteProvider for the autocomplete
                endpoint.
            auth: Optional FastAPI dependency applied to every route except
                ``/health``. It should raise ``HTTPException`` (401/403) to
                reject a request. It also guards the autocomplete
                WebSocket, so take ``HTTPConnection``, not ``Request``
                (FastAPI cannot give a ``Request`` to a WebSocket route).
            max_limit: Upper bound for ``limit`` parameters; larger or
                non-positive values are rejected with HTTP 422.
            search_timeout: Seconds allowed for a search (default 10.0,
                ``None`` disables). The search runs in a worker thread under a
                whoosh ``TimeLimitCollector`` and an outer ``asyncio`` timeout.
                On expiry the response is HTTP 504 ``search_timeout``; partial
                results are never returned.
            metrics: Expose Prometheus metrics at ``GET /metrics`` (root of
                the app, not under ``prefix``; guarded by ``auth``) and count
                the successful searches (``whoosh_searches_total``,
                ``whoosh_search_duration_seconds``). Needs
                ``pip install whoosh-ng[metrics]``.
            metrics_registry: Prometheus registry to use; default the
                ``prometheus_client`` global registry.
            application: Optional built
                :class:`~whoosh_modern.application.SearchApplication`. When
                given, ``POST {prefix}/hybrid-search`` is mounted (same
                ``auth``, ``max_limit``, ``search_timeout`` and ``metrics``
                as ``/search``). Without it the route does not exist (404).
            enrichment: Optional ``SqliteEnrichmentStore``. When given, the
                enrichment queue routes are mounted under
                ``{prefix}/enrichment`` (same ``auth``): ``GET /status``,
                ``POST /pause``, ``POST /resume`` and ``POST /retry-failed``.
                Without it they do not exist (404).
            query_limits: Optional
                :class:`~whoosh_modern.searching.parsing.QueryLimits` checked
                on the query of ``/search`` and ``/hybrid-search``: a query
                beyond them gets 400 ``query_too_costly``. Default ``None``
                checks nothing; pass ``QueryLimits()`` for a public search box.

        Raises:
            ImportError: If ``metrics`` is true and ``prometheus_client`` is
                not installed.

        Search and suggest errors use the shape
        ``{"error": {"code": ..., "message": ...}}``: 400 ``invalid_query``,
        503 ``index_unavailable`` / ``index_locked``, 504 ``search_timeout``,
        500 ``internal_error`` (details are logged, never returned).
        Auth and validation errors keep FastAPI's ``{"detail": ...}`` shape.
        ``/hybrid-search`` adds 400 ``vector_search_unavailable`` (the
        application has no vector provider) and 400 ``query_vector_required``
        (no ``query_vector`` and no embedding provider), and 400
        ``rerank_unavailable`` (``rerank`` is true but the application has no
        reranker).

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

        app = FastAPI(title="Whoosh-NG API", version=__version_string__, lifespan=lifespan)
        app.state.searchers = searchers
        guard: list[Any] = [Depends(auth)] if auth is not None else []

        metrics_mw: Any = None
        if metrics:
            try:
                from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
            except ImportError as exc:
                raise ImportError(
                    "create_app(metrics=True) requires prometheus-client. "
                    "Install with: pip install whoosh-ng[metrics]"
                ) from exc
            from whoosh.middleware.metrics import PrometheusMiddleware

            registry = REGISTRY if metrics_registry is None else metrics_registry
            # Raises ImportError naming the ``metrics`` extra when missing.
            metrics_mw = PrometheusMiddleware(registry)

            @app.get("/metrics", include_in_schema=False, dependencies=guard)
            async def metrics_endpoint() -> Response:
                """Prometheus text exposition of the registry."""
                return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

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
            if metrics_mw is None:
                return await _search(request)
            context = MiddlewareContext("search")
            context = metrics_mw.before_search(context)
            result = await _search(request)
            if not isinstance(result, JSONResponse):  # error responses are not counted
                metrics_mw.after_search(context)
            return result

        async def _search(request: SearchRequest) -> Any:
            """Validate and run a search request."""
            _check_query(request.q)
            _check_limit(request.limit, max_limit)
            _check_offset(request.offset)
            _check_fields(index, request.fields)
            sortedby = _sort_facets(index, request.sort)
            if request.facets or request.filters or request.aggs:
                return await _faceted_endpoint(request, sortedby)
            kwargs: dict[str, Any] = {
                "limit": request.limit,
                "offset": request.offset,
                "explain": request.explain,
                "fields": request.fields,
                "group": request.group,
                "limits": query_limits,
            }
            if sortedby:
                kwargs["sortedby"] = sortedby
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

        async def _faceted_endpoint(request: SearchRequest, sortedby: Any = None) -> Any:
            """Answer a search request that asks for facets or aggregations."""
            call = run_sync(
                _run_faceted,
                index,
                request.q,
                searchers,
                limit=request.limit + request.offset,
                facets=request.facets,
                filters=request.filters,
                disjunctive=request.disjunctive,
                aggs=request.aggs,
                timelimit=search_timeout,
                fields=request.fields,
                group=request.group,
                limits=query_limits,
                sortedby=sortedby,
            )
            try:
                if search_timeout is None:
                    out = await call
                else:
                    out = await asyncio.wait_for(call, timeout=search_timeout + _TIMEOUT_GRACE)
            except Exception as exc:
                return _map_exception(exc)
            return {
                "hits": out["hits"][request.offset :],
                "total": out["total"],
                "limit": request.limit,
                "offset": request.offset,
                "facets": out["facets"],
                "aggregations": out["aggregations"],
            }

        if enrichment is not None:
            _mount_enrichment(app, enrichment, f"{prefix}/enrichment", guard)

        if application is not None:

            @app.post(
                f"{prefix}/hybrid-search", response_model=HybridSearchResponse, dependencies=guard
            )
            async def hybrid_search_endpoint(request: HybridSearchRequest) -> Any:
                """Hybrid search endpoint.

                summary: Hybrid search
                description: Fuses the text (BM25) and vector rankings of the
                    SearchApplication, optionally with the full explanation of
                    each hit.
                """
                if metrics_mw is None:
                    return await _hybrid(request)
                context = MiddlewareContext("search")
                context = metrics_mw.before_search(context)
                result = await _hybrid(request)
                if not isinstance(result, JSONResponse):  # error responses are not counted
                    metrics_mw.after_search(context)
                return result

            async def _hybrid(request: HybridSearchRequest) -> Any:
                """Validate and run a hybrid search request."""
                _check_query(request.q)
                _check_limit(request.limit, max_limit)
                _check_offset(request.offset)
                if application.vector_provider is None:
                    return _error(
                        400,
                        "vector_search_unavailable",
                        "Hybrid search needs a vector provider",
                    )
                if request.query_vector is None and not application.can_embed:
                    return _error(
                        400,
                        "query_vector_required",
                        "Give query_vector: the application has no embedding provider",
                    )
                if request.rerank and getattr(application, "reranker", None) is None:
                    return _error(
                        400,
                        "rerank_unavailable",
                        "Reranking needs a reranker: the application has none",
                    )
                try:
                    _check_fields(application.index, request.fields)
                except RuntimeError:  # index not built yet
                    return _error(503, "index_unavailable", "Index unavailable")
                if query_limits is not None:
                    from whoosh_modern.searching.parsing import parse_query

                    try:
                        parse_query(
                            request.q,
                            application.index.schema,
                            fields=request.fields,
                            group=request.group,
                            limits=query_limits,
                        )
                    except Exception as exc:  # query_too_costly, invalid_query
                        return _map_exception(exc)
                kwargs: dict[str, Any] = {
                    "timelimit": search_timeout,
                    "query_vector": request.query_vector,
                    "limit": request.limit,
                    "offset": request.offset,
                    "alpha": request.alpha,
                    "method": request.method,
                    "fields": request.fields,
                    "group": request.group,
                }
                if request.expand is not None:
                    kwargs["expand"] = request.expand
                if request.rerank is not None:
                    kwargs["rerank"] = request.rerank
                if request.rerank_top_n is not None:
                    kwargs["rerank_top_n"] = request.rerank_top_n
                if request.rerank_min_score is not None:
                    kwargs["rerank_min_score"] = request.rerank_min_score
                try:
                    call = run_sync(_run_hybrid, application, request, kwargs)
                    if search_timeout is None:
                        hits = await call
                    else:
                        # The inner deadline (timelimit) normally stops the worker
                        # first; the grace keeps the outer timeout as a backstop.
                        hits = await asyncio.wait_for(call, timeout=search_timeout + _TIMEOUT_GRACE)
                except ValueError as exc:  # e.g. a query_vector of the wrong size
                    logger.info("Invalid hybrid search request: %s", exc)
                    return _error(400, "invalid_request", "Invalid request")
                except RuntimeError:
                    return _error(503, "index_unavailable", "Index unavailable")
                except Exception as exc:
                    return _map_exception(exc)
                return {
                    "hits": hits,
                    "total": len(hits),
                    "limit": request.limit,
                    "method": request.method,
                    "offset": request.offset,
                }

        @app.get(f"{prefix}/autocomplete", response_model=AutocompleteResponse, dependencies=guard)
        # Plain def: FastAPI runs it in its thread pool, off the event loop.
        def autocomplete_endpoint(q: str, limit: int = 10) -> dict[str, Any]:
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
        def suggest_endpoint(q: str) -> Any:  # plain def: runs off the event loop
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
        # The sub-app routes have no prefix: the mount point provides it.
        api_app = create_app(
            index, prefix="", auth=auth, max_limit=max_limit, search_timeout=search_timeout
        )
        app.mount(prefix, api_app)

    def _run_multi_search(hub: Any, request: MultiSearchRequest) -> dict[str, Any]:
        """Run a hub search and return a JSON-ready body (errors as codes)."""
        results = hub.search(
            request.q,
            limit=request.limit,
            collection=request.collection,
            indexes=request.indexes,
            weights=request.weights,
            fusion=request.fusion,
            per_index_limit=request.per_index_limit,
            explain=request.explain,
            facets=request.facets,
        )
        body = results.to_dict()
        for name, exc in results.errors.items():
            logger.warning("Index %r failed in a multi-index search: %r", name, exc)
        body["errors"] = {name: _error_code(exc)[1] for name, exc in results.errors.items()}
        body["facets"] = {facet: _string_keys(values) for facet, values in results.facets.items()}
        return body

    def _string_keys(values: dict[Any, int]) -> dict[str, int]:
        """Key facet counts by their JSON text, summing values that collide.

        ``True`` becomes ``"true"`` and ``None`` ``"null"``, as in JSON; bytes
        are decoded. Values with the same text (``1`` and ``"1"``) are summed.
        """
        merged: dict[str, int] = {}
        for value, count in values.items():
            if isinstance(value, bool):
                key = "true" if value else "false"
            elif value is None:
                key = "null"
            elif isinstance(value, bytes):
                key = value.decode("utf-8", "replace")
            else:
                key = str(value)
            merged[key] = merged.get(key, 0) + count
        return dict(sorted(merged.items(), key=lambda item: (-item[1], item[0])))

    def create_hub_app(
        hub: Any,
        *,
        prefix: str = "/api/v1",
        auth: Callable[..., Any] | None = None,
        max_limit: int = 100,
        search_timeout: float | None = 10.0,
    ) -> FastAPI:
        """Create a FastAPI application searching several indexes at once.

        Routes, under ``prefix``: ``GET /health``, ``GET /indexes`` (names,
        weights and collections) and ``POST /multi-search``
        (:class:`MultiSearchRequest` -> :class:`MultiSearchResponse`).

        Args:
            hub: A :class:`~whoosh_modern.searching.hub.SearchHub`.
            prefix: API endpoint prefix (default: ``/api/v1``).
            auth: Optional FastAPI dependency applied to every route except
                ``/health``, see :func:`create_app`.
            max_limit: Upper bound for ``limit`` and ``per_index_limit``.
            search_timeout: Seconds allowed for a search (``None`` disables).
                On expiry the response is HTTP 504 ``search_timeout``; the
                search thread is not interrupted and finishes in the
                background.

        An unknown index or collection gives HTTP 404 ``unknown_index``;
        ``collection`` with ``indexes`` or a negative weight gives HTTP 400
        ``invalid_request``. An index that fails does not fail the request:
        its error code (as in :func:`create_app`) is in ``errors``.

        Returns:
            The FastAPI application.
        """
        app = FastAPI(title="Whoosh-NG Multi-Index API", version=__version_string__)
        guard: list[Any] = [Depends(auth)] if auth is not None else []

        @app.get(f"{prefix}/health", response_model=HealthResponse)
        async def health_check() -> dict[str, str]:
            """Return the service health status."""
            return {"status": "ok"}

        @app.get(f"{prefix}/indexes", response_model=IndexesResponse, dependencies=guard)
        async def list_indexes() -> dict[str, Any]:
            """List the hub's indexes with their weights, and its collections."""
            return {
                "indexes": hub.weights(),
                "collections": hub.collections(),
            }

        @app.post(f"{prefix}/multi-search", response_model=MultiSearchResponse, dependencies=guard)
        async def multi_search_endpoint(request: MultiSearchRequest) -> Any:
            """Search several indexes and return the fused hits."""
            _check_query(request.q)
            _check_limit(request.limit, max_limit)
            if request.per_index_limit is not None:
                _check_limit(request.per_index_limit, max_limit)
            try:
                call = run_sync(_run_multi_search, hub, request)
                if search_timeout is None:
                    return await call
                return await asyncio.wait_for(call, timeout=search_timeout)
            except KeyError:
                return _error(404, "unknown_index", "Unknown index or collection")
            except ValueError:
                return _error(400, "invalid_request", "Invalid request")
            except Exception as exc:
                return _map_exception(exc)

        return app

except ImportError as exc:
    raise ImportError(
        "FastAPI plugin requires fastapi. Install with: pip install whoosh-ng[api]"
    ) from exc


__all__ = [
    "create_app",
    "create_hub_app",
    "mount",
    "MultiSearchRequest",
    "MultiSearchResponse",
    "IndexesResponse",
    "HybridSearchRequest",
    "HybridSearchResponse",
    "SearchRequest",
    "SearchResponse",
    "AutocompleteResponse",
    "HealthResponse",
]
