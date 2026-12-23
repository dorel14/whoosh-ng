"""Queries run from the Query Studio page.

A :class:`QueryRequest` says what to search and how (lexical, vector or
hybrid); :func:`run_query` hands it to the engine and returns the hits with
the scores the engine gave. Nothing is scored or re-ranked here.

Typed queries are bounded by :data:`STUDIO_LIMITS` (no leading wildcard,
bounded size and nesting) and :data:`MAX_LIMIT` hits per page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from whoosh.index import Index
from whoosh.sorting import FieldFacet
from whoosh_modern.searching.parsing import QueryLimits, parse_query

__all__ = [
    "MAX_LIMIT",
    "STUDIO_LIMITS",
    "Capabilities",
    "QueryHit",
    "QueryRequest",
    "QueryResults",
    "capabilities",
    "run_query",
]

QueryMode = Literal["lexical", "vector", "hybrid"]

#: Bounds on the queries typed in Studio.
STUDIO_LIMITS = QueryLimits()
#: Most hits per page.
MAX_LIMIT = 100


@dataclass(frozen=True)
class QueryRequest:
    """A search asked from the Query Studio page.

    Attributes:
        text: The query as typed.
        mode: ``lexical`` (BM25), ``vector`` or ``hybrid``.
        fields: Fields searched by unprefixed terms; ``None`` for the default.
        group: ``and`` (every term) or ``or`` (any term).
        limit: Hits per page, 1 to :data:`MAX_LIMIT`.
        offset: Hits skipped (paging).
        sort_field: Sortable field to sort lexical hits by; ``None`` sorts by score.
        sort_reverse: Sort descending.
        method: Hybrid fusion, ``rrf`` or ``weighted``.
        alpha: Lexical weight of ``weighted`` fusion, in ``[0, 1]``.
        rerank: Rerank hybrid hits with the application's reranker.
    """

    text: str
    mode: QueryMode = "lexical"
    fields: tuple[str, ...] | None = None
    group: Literal["and", "or"] = "and"
    limit: int = 10
    offset: int = 0
    sort_field: str | None = None
    sort_reverse: bool = False
    method: Literal["rrf", "weighted"] = "rrf"
    alpha: float = 0.5
    rerank: bool = False

    def __post_init__(self) -> None:
        """Check the ranges.

        Raises:
            ValueError: If a value is out of range.
        """
        if self.mode not in ("lexical", "vector", "hybrid"):
            raise ValueError(f"unknown mode {self.mode!r}")
        if not 1 <= self.limit <= MAX_LIMIT:
            raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
        if self.offset < 0:
            raise ValueError("offset must not be negative")
        if not 0.0 <= self.alpha <= 1.0:
            raise ValueError("alpha must be between 0 and 1")


@dataclass(frozen=True)
class Capabilities:
    """What an index can do beyond lexical search.

    Attributes:
        vector: A vector provider is set.
        embed: Query text can be embedded (embedding provider set).
        rerank: A reranker is set.
    """

    vector: bool = False
    embed: bool = False
    rerank: bool = False

    @property
    def semantic(self) -> bool:
        """Vector and hybrid search from typed text are possible."""
        return self.vector and self.embed


@dataclass(frozen=True)
class QueryHit:
    """One hit, with the scores the engine returned.

    Attributes:
        rank: Global rank, 0-based (paging included).
        doc_id: Document id (stored ``id`` field, else the document number).
        scores: Score name -> value, only those the engine gave: ``lexical``
            for lexical search; ``fusion``, ``lexical`` and ``vector`` for
            hybrid search; ``vector`` for vector search.
        fields: Stored fields.
    """

    rank: int
    doc_id: str
    scores: dict[str, float]
    fields: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class QueryResults:
    """A page of hits.

    Attributes:
        hits: The hits of the page, best first.
        total: Matching documents, when the engine counts them (lexical only).
        parsed: The query as the engine parsed it.
    """

    hits: list[QueryHit]
    total: int | None
    parsed: str


def capabilities(target: Any) -> Capabilities:
    """Return what ``target`` (an ``Index`` or a ``SearchApplication``) can do."""
    if isinstance(target, Index):
        return Capabilities()
    return Capabilities(
        vector=target.vector_provider is not None,
        embed=bool(target.can_embed),
        rerank=target.reranker is not None,
    )


def _sort(index: Index, request: QueryRequest) -> dict[str, Any]:
    if request.sort_field is None:
        return {}
    from whoosh_modern.fields.vector import VECTOR
    from whoosh_modern.sparse.field import SPARSE

    try:
        ftype = index.schema[request.sort_field]
        sortable = ftype.column_type is not None and not isinstance(ftype, (VECTOR, SPARSE))
    except KeyError:
        sortable = False
    if not sortable:
        raise ValueError(f"cannot sort by {request.sort_field!r}: not a sortable field")
    return {"sortedby": FieldFacet(request.sort_field, reverse=request.sort_reverse)}


def _lexical_hits(results: Any, offset: int) -> list[QueryHit]:
    hits = []
    for rank, hit in enumerate(results):
        if rank < offset:
            continue
        fields = hit.fields()
        scores = {} if hit.score is None else {"lexical": float(hit.score)}
        hits.append(QueryHit(rank, str(fields.get("id", hit.docnum)), scores, fields))
    return hits


def run_query(target: Any, request: QueryRequest) -> QueryResults:
    """Run ``request`` on ``target`` (an ``Index`` or a ``SearchApplication``).

    Args:
        target: The index, or the application that holds it.
        request: What to search.

    Returns:
        The page of hits.

    Raises:
        QueryTooCostlyError: If the query goes beyond :data:`STUDIO_LIMITS`.
        ValueError: If the mode needs vectors the target does not have, or
            the sort field is not sortable.
    """
    index = target if isinstance(target, Index) else target.index
    parsed = parse_query(
        request.text,
        index.schema,
        fields=list(request.fields) if request.fields else None,
        group=request.group,
        limits=STUDIO_LIMITS,
    )
    if request.mode == "lexical":
        kwargs: dict[str, Any] = {"limit": request.offset + request.limit, **_sort(index, request)}
        if isinstance(target, Index):
            with index.searcher() as searcher:
                results = searcher.search(parsed, **kwargs)
                return QueryResults(
                    _lexical_hits(results, request.offset), len(results), str(parsed)
                )
        results = target.search(parsed, **kwargs)
        return QueryResults(_lexical_hits(results, request.offset), len(results), str(parsed))
    if not capabilities(target).semantic:
        raise ValueError(
            f"{request.mode} search needs a SearchApplication with a vector provider "
            "and an embedding provider"
        )
    app: Any = target  # a SearchApplication: capabilities() said so
    if request.mode == "vector":
        found = app.vector_search(request.text, limit=request.limit, offset=request.offset)
        hits = [QueryHit(r.rank, r.doc_id, {"vector": r.score}, r.fields) for r in found]
        return QueryResults(hits, None, str(parsed))
    options: dict[str, Any] = {
        "limit": request.limit,
        "offset": request.offset,
        "method": request.method,
        "alpha": request.alpha,
        "fields": list(request.fields) if request.fields else None,
        "group": request.group,
    }
    if capabilities(target).rerank:
        options["rerank"] = request.rerank
    fused = app.hybrid_search(request.text, **options)
    hits = [
        QueryHit(
            r.rank,
            r.doc_id,
            {"fusion": r.score, "lexical": r.bm25_score, "vector": r.vector_score},
            r.fields,
        )
        for r in fused
    ]
    return QueryResults(hits, None, str(parsed))
