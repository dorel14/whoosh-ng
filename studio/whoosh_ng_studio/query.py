"""Queries run from the Query Studio page.

A :class:`QueryRequest` says what to search and how (lexical, vector or
hybrid); :func:`run_query` hands it to the engine and returns the hits with
the scores the engine gave, and :func:`explain_hit` says why one hit ranks
where it does. Nothing is scored or re-ranked here.

Typed queries are bounded by :data:`STUDIO_LIMITS` (no leading wildcard,
bounded size and nesting) and :data:`MAX_LIMIT` hits per page.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from itertools import islice
from typing import Any, Literal

from whoosh import query as wq
from whoosh.index import Index
from whoosh.sorting import Count, FieldFacet
from whoosh_modern.introspection import describe_schema
from whoosh_modern.searching.explanation import SearchExplanation, explain_lexical
from whoosh_modern.searching.parsing import QueryLimits, QueryTooCostlyError, parse_query

__all__ = [
    "MAX_LIMIT",
    "STUDIO_LIMITS",
    "Capabilities",
    "QueryHit",
    "QueryRequest",
    "QueryResults",
    "Scenario",
    "Suggestions",
    "capabilities",
    "explain_hit",
    "facet_fields",
    "id_field",
    "naming_fields",
    "run_query",
    "suggest",
]

QueryMode = Literal["lexical", "vector", "hybrid"]

#: Bounds on the queries typed in Studio. A word makes one clause per field searched, so the
#: default (64) would refuse six words on a catalog with a name field per language.
STUDIO_LIMITS = QueryLimits(max_clauses=256)
#: Most hits per page.
MAX_LIMIT = 100
#: Most values returned per facet, most frequent first.
FACET_VALUES = 20
#: Field types offered as facets: their terms are whole values.
_FACET_TYPES = frozenset({"KEYWORD", "BOOLEAN"})
#: Most distinct values of an ``ID`` field offered as a facet (a class, a
#: category path...); beyond, or when most documents have their own value, the
#: field is an identifier.
MAX_ID_VALUES = 1000
#: Names of the fields that say what a document is (also as an ending: ``product_name``).
#: Without accents: "Libellé" counts as "libelle".
_NAMING = (
    "title",
    "titre",
    "name",
    "nom",
    "designation",
    "label",
    "libelle",
    "intitule",
    "subject",
    "sujet",
    "message",
)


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
        filters: ``(field, value)`` pairs that hits must have (facets):
            values of one field are alternatives, fields are all required.
            Lexical and hybrid search only.
        language: Search in this language only, one of
            :attr:`Capabilities.languages`; ``None`` for every language.
            With ``fields``, those fields are searched, among the documents
            in this language. Lexical and hybrid search only.
        fuzzy: Also find the close spellings of each word. Lexical and hybrid
            search only.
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
    filters: tuple[tuple[str, str], ...] = ()
    language: str | None = None
    fuzzy: bool = False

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
        if self.filters and self.mode == "vector":
            raise ValueError("vector search does not take facet filters")
        if self.language is not None and self.mode == "vector":
            raise ValueError("vector search covers every language")


@dataclass(frozen=True)
class Scenario:
    """A ready-made search offered on the Query Studio page of an index.

    Attributes:
        name: Short label.
        query: The query text.
        mode: ``lexical``, ``vector`` or ``hybrid``.
        language: Language to search in (see :attr:`QueryRequest.language`).
        group: ``and`` (every term) or ``or`` (any term).
        hint: What the search shows, in a few words.
        fuzzy: Accept typos.
    """

    name: str
    query: str
    mode: QueryMode = "lexical"
    language: str | None = None
    group: Literal["and", "or"] = "and"
    hint: str = ""
    fuzzy: bool = False

    def __post_init__(self) -> None:
        """Check the settings when Studio starts, not when the scenario is clicked.

        Raises:
            ValueError: If the query is empty or a setting is not valid.
        """
        if not isinstance(self.query, str):  # an unquoted barcode in a YAML file
            raise ValueError(f"the query of scenario {self.name!r} must be text")
        if not self.query.strip():
            raise ValueError(f"scenario {self.name!r} has no query")
        QueryRequest(self.query, mode=self.mode, group=self.group, language=self.language)


@dataclass(frozen=True)
class Capabilities:
    """What an index can do beyond lexical search.

    Attributes:
        vector: A vector provider is set.
        embed: Query text can be embedded (embedding provider set).
        rerank: A reranker is set.
        languages: Language codes that can be searched on their own.
    """

    vector: bool = False
    embed: bool = False
    rerank: bool = False
    languages: tuple[str, ...] = ()

    @property
    def semantic(self) -> bool:
        """Vector and hybrid search from typed text are possible."""
        return self.vector and self.embed


@dataclass(frozen=True)
class QueryHit:
    """One hit, with the scores the engine returned.

    Attributes:
        rank: Global rank, 0-based (paging included).
        doc_id: Document id (see :func:`id_field`), else the document number.
        scores: Score name -> value, only those the engine gave: ``lexical``
            for lexical search; ``vector`` for vector search; for hybrid
            search ``fusion`` and the stages that found the document
            (``lexical``, ``vector``, ``sparse``, ``rerank``). A missing key
            means the stage did not score the document.
        fields: Stored fields.
        ranks: Stage name -> 0-based rank in that stage (hybrid search).
        docnum: Index document number (lexical search).
        matched: Field -> query terms found in that field (lexical search).
    """

    rank: int
    doc_id: str
    scores: dict[str, float]
    fields: dict[str, Any] = field(default_factory=dict)
    ranks: dict[str, int] = field(default_factory=dict)
    docnum: int | None = None
    matched: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class QueryResults:
    """A page of hits.

    Attributes:
        hits: The hits of the page, best first.
        total: Matching documents, when the engine counts them (lexical only).
        parsed: The query as the engine parsed it.
        facets: Facet field -> ``(value, count)`` over every lexical match
            of the query, most frequent first, at most :data:`FACET_VALUES`.
            Counts are disjunctive: a field's counts apply the filters of the
            other fields but not its own, so its other values stay offered.
            Empty for vector search.
        correction: The query with its unknown words corrected, when the
            search finds nothing and the corrected one does (lexical only).
    """

    hits: list[QueryHit]
    total: int | None
    parsed: str
    facets: dict[str, list[tuple[str, int]]] = field(default_factory=dict)
    correction: str | None = None


@dataclass(frozen=True)
class Suggestions:
    """What to propose while a query is typed.

    Attributes:
        queries: The typed text with its last word completed.
        hits: The first documents for ``text``.
        text: The typed text if it finds something, else its first completion,
            else the text with its last word open (``niv*``).
    """

    queries: list[str] = field(default_factory=list)
    hits: list[QueryHit] = field(default_factory=list)
    text: str = ""


def fold_accents(text: str) -> str:
    """Return ``text`` without its accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def naming_fields(names: Iterable[str]) -> list[str]:
    """Return the fields of ``names`` that say what a document is, the best first."""
    plain = {name: fold_accents(name).lower() for name in sorted(names)}
    return [
        name  # "title" before "product_name"
        for exact in (True, False)
        for known in _NAMING
        for name, text in plain.items()
        if (text == known if exact else text.endswith(f"_{known}"))
        and not text.startswith("generic")
    ]


def capabilities(target: Any) -> Capabilities:
    """Return what ``target`` (an ``Index`` or a ``SearchApplication``) can do."""
    if isinstance(target, Index):
        return Capabilities()
    return Capabilities(
        vector=target.vector_provider is not None,
        embed=bool(target.can_embed),
        rerank=target.reranker is not None,
        languages=tuple(getattr(target, "languages", ())),  # whoosh-ng 8.3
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


def facet_fields(index: Index) -> list[str]:
    """Return the fields of ``index`` offered as facets.

    Indexed ``KEYWORD`` and ``BOOLEAN`` fields, whose terms are whole values,
    and ``ID`` fields whose values are shared by several documents (see
    :data:`MAX_ID_VALUES`). Unique keys are left out (one document per value).
    """
    fields = [f for f in describe_schema(index.schema) if f.indexed and not f.unique]
    fields = [f for f in fields if not f.dynamic]
    ids = {f.name for f in fields if f.type == "ID"}
    shared: set[str] = set()
    if ids:
        most = min(MAX_ID_VALUES, index.doc_count() // 2)
        with index.reader() as reader:
            # Read at most ``most + 1`` terms: enough to tell, whatever the field holds.
            shared = {
                n for n in ids if 0 < sum(1 for _ in islice(reader.lexicon(n), most + 1)) <= most
            }
    return [f.name for f in fields if f.type in _FACET_TYPES or f.name in shared]


def _language_scope(target: Any, language: str) -> tuple[list[str], Any]:
    if language not in capabilities(target).languages:
        raise ValueError(f"this index cannot be searched in {language!r} only")
    return target.language_scope(language)


def _filter(target: Any, request: QueryRequest, skip: str | None = None) -> Any:
    """Build the filter query of ``request``, leaving out the facet field ``skip``."""
    clauses = []
    if request.language is not None:
        clauses.append(_language_scope(target, request.language)[1])
    clauses += _facet_clauses(target, request, skip)
    return wq.And(clauses) if clauses else None


def _facet_clauses(target: Any, request: QueryRequest, skip: str | None) -> list[Any]:
    if not request.filters:
        return []
    allowed = set(facet_fields(target if isinstance(target, Index) else target.index))
    by_field: dict[str, list[str]] = {}
    for name, value in request.filters:
        if name not in allowed:
            raise ValueError(f"cannot filter on {name!r}: not a facet field")
        if name != skip:
            by_field.setdefault(name, []).append(value)
    return [wq.Or([wq.Term(name, value) for value in values]) for name, values in by_field.items()]


def _facet_options(names: list[str]) -> dict[str, Any]:
    if not names:
        return {}
    return {
        "groupedby": {name: FieldFacet(name, allow_overlap=True) for name in names},
        "maptype": Count,
    }


def _facets(results: Any) -> dict[str, list[tuple[str, int]]]:
    facets = {}
    for name in results.facet_names():
        counts = sorted(results.groups(name).items(), key=lambda kv: (-kv[1], str(kv[0])))
        # ``None`` groups the documents without the field: no term to filter on.
        named = [(_text(value), count) for value, count in counts if value is not None]
        facets[name] = named[:FACET_VALUES]
    return facets


def _text(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


def id_field(index: Index) -> str | None:
    """Return the field that identifies the documents of ``index``.

    ``id`` when the schema has it, unless another field is the unique one
    (``product_id``...), else the only unique stored field; ``None`` when
    neither exists: hits are then named by their document number.
    """
    unique = [name for name, ftype in index.schema.items() if ftype.unique and ftype.stored]
    if "id" in index.schema.names() and ("id" in unique or not unique):
        return "id"
    return unique[0] if len(unique) == 1 else None


def _lexical_hits(results: Any, offset: int, limit: int, key: str | None) -> list[QueryHit]:
    # The engine drops its limit when it counts facets: cut the page here, before
    # the stored fields and matched terms of every other match are read.
    hits = []
    for rank, hit in enumerate(islice(results, offset, offset + limit), offset):
        fields = hit.fields()
        scores = {} if hit.score is None else {"lexical": float(hit.score)}
        doc_id = str(hit.docnum if key is None else fields.get(key, hit.docnum))
        matched = _matched(results, hit)
        hits.append(QueryHit(rank, doc_id, scores, fields, docnum=hit.docnum, matched=matched))
    return hits


def _matched(results: Any, hit: Any) -> dict[str, list[str]]:
    matched: dict[str, list[str]] = {}
    for name, term in hit.matched_terms() if results.has_matched_terms() else ():
        matched.setdefault(name, []).append(_text(term))
    return matched


def _matched_by_docnum(target: Any, parsed: Any, docnums: set[int]) -> dict[int, Any]:
    """Return the query terms each of ``docnums`` matched, by docnum."""
    if not docnums:
        return {}
    kwargs = {"limit": len(docnums), "terms": True, "filter": docnums}
    if isinstance(target, Index):
        with target.searcher() as searcher:
            results = searcher.search(parsed, **kwargs)
            return {hit.docnum: _matched(results, hit) for hit in results}
    results = target.search(parsed, **kwargs)
    return {hit.docnum: _matched(results, hit) for hit in results}


def _fields(target: Any, request: QueryRequest) -> list[str]:
    # The page offers every indexed text field, so "none picked" means all of
    # them, not the engine default (TEXT fields only, which skips KEYWORD),
    # unless the application says which ones are meant for free text.
    if request.fields:
        return list(request.fields)
    if request.language is not None:
        return list(_language_scope(target, request.language)[0])
    declared = getattr(target, "search_fields", None)  # whoosh-ng 8.3
    if declared is not None and (chosen := declared()):
        return list(chosen)
    index = target if isinstance(target, Index) else target.index
    return [f.name for f in describe_schema(index.schema) if f.kind == "text" and f.indexed]


def _hybrid_options(target: Any, request: QueryRequest, rerank: bool) -> dict[str, Any]:
    options: dict[str, Any] = {
        "limit": request.limit,
        "offset": request.offset,
        "method": request.method,
        "alpha": request.alpha,
        "fields": _fields(target, request) or None,
        "group": request.group,
    }
    if request.fuzzy:
        options["fuzzy"] = True
    if rerank:
        options["rerank"] = request.rerank
    elif request.rerank:
        raise ValueError("reranking needs an application with a reranker")
    restriction = _filter(target, request)
    if restriction is not None:
        options["filter"] = restriction
    return options


def _parse(target: Any, request: QueryRequest) -> Any:
    prepare = None if request.fields else getattr(target, "prepare_query", None)
    index = target if isinstance(target, Index) else target.index
    parsed = parse_query(
        request.text if prepare is None else prepare(request.text),
        index.schema,
        fields=_fields(target, request) or None,
        group=request.group,
        limits=STUDIO_LIMITS,
    )
    if not request.fuzzy:
        return parsed
    from whoosh_modern.searching.fuzzy import fuzzy_query  # whoosh-ng 8.3

    with index.searcher() as searcher:
        return fuzzy_query(parsed, searcher)


def run_query(target: Any, request: QueryRequest) -> QueryResults:
    """Run ``request`` on ``target`` (an ``Index`` or a ``SearchApplication``).

    Args:
        target: The index, or the application that holds it.
        request: What to search.

    Returns:
        The page of hits.

    Raises:
        QueryTooCostlyError: If the query goes beyond :data:`STUDIO_LIMITS`.
        ValueError: If the mode needs vectors the target does not have, the
            sort field is not sortable, or a filter is not on a facet field.
    """
    index = target if isinstance(target, Index) else target.index
    parsed = _parse(target, request)
    if request.mode == "lexical":
        page = _lexical(
            target,
            parsed,
            request,
            limit=request.offset + request.limit,
            terms=True,
            **_sort(index, request),
        )
        return page if page.total else replace(page, correction=_correction(target, request))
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
        request.text, **_hybrid_options(target, request, capabilities(target).rerank)
    )
    # Facet counts come from the lexical matches of the same query and filters.
    facets = _lexical(target, parsed, request, limit=1).facets if facet_fields(index) else {}
    # "Trouvé dans": the terms of the lexical query each fused hit matched.
    matched = _matched_by_docnum(target, parsed, {r.docnum for r in fused if r.docnum is not None})
    hits = [
        QueryHit(
            r.rank,
            r.doc_id,
            {name: c.score for name, c in r.channels.items()},
            r.fields,
            ranks={name: c.rank for name, c in r.channels.items()},
            docnum=r.docnum,
            matched=matched.get(r.docnum, {}),
        )
        for r in fused
    ]
    return QueryResults(hits, None, str(parsed), facets)


def _correction(target: Any, request: QueryRequest) -> str | None:
    """Return the corrected text of ``request`` if it finds something."""
    try:
        from whoosh_modern.searching.completion import correct_query
    except ImportError:  # whoosh-ng before 8.3
        return None
    index = target if isinstance(target, Index) else target.index
    with index.searcher() as searcher:
        text = correct_query(request.text, searcher, _fields(target, request))
        if text is None:
            return None
        try:
            parsed = _parse(target, replace(request, text=text))
        except QueryTooCostlyError:
            return None
        found = searcher.search(parsed, limit=1, filter=_filter(target, request))
        return None if found.is_empty() else text


def suggest(target: Any, request: QueryRequest, limit: int = 3) -> Suggestions:
    """Propose queries and documents for the text being typed.

    Args:
        target: The index, or the application that holds it.
        request: The search of the page, with the text typed so far. Its
            fields, language and filters apply; paging, sort and typo
            tolerance do not.
        limit: Most documents returned (none in vector mode, which does not
            search words).

    Returns:
        The proposals; empty when the text cannot be searched as it is.
    """
    try:
        from whoosh_modern.searching.completion import complete_query
    except ImportError:  # whoosh-ng before 8.3
        return Suggestions()
    index = target if isinstance(target, Index) else target.index
    text = request.text.strip()
    request = replace(request, text=text, limit=limit, offset=0, fuzzy=False, sort_field=None)
    words = text.rpartition(" ")[0]
    fields = _fields(target, request)
    naming = [name for name in naming_fields(index.schema.names()) if name in fields]
    try:
        # A completion must go with the words before it, the filters and the language.
        together = [_parse(target, replace(request, text=words)) if words else None]
        together = [q for q in (*together, _filter(target, request)) if q is not None]
    except QueryTooCostlyError:
        return Suggestions()
    before = wq.And(together) if together else None
    with index.searcher() as searcher:
        queries = complete_query(text, searcher, naming or fields, before=before, limit=4)
        if request.mode == "vector":
            return Suggestions(queries)
        for candidate in (text, *queries[:1], f"{text}*" if text[-1:].isalnum() else ""):
            try:
                parsed = _parse(target, replace(request, text=candidate))
            except QueryTooCostlyError:
                continue
            found = searcher.search(parsed, limit=limit, filter=_filter(target, request))
            if not found.is_empty():
                return Suggestions(
                    queries, _lexical_hits(found, 0, limit, id_field(index)), candidate
                )
    return Suggestions(queries)


def _lexical(target: Any, parsed: Any, request: QueryRequest, **kwargs: Any) -> QueryResults:
    """Run one lexical search with the request's filters, counting facets.

    Each filtered facet field gets one more search, without its own filter,
    so its counts are disjunctive (see :class:`QueryResults`).
    """
    index = target if isinstance(target, Index) else target.index
    names = facet_fields(index)

    def run(search: Any) -> QueryResults:
        page = _page(
            search(parsed, **kwargs, **_facet_options(names), **_filter_kw(target, request)),
            request,
            parsed,
            id_field(index),
        )
        for name in dict.fromkeys(n for n, _ in request.filters):
            others = search(
                parsed, limit=1, **_facet_options([name]), **_filter_kw(target, request, name)
            )
            page.facets.update(_facets(others))
        return page

    if isinstance(target, Index):
        with index.searcher() as searcher:
            return run(searcher.search)
    return run(target.search)


def _filter_kw(target: Any, request: QueryRequest, skip: str | None = None) -> dict[str, Any]:
    restriction = _filter(target, request, skip)
    return {} if restriction is None else {"filter": restriction}


def _page(results: Any, request: QueryRequest, parsed: Any, key: str | None) -> QueryResults:
    return QueryResults(
        _lexical_hits(results, request.offset, request.limit, key),
        len(results),
        str(parsed),
        _facets(results),
    )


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
        parsed = _parse(target, request)
        limit = request.offset + request.limit
        with index.searcher() as searcher:
            return explain_lexical(
                searcher,
                parsed,
                hit.docnum,
                doc_id=hit.doc_id,
                limit=limit,
                filter=_filter(target, request),
            )
    if request.mode == "vector":
        return None
    _parse(target, request)  # same limits as run_query
    if not capabilities(target).semantic:
        return None
    app: Any = target  # hybrid needs a SearchApplication
    pairs = app.hybrid_search_explained(
        request.text, **_hybrid_options(target, request, capabilities(target).rerank)
    )
    return next((exp for result, exp in pairs if result.doc_id == hit.doc_id), None)
