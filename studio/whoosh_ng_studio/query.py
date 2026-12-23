"""Queries run from the Query Studio page.

A :class:`QueryRequest` says what to search and how (lexical, vector or
hybrid); :func:`run_query` hands it to the engine and returns the hits with
the scores the engine gave, and :func:`explain_hit` says why one hit ranks
where it does. Nothing is scored or re-ranked here.

Typed queries are bounded by :data:`STUDIO_LIMITS` (no leading wildcard,
bounded size and nesting) and :data:`MAX_LIMIT` hits per page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from whoosh.index import Index
from whoosh.sorting import FieldFacet
from whoosh_modern.introspection import describe_schema
from whoosh_modern.searching.explanation import SearchExplanation, explain_lexical
from whoosh_modern.searching.parsing import QueryLimits, parse_query

__all__ = [
    "MAX_LIMIT",
    "STUDIO_LIMITS",
    "Capabilities",
    "QueryHit",
    "QueryRequest",
    "QueryResults",
    "capabilities",
    "explain_hit",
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
        fields: Fields searched by unprefixed terms; ``None`` for every
            indexed text field (``TEXT``, ``KEYWORD``, ``ID``...).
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
            for lexical search; ``vector`` for vector search; for hybrid
            search ``fusion`` and the stages that found the document
            (``lexical``, ``vector``, ``sparse``, ``rerank``). A missing key
            means the stage did not score the document.
        fields: Stored fields.
        ranks: Stage name -> 0-based rank in that stage (hybrid search).
        docnum: Index document number (lexical search).
    """

    rank: int
    doc_id: str
    scores: dict[str, float]
    fields: dict[str, Any] = field(default_factory=dict)
    ranks: dict[str, int] = field(default_factory=dict)
    docnum: int | None = None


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
        sortable = ftype.column_type is not None and not isinstance(ftype, VECTOR | SPARSE)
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
        doc_id = str(fields.get("id", hit.docnum))
        hits.append(QueryHit(rank, doc_id, scores, fields, docnum=hit.docnum))
    return hits


def _fields(index: Index, request: QueryRequest) -> list[str]:
    # The page offers every indexed text field, so "none picked" means all of
    # them, not the engine default (TEXT fields only, which skips KEYWORD).
    if request.fields:
        return list(request.fields)
    return [f.name for f in describe_schema(index.schema) if f.kind == "text" and f.indexed]


def _hybrid_options(index: Index, request: QueryRequest, rerank: bool) -> dict[str, Any]:
    options: dict[str, Any] = {
        "limit": request.limit,
        "offset": request.offset,
        "method": request.method,
        "alpha": request.alpha,
        "fields": _fields(index, request) or None,
        "group": request.group,
    }
    if rerank:
        options["rerank"] = request.rerank
    elif request.rerank:
        raise ValueError("reranking needs an application with a reranker")
    return options


def _parse(index: Index, request: QueryRequest) -> Any:
    return parse_query(
        request.text,
        index.schema,
        fields=_fields(index, request) or None,
        group=request.group,
        limits=STUDIO_LIMITS,
    )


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
    parsed = _parse(index, request)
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
    fused = app.hybrid_search(
        request.text, **_hybrid_options(index, request, capabilities(target).rerank)
    )
    hits = [
        QueryHit(
            r.rank,
            r.doc_id,
            {name: c.score for name, c in r.channels.items()},
            r.fields,
            ranks={name: c.rank for name, c in r.channels.items()},
        )
        for r in fused
    ]
    return QueryResults(hits, None, str(parsed))


def explain_hit(target: Any, request: QueryRequest, hit: QueryHit) -> SearchExplanation | None:
    """Explain why ``hit``, returned by ``run_query(target, request)``, ranks there.

    Lexical hits get the BM25 score tree; hybrid hits get every stage (lexical,
    vector, fusion, rerank) from the same hybrid search. Vector hits have no
    explanation beyond the provider's similarity, so the result is ``None``.

    Args:
        target: The index, or the application that holds it.
        request: The request that returned ``hit``.
        hit: The hit to explain.

    Returns:
        The engine's explanation, or ``None`` for a vector hit or a hit the
        search no longer returns.

    Raises:
        QueryTooCostlyError: If the query goes beyond :data:`STUDIO_LIMITS`.
    """
    index = target if isinstance(target, Index) else target.index
    if request.mode == "lexical":
        if hit.docnum is None:
            return None
        parsed = _parse(index, request)
        limit = request.offset + request.limit
        with index.searcher() as searcher:
            return explain_lexical(searcher, parsed, hit.docnum, doc_id=hit.doc_id, limit=limit)
    if request.mode == "vector":
        return None
    _parse(index, request)  # same limits as run_query
    if not capabilities(target).semantic:
        return None
    app: Any = target  # hybrid needs a SearchApplication
    pairs = app.hybrid_search_explained(
        request.text, **_hybrid_options(index, request, capabilities(target).rerank)
    )
    return next((exp for result, exp in pairs if result.doc_id == hit.doc_id), None)
