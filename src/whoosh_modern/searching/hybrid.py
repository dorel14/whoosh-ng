"""Hybrid search combining BM25 and vector similarity.

Fuses full-text search results with vector search results using
Reciprocal Rank Fusion (RRF) or weighted score merging. Supports both
external :class:`VectorProvider` backends and native Whoosh VECTOR
columns via :class:`VectorSearcher`.

Author: dorel14
Version: 2.3.1
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from whoosh.fields import ID
from whoosh.query import Query
from whoosh.searching import Searcher
from whoosh.vector.base import VectorProvider
from whoosh_modern.reranking.base import BaseReranker
from whoosh_modern.searching.explanation import (
    FusionExplanation,
    RerankExplanation,
    SearchExplanation,
    StageScore,
    query_terms,
)
from whoosh_modern.searching.parsing import parse_query

if TYPE_CHECKING:
    from whoosh_modern.query_expansion import ExpansionExplanation, QueryExpander
from whoosh_modern.searching.vector_searcher import VectorCache, VectorSearcher

logger = logging.getLogger(__name__)

#: Growth of ``k`` when a filter rejects too many of a vector provider's hits.
_WIDEN_FACTOR = 4


@dataclass(frozen=True)
class ChannelScore:
    """Score and rank of a document in one stage of a hybrid search.

    Attributes:
        score: The stage's score (raw for lexical, vector and sparse).
        rank: The document's rank in that stage, 0-based.
    """

    score: float
    rank: int


@dataclass
class HybridResult:
    """A single result from a hybrid search.

    Attributes:
        doc_id: Unique document identifier.
        score: Final score: the fused score, or the reranker score when the
            result was reranked.
        bm25_score: Raw BM25 score from the text search (``0.0`` when the
            text search did not find the document; see ``channels``).
        vector_score: Raw vector similarity score (``0.0`` when the vector
            search did not find the document; see ``channels``).
        rank: Rank in the final results (0-based).
        fields: Stored fields of the matching document.
        channels: Stage name -> :class:`ChannelScore`, only for the stages
            that actually scored the document: ``lexical``, ``vector`` and
            ``sparse`` when that search found it, ``fusion`` always, and
            ``rerank`` when the reranker scored it. A missing key means
            "not found by that stage", never a zero score.
        docnum: Document number in the searcher that produced the result,
            or ``None`` when the document is not in the lexical index. Only
            valid until the index changes.
    """

    doc_id: str
    score: float
    bm25_score: float
    vector_score: float
    rank: int
    fields: dict[str, object] = field(default_factory=dict)
    channels: dict[str, ChannelScore] = field(default_factory=dict)
    docnum: int | None = None


@dataclass
class VectorResult:
    """A single result of a vector-only search.

    Attributes:
        doc_id: Unique document identifier.
        score: Vector similarity score, as the vector provider returned it.
        rank: Rank in the results (0-based, offset included).
        fields: Stored fields of the document.
    """

    doc_id: str
    score: float
    rank: int
    fields: dict[str, object] = field(default_factory=dict)


#: ``(min, max)`` of the lexical, vector and sparse scores (weighted fusion).
_Norms = tuple[tuple[float, float], tuple[float, float], tuple[float, float]]

_UNIT: tuple[float, float] = (0.0, 1.0)
_ABSENT: tuple[float, int] = (0.0, -1)


def _query_terms_text(query: Any) -> str:
    """Return the text terms of a parsed query, in order, joined by spaces.

    Used as the reranker query when :meth:`HybridSearcher.search` receives a
    Query object and no ``rerank_query``. ``str(query)`` would give the query
    syntax (``(content:a OR content:b)``), which a cross-encoder cannot read.
    """
    try:
        words = dict.fromkeys(
            text.decode("utf-8", "replace") if isinstance(text, bytes) else str(text)
            for _field, text in query.iter_all_terms(phrases=True)
        )
    except (AttributeError, TypeError):
        return str(query)
    return " ".join(words) or str(query)


@dataclass(frozen=True)
class _Options:
    """Search settings shared by :meth:`HybridSearcher.search` and ``explain``."""

    limit: int
    alpha: float
    method: str
    rrf_k: int
    vector_k: int
    rerank_top_n: int | None
    sparse_vector: Any
    sparse_k: int | None
    sparse_weight: float
    sparse_top_terms: int | None
    fields: Sequence[str] | None = None
    group: Literal["and", "or"] = "and"
    rerank_min_score: float | None = None
    rerank_query: str | None = None


@dataclass
class _Trace:
    """Scores kept at each stage of one hybrid search (for explain)."""

    parsed_query: Any
    expansion: ExpansionExplanation | None
    by_docnum: bool
    vector_ran: bool
    bm25: dict[Any, tuple[float, int]]
    vector: dict[Any, tuple[float, int]]
    sparse: dict[Any, tuple[float, int]]
    sparse_ran: bool
    norms: _Norms
    fused: dict[str, tuple[float, int]]
    results: list[HybridResult]
    reranked: set[str] = field(default_factory=set)


class HybridSearcher:
    """Fuse BM25 text search with vector similarity search.

    Wraps a Whoosh :class:`Searcher` and either a :class:`VectorProvider`
    or a native VECTOR column to produce a unified ranking. Two fusion
    strategies are supported:

    * **weighted** — linear interpolation of normalized BM25 and vector
      scores: ``score = alpha * bm25_norm + (1 - alpha) * vector_norm``.
    * **rrf** — Reciprocal Rank Fusion: ``score = sum(1 / (k + rank_i))``
      over the two result lists.

    When ``vector_column`` is provided, vector search operates directly
    on the Whoosh index columns and fuses at the docnum level, avoiding
    expensive doc_id round-trips.

    Attributes:
        _searcher: The Whoosh searcher used for BM25 search.
        _vector_provider: The vector provider used for similarity search.
        _vector_column: Optional native VECTOR field name for column search.
        _vector_searcher: Native VectorSearcher when using column mode.
        _id_field: Stored field name that holds the unique document ID
            used to match Whoosh results with vector hits.
        _docnum_to_id: Cache docnum -> doc_id, filled on demand.
        _id_to_docnum: Cache doc_id -> docnum, filled on demand.
    """

    def __init__(
        self,
        searcher: Searcher,
        vector_provider: VectorProvider | None = None,
        id_field: str = "id",
        *,
        vector_column: str | None = None,
        reranker: BaseReranker | None = None,
        rerank_field: str = "content",
        query_expander: QueryExpander | None = None,
        sparse_field: str | None = None,
        vector_searcher: VectorSearcher | None = None,
        vector_cache: VectorCache | None = None,
    ) -> None:
        """Initialize the hybrid searcher.

        Args:
            searcher: An open Whoosh :class:`Searcher`.
            vector_provider: A :class:`VectorProvider` populated with the
                same documents (using the same ``id_field`` values as
                doc_ids). Required unless ``vector_column`` is provided.
            id_field: Name of the stored field that uniquely identifies
                a document. Defaults to ``"id"``.
            vector_column: Optional name of a native VECTOR field in the
                index schema. When set, uses :class:`VectorSearcher` for
                direct column-based vector search.
            reranker: Optional :class:`BaseReranker` applied after fusion.
            rerank_field: Stored field holding the text given to the
                reranker. Results lacking it are not reranked.
            query_expander: Optional
                :class:`~whoosh_modern.query_expansion.QueryExpander`
                applied to the lexical query before the BM25 search. The
                vector search and the reranker keep the original query.
            sparse_field: Optional name of a
                :class:`~whoosh_modern.sparse.SPARSE` field. When set,
                ``search(sparse_vector=...)`` adds a third list, ranked by
                sparse dot product, to the fusion.
            vector_searcher: Optional :class:`VectorSearcher` already built
                for ``vector_column``. Pass it to reuse its matrix across
                queries and searchers until the next commit, instead of
                copying every vector at each instantiation. Its reader may
                differ from this searcher's if
                :meth:`VectorSearcher.compatible_with` accepts it.
            vector_cache: Optional :class:`VectorCache` of this index. Only the
                segments it does not hold yet are read, so it stays useful
                after a commit. Exclusive with ``vector_searcher``.

        Raises:
            ValueError: If ``vector_column`` or ``sparse_field`` is not in the
                schema.
            ValueError: If ``vector_searcher`` is given without
                ``vector_column``, or was built for another column or for
                other documents than this searcher sees.
            ValueError: If ``vector_cache`` is given without ``vector_column``,
                or together with ``vector_searcher``.
        """
        self._query_expander = query_expander
        if sparse_field is not None and sparse_field not in searcher.schema:
            raise ValueError(f"Sparse field {sparse_field!r} not found in schema")
        self._sparse_field = sparse_field
        self._reranker = reranker
        self._rerank_field = rerank_field
        self._searcher = searcher
        self._vector_provider = vector_provider
        self._id_field = id_field
        self._vector_column = vector_column
        self._vector_searcher: VectorSearcher | None = None
        self._docnum_to_id: dict[int, str] = {}
        self._id_to_docnum: dict[str, int] = {}
        self._full_mapping = False
        # An ID field is looked up by term; any other id field needs one scan.
        self._id_by_term = id_field in searcher.schema and isinstance(searcher.schema[id_field], ID)

        if vector_cache is not None and (vector_column is None or vector_searcher is not None):
            raise ValueError("vector_cache needs vector_column and no vector_searcher")

        if vector_column is not None:
            if vector_column not in searcher.schema:
                raise ValueError(f"Vector column {vector_column!r} not found in schema")
            if vector_searcher is not None and (
                vector_searcher.fieldname != vector_column
                or not vector_searcher.compatible_with(searcher.reader())
            ):
                raise ValueError(
                    "vector_searcher does not match this searcher's reader "
                    f"for column {vector_column!r}"
                )
            self._vector_searcher = vector_searcher or VectorSearcher(
                searcher.reader(), vector_column, cache=vector_cache
            )
        elif vector_searcher is not None:
            raise ValueError("vector_searcher needs vector_column")

    def _build_id_mapping(self) -> None:
        """Build the whole docnum <-> doc_id mapping from the stored fields."""
        reader = self._searcher.reader()
        for docnum in reader.all_doc_ids():
            fields = reader.stored_fields(docnum)
            if fields and self._id_field in fields:
                doc_id = str(fields[self._id_field])
                self._docnum_to_id[docnum] = doc_id
                self._id_to_docnum[doc_id] = docnum
        self._full_mapping = True

    def _doc_id_for(self, docnum: int) -> str | None:
        """Return the doc_id stored for ``docnum``, or None."""
        if docnum not in self._docnum_to_id:
            fields = self._searcher.stored_fields(docnum)
            if not fields or self._id_field not in fields:
                return None
            doc_id = str(fields[self._id_field])
            self._docnum_to_id[docnum] = doc_id
            self._id_to_docnum.setdefault(doc_id, docnum)
        return self._docnum_to_id[docnum]

    def _docnum_for(self, doc_id: str) -> int | None:
        """Return the live docnum whose stored id is ``doc_id``, or None."""
        docnum = self._id_to_docnum.get(doc_id)
        if docnum is not None or self._full_mapping:
            return docnum
        if not self._id_by_term:
            self._build_id_mapping()
            return self._id_to_docnum.get(doc_id)
        for candidate in self._searcher.document_numbers(**{self._id_field: doc_id}):
            if self._doc_id_for(candidate) == doc_id:
                self._id_to_docnum[doc_id] = candidate
                return candidate
        return None

    def search(
        self,
        query: str | Any,
        query_vector: Sequence[float] | None = None,
        limit: int = 10,
        alpha: float = 0.5,
        method: str = "weighted",
        rrf_k: int = 60,
        vector_k: int = 10,
        rerank_top_n: int | None = None,
        *,
        sparse_vector: Any = None,
        sparse_k: int | None = None,
        sparse_weight: float = 0.5,
        sparse_top_terms: int | None = None,
        fields: Sequence[str] | None = None,
        group: Literal["and", "or"] = "and",
        rerank_min_score: float | None = None,
        rerank_query: str | None = None,
        **kwargs: Any,
    ) -> list[HybridResult]:
        """Run a hybrid search and return fused results.

        Args:
            query: Text query for BM25 search (searched in every TEXT
                field), or a pre-parsed Query object.
            query_vector: Optional query vector for vector search. If
                ``None``, only BM25 results are used.
            limit: Maximum number of fused results to return.
            alpha: Weight for BM25 scores in ``"weighted"`` mode.
                ``vector_weight = 1 - alpha``. Must be in ``[0, 1]``.
            method: Fusion strategy. Either ``"weighted"`` or ``"rrf"``.
            rrf_k: Constant ``k`` used in RRF scoring. Defaults to 60.
            vector_k: Number of vector search results to retrieve before
                fusion, among the documents ``filter`` and ``mask`` accept.
            rerank_top_n: Number of fused candidates sent to the reranker
                (only when a reranker is set). Defaults to ``limit``. The
                fusion stage retrieves ``max(limit, rerank_top_n)``
                candidates; the final list is cut to ``limit``.
            sparse_vector: Optional query sparse vector (any form accepted
                by :func:`whoosh_modern.sparse.to_sparse_dict`), searched in
                ``sparse_field`` and fused as a third list. Needs
                ``sparse_field``.
            sparse_k: Number of sparse results retrieved before fusion.
                Defaults to ``vector_k``.
            sparse_weight: Weight of the normalized sparse score in
                ``"weighted"`` mode, added to
                ``alpha * bm25 + (1 - alpha) * vector``. RRF gives the
                sparse list the same weight as the others.
            sparse_top_terms: Keep only the heaviest query terms of
                ``sparse_vector`` (bounds the query cost).
            fields: Fields searched by the unprefixed terms of a query
                string; default every TEXT field.
            group: ``"and"`` (default) or ``"or"``: how the terms of a query
                string combine.
            rerank_min_score: Drop the reranked candidates whose reranker
                score is below this value (only when a reranker is set).
                Candidates that were not reranked (no text in
                ``rerank_field``, or beyond ``rerank_top_n``) are kept.
            rerank_query: Text given to the reranker. Defaults to ``query``
                when it is a string. When ``query`` is a parsed Query object,
                pass the user's original text here: otherwise the reranker
                receives the query's terms joined by spaces, which loses
                stopwords, word order and stemming.
            **kwargs: Additional keyword arguments forwarded to
                ``Searcher.search()``.

        Returns:
            List of :class:`HybridResult` sorted by descending fused score.

        Raises:
            ValueError: If ``method`` is not ``"weighted"`` or ``"rrf"``.
            ValueError: If ``alpha`` is not in ``[0, 1]``, ``sparse_weight``
                is negative, or ``sparse_vector`` is given without
                ``sparse_field``.
        """
        options = _Options(
            limit,
            alpha,
            method,
            rrf_k,
            vector_k,
            rerank_top_n,
            sparse_vector,
            sparse_k,
            sparse_weight,
            sparse_top_terms,
            fields,
            group,
            rerank_min_score,
            rerank_query,
        )
        return self._run(query, query_vector, options, kwargs).results

    def explain(
        self,
        query: str | Any,
        doc_id: str,
        query_vector: Sequence[float] | None = None,
        limit: int = 10,
        alpha: float = 0.5,
        method: str = "weighted",
        rrf_k: int = 60,
        vector_k: int = 10,
        rerank_top_n: int | None = None,
        *,
        sparse_vector: Any = None,
        sparse_k: int | None = None,
        sparse_weight: float = 0.5,
        sparse_top_terms: int | None = None,
        fields: Sequence[str] | None = None,
        group: Literal["and", "or"] = "and",
        rerank_min_score: float | None = None,
        rerank_query: str | None = None,
        **kwargs: Any,
    ) -> SearchExplanation:
        """Explain how one document scores and ranks in :meth:`search`.

        Runs the same search (same arguments) and reports each stage for
        ``doc_id``: the analyzed query terms, the lexical score with its
        BM25F tree, the vector similarity, the fusion and the reranking. The
        reported final score and rank are those :meth:`search` returns.

        Args:
            query: Same as :meth:`search`.
            doc_id: Identifier of the document to explain (value of the
                ``id_field``; in native column mode, ``str(docnum)`` for
                documents without one).
            query_vector: Same as :meth:`search`.
            limit: Same as :meth:`search`.
            alpha: Same as :meth:`search`.
            method: Same as :meth:`search`.
            rrf_k: Same as :meth:`search`.
            vector_k: Same as :meth:`search`.
            rerank_top_n: Same as :meth:`search`.
            sparse_vector: Same as :meth:`search`.
            sparse_k: Same as :meth:`search`.
            sparse_weight: Same as :meth:`search`.
            sparse_top_terms: Same as :meth:`search`.
            fields: Same as :meth:`search`.
            group: Same as :meth:`search`.
            rerank_min_score: Same as :meth:`search`.
            rerank_query: Same as :meth:`search`.
            **kwargs: Same as :meth:`search`.

        Returns:
            A :class:`~whoosh_modern.searching.explanation.SearchExplanation`.
            Its ``rank`` is None when the document is not in the results.

        Raises:
            ValueError: If ``doc_id`` is not in the index, or for the same
                invalid arguments as :meth:`search`.
        """
        docnum = self._docnum_for(doc_id)
        if docnum is None and self._vector_searcher is not None and doc_id.isdigit():
            docnum = int(doc_id)
        if docnum is None or not 0 <= docnum < self._searcher.doc_count_all():
            raise ValueError(f"Unknown document {doc_id!r}")

        options = _Options(
            limit,
            alpha,
            method,
            rrf_k,
            vector_k,
            rerank_top_n,
            sparse_vector,
            sparse_k,
            sparse_weight,
            sparse_top_terms,
            fields,
            group,
            rerank_min_score,
            rerank_query,
        )
        trace = self._run(query, query_vector, options, kwargs)
        return self._explain_doc(query, doc_id, docnum, trace, options)

    def search_explained(
        self,
        query: str | Any,
        query_vector: Sequence[float] | None = None,
        limit: int = 10,
        alpha: float = 0.5,
        method: str = "weighted",
        rrf_k: int = 60,
        vector_k: int = 10,
        rerank_top_n: int | None = None,
        *,
        sparse_vector: Any = None,
        sparse_k: int | None = None,
        sparse_weight: float = 0.5,
        sparse_top_terms: int | None = None,
        fields: Sequence[str] | None = None,
        group: Literal["and", "or"] = "and",
        rerank_min_score: float | None = None,
        rerank_query: str | None = None,
        **kwargs: Any,
    ) -> list[tuple[HybridResult, SearchExplanation]]:
        """Run :meth:`search` once and explain every returned result.

        Same arguments as :meth:`search`. Unlike calling :meth:`explain` for
        each result, the search pipeline runs a single time.

        Returns:
            ``(result, explanation)`` pairs, in result order.

        Raises:
            ValueError: For the same invalid arguments as :meth:`search`.
        """
        options = _Options(
            limit,
            alpha,
            method,
            rrf_k,
            vector_k,
            rerank_top_n,
            sparse_vector,
            sparse_k,
            sparse_weight,
            sparse_top_terms,
            fields,
            group,
            rerank_min_score,
            rerank_query,
        )
        trace = self._run(query, query_vector, options, kwargs)
        pairs: list[tuple[HybridResult, SearchExplanation]] = []
        for result in trace.results:
            docnum = self._docnum_for(result.doc_id)
            if docnum is None and trace.by_docnum and result.doc_id.isdigit():
                docnum = int(result.doc_id)
            # A vector hit whose id is no longer in the index (stale vector)
            # has no docnum: keep it, with no lexical score tree.
            pairs.append((result, self._explain_doc(query, result.doc_id, docnum, trace, options)))
        return pairs

    def _explain_doc(
        self, query: str | Any, doc_id: str, docnum: int | None, trace: _Trace, options: _Options
    ) -> SearchExplanation:
        """Build the explanation of one document from a finished search trace."""
        method = options.method
        key: Any = docnum if trace.by_docnum else doc_id
        bm25 = trace.bm25.get(key)
        vector = trace.vector.get(key)
        sparse = trace.sparse.get(key)
        final = next((r for r in trace.results if r.doc_id == doc_id), None)

        explanation = SearchExplanation(
            query=query if isinstance(query, str) else str(query),
            parsed_query=str(trace.parsed_query),
            terms=query_terms(trace.parsed_query),
            expansion=trace.expansion,
            doc_id=doc_id,
            score=final.score if final is not None else None,
            rank=final.rank if final is not None else None,
            lexical=StageScore(score=bm25[0] if bm25 else 0.0, rank=bm25[1] if bm25 else None),
            lexical_tree=(
                self._searcher.explain(trace.parsed_query, docnum) if docnum is not None else None
            ),
        )
        if trace.vector_ran:
            explanation.vector = StageScore(
                score=vector[0] if vector else 0.0, rank=vector[1] if vector else None
            )
        if trace.sparse_ran:
            explanation.sparse = StageScore(
                score=sparse[0] if sparse else 0.0, rank=sparse[1] if sparse else None
            )
        if trace.vector_ran or trace.sparse_ran:
            score, parts = self._fusion_parts(
                bm25 or _ABSENT, vector or _ABSENT, sparse or _ABSENT, trace.norms, options
            )
            explanation.fusion = FusionExplanation(method=method, score=score, **parts)
        if self._reranker is not None:
            fused = trace.fused.get(doc_id)
            explanation.rerank = RerankExplanation(
                reranked=doc_id in trace.reranked,
                fused_rank=fused[1] if fused else None,
                fused_score=fused[0] if fused else None,
                score=final.score if final is not None else None,
            )
        return explanation

    def _run(
        self,
        query: str | Any,
        query_vector: Sequence[float] | None,
        options: _Options,
        kwargs: dict[str, Any],
    ) -> _Trace:
        """Run the search pipeline and keep each stage's scores."""
        method, alpha, limit = options.method, options.alpha, options.limit
        rerank_top_n, vector_k = options.rerank_top_n, options.vector_k
        if method not in ("weighted", "rrf"):
            raise ValueError(f"Unknown fusion method: {method!r}")
        if not (0.0 <= alpha <= 1.0):
            raise ValueError(f"alpha must be in [0, 1], got {alpha}")
        if options.sparse_weight < 0:
            raise ValueError(f"sparse_weight must be >= 0, got {options.sparse_weight}")
        if options.sparse_vector is not None and self._sparse_field is None:
            raise ValueError("sparse_vector needs a HybridSearcher built with sparse_field")

        parsed_query = parse_query(
            query, self._searcher.schema, fields=options.fields, group=options.group
        )
        expansion: ExpansionExplanation | None = None
        if self._query_expander is not None:
            parsed_query, expansion = self._query_expander.expand_query(
                parsed_query, self._searcher
            )

        fetch = limit
        if self._reranker is not None and rerank_top_n is not None:
            fetch = max(limit, rerank_top_n)

        bm25_results = self._searcher.search(parsed_query, limit=fetch, **kwargs)
        by_docnum = self._vector_searcher is not None
        vector_ran = query_vector is not None and (by_docnum or self._vector_provider is not None)

        bm25: dict[Any, tuple[float, int]] = {}
        for rank, hit in enumerate(bm25_results):
            key = hit.docnum if by_docnum else self._doc_id_for(hit.docnum)
            if key is not None:
                bm25[key] = (float(hit.score) if hit.score is not None else 0.0, rank)

        vector: dict[Any, tuple[float, int]] = {}
        allowed: set[int] | None = None
        excluded: set[int] | None = None
        if vector_ran:
            allowed = self._docnums(kwargs.get("filter"))
            excluded = self._docnums(kwargs.get("mask"))
        if query_vector is not None and self._vector_searcher is not None:
            native_hits = self._vector_searcher.search(
                query_vector, k=vector_k, allowed=allowed, excluded=excluded
            )
            for rank, (docnum, score) in enumerate(native_hits):
                vector[docnum] = (score, rank)
        elif query_vector is not None and self._vector_provider is not None:
            vector = self._provider_hits(
                self._vector_provider, query_vector, vector_k, allowed, excluded
            )

        sparse: dict[Any, tuple[float, int]] = {}
        sparse_ran = options.sparse_vector is not None
        if sparse_ran:
            sparse = self._sparse_scores(options, by_docnum, kwargs)

        norms: _Norms = (_UNIT, _UNIT, _UNIT)
        if method == "weighted":
            norms = (
                self._normalize(bm25.values()),
                self._normalize(vector.values()),
                self._normalize(sparse.values()),
            )

        fused_results = self._fuse(bm25, vector, sparse, by_docnum, norms, fetch, options)
        trace = _Trace(
            parsed_query=parsed_query,
            expansion=expansion,
            by_docnum=by_docnum,
            vector_ran=vector_ran,
            bm25=bm25,
            vector=vector,
            sparse=sparse,
            sparse_ran=sparse_ran,
            norms=norms,
            fused={r.doc_id: (r.score, r.rank) for r in fused_results},
            results=fused_results,
        )
        if self._reranker is not None:
            if options.rerank_query is not None:
                query_text = options.rerank_query
            elif isinstance(query, str):
                query_text = query
            else:
                query_text = _query_terms_text(query)
            trace.results = self._apply_rerank(
                query_text,
                fused_results,
                limit,
                rerank_top_n,
                trace.reranked,
                options.rerank_min_score,
            )
        return trace

    def _provider_hits(
        self,
        provider: VectorProvider,
        query_vector: Sequence[float],
        k: int,
        allowed: set[int] | None,
        excluded: set[int] | None,
    ) -> dict[Any, tuple[float, int]]:
        """Return the provider's ``k`` best hits that ``filter``/``mask`` accept.

        A provider ranks doc_ids and knows nothing of the index, so its hits
        are filtered here. When fewer than ``k`` are accepted, the provider is
        asked for more, until ``k`` are or it has no more documents. Ranks
        are renumbered over the kept hits.
        """
        if allowed is not None and not allowed:
            return {}
        hits = provider.search(query_vector, k=k)
        if allowed is None and excluded is None:
            return {hit.doc_id: (hit.score, rank) for rank, hit in enumerate(hits)}

        def accepts(doc_id: str) -> bool:
            if allowed_ids is not None and doc_id not in allowed_ids:
                return False
            docnum = self._docnum_for(doc_id)
            if docnum is None or (allowed is not None and docnum not in allowed):
                return False
            return excluded is None or docnum not in excluded

        allowed_ids: set[str] | None = None
        verdicts: dict[str, bool] = {}
        fetch = k
        # No need to look further once every allowed document is found.
        wanted = k if allowed is None else min(k, len(allowed))
        while True:
            if allowed is not None and allowed_ids is None and len(hits) > len(allowed):
                # Reading the ids of the allowed documents is now cheaper than
                # looking every hit up in the index.
                allowed_ids = self._live_ids(allowed)
            kept: dict[Any, tuple[float, int]] = {}
            for hit in hits:
                verdict = verdicts.get(hit.doc_id)
                if verdict is None:
                    verdict = verdicts[hit.doc_id] = accepts(hit.doc_id)
                if verdict and hit.doc_id not in kept:
                    kept[hit.doc_id] = (hit.score, len(kept))
                    if len(kept) >= wanted:
                        return kept
            if len(hits) < fetch:  # the provider has no more documents
                return kept
            fetch *= _WIDEN_FACTOR
            try:
                wider = provider.search(query_vector, k=fetch)
            except Exception:
                # Some indexes refuse a k above their size.
                logger.warning(
                    "Vector provider failed for k=%d: only %d of the %d requested "
                    "hits pass the filter",
                    fetch,
                    len(kept),
                    k,
                    exc_info=True,
                )
                return kept
            if len(wider) <= len(hits):
                return kept
            hits = wider

    def _live_ids(self, docnums: Iterable[int]) -> set[str]:
        """Return the stored ids of the live documents among ``docnums``."""
        reader = self._searcher.reader()
        n_docs = reader.doc_count_all()
        ids: set[str] = set()
        for docnum in docnums:
            if 0 <= docnum < n_docs and not reader.is_deleted(docnum):
                doc_id = reader.stored_fields(docnum).get(self._id_field)
                if doc_id is not None:
                    ids.add(str(doc_id))
        return ids

    def _docnums(self, restriction: Any) -> set[int] | None:
        """Docnums of a ``filter``/``mask`` value, as ``Searcher.search`` takes it.

        A query, a ``Results`` (or page of one), or any collection of docnums
        (``set``, ``DocIdSet``, list...).
        """
        if restriction is None:
            return None
        if isinstance(restriction, Query):
            return set(self._searcher.docs_for_query(restriction))
        results = getattr(restriction, "results", restriction)  # ResultsPage -> Results
        if hasattr(results, "docs"):
            return set(results.docs())
        if not isinstance(restriction, Iterable) or isinstance(restriction, str | bytes):
            raise TypeError(
                f"filter/mask must be a Query, Results or docnum collection, "
                f"not {type(restriction).__name__}"
            )
        return set(restriction)

    def _sparse_scores(
        self, options: _Options, by_docnum: bool, kwargs: dict[str, Any]
    ) -> dict[Any, tuple[float, int]]:
        """Run the sparse query and return key -> (dot product, rank)."""
        from whoosh_modern.sparse import SparseQuery

        assert self._sparse_field is not None
        query = SparseQuery(
            self._sparse_field, options.sparse_vector, top_terms=options.sparse_top_terms
        )
        k = options.vector_k if options.sparse_k is None else options.sparse_k
        restrictions = {key: kwargs[key] for key in ("filter", "mask") if key in kwargs}
        scores: dict[Any, tuple[float, int]] = {}
        for rank, hit in enumerate(self._searcher.search(query, limit=k, **restrictions)):
            key = hit.docnum if by_docnum else self._doc_id_for(hit.docnum)
            if key is not None:
                scores[key] = (float(hit.score) if hit.score is not None else 0.0, rank)
        return scores

    def _apply_rerank(
        self,
        query_text: str,
        fused: list[HybridResult],
        limit: int,
        rerank_top_n: int | None,
        reranked_ids: set[str] | None = None,
        min_score: float | None = None,
    ) -> list[HybridResult]:
        """Reorder the top fused candidates with the reranker.

        Candidates without text in ``rerank_field`` (and those beyond
        ``rerank_top_n``) keep fused order after the reranked ones. The ids
        of the reranked candidates are added to ``reranked_ids``. Reranked
        candidates scoring below ``min_score`` are dropped.
        """
        if self._reranker is None:
            return fused
        n = max(limit if rerank_top_n is None else rerank_top_n, 0)
        head, tail = fused[:n], fused[n:]
        with_text = [r for r in head if isinstance(r.fields.get(self._rerank_field), str)]
        without_text = [r for r in head if not isinstance(r.fields.get(self._rerank_field), str)]
        reordered: list[HybridResult] = []
        if with_text:
            texts = [str(r.fields[self._rerank_field]) for r in with_text]
            for position, (index, score) in enumerate(self._reranker.rerank(query_text, texts)):
                item = with_text[index]
                item.score = float(score)
                item.channels["rerank"] = ChannelScore(item.score, position)
                if reranked_ids is not None:
                    reranked_ids.add(item.doc_id)
                if min_score is not None and item.score < min_score:
                    continue
                reordered.append(item)
        final = (reordered + without_text + tail)[:limit]
        for i, result in enumerate(final):
            result.rank = i
        return final

    def _fusion_parts(
        self,
        bm25: tuple[float, int],
        vector: tuple[float, int],
        sparse: tuple[float, int],
        norms: _Norms,
        options: _Options,
    ) -> tuple[float, dict[str, Any]]:
        """Return a document's fused score and the parts it is made of.

        ``bm25``, ``vector`` and ``sparse`` are ``(score, rank)``; a rank of
        -1 means the document is not in that list.
        """
        (bm25_score, bm25_rank), (vector_score, vector_rank) = bm25, vector
        sparse_score, sparse_rank = sparse
        if options.method == "rrf":
            k = options.rrf_k
            lexical = 1.0 / (k + bm25_rank) if bm25_rank >= 0 else 0.0
            semantic = 1.0 / (k + vector_rank) if vector_rank >= 0 else 0.0
            learned = 1.0 / (k + sparse_rank) if sparse_rank >= 0 else 0.0
            parts: dict[str, Any] = {"params": {"rrf_k": k}}
        else:
            alpha = options.alpha
            (bm25_min, bm25_max), (vec_min, vec_max), (sp_min, sp_max) = norms
            # A list that did not return the document adds nothing: its score
            # of 0.0 is a placeholder, below the list's minimum it would give a
            # negative value
            bm25_norm = vector_norm = 0.0
            if bm25_rank >= 0:
                bm25_norm = self._min_max_scale(bm25_score, bm25_min, bm25_max)
            if vector_rank >= 0:
                vector_norm = self._min_max_scale(vector_score, vec_min, vec_max)
            lexical = alpha * bm25_norm
            semantic = (1.0 - alpha) * vector_norm
            parts = {
                "params": {
                    "alpha": alpha,
                    "lexical_range": (bm25_min, bm25_max),
                    "vector_range": (vec_min, vec_max),
                },
                "lexical_norm": bm25_norm,
                "vector_norm": vector_norm,
            }
            learned = 0.0
            if options.sparse_vector is not None:
                sparse_norm = 0.0
                if sparse_rank >= 0:
                    sparse_norm = self._min_max_scale(sparse_score, sp_min, sp_max)
                learned = options.sparse_weight * sparse_norm
                parts["params"]["sparse_weight"] = options.sparse_weight
                parts["params"]["sparse_range"] = (sp_min, sp_max)
                parts["sparse_norm"] = sparse_norm
        parts["lexical_part"] = lexical
        parts["vector_part"] = semantic
        parts["sparse_part"] = learned
        return lexical + semantic + learned, parts

    def _fuse(
        self,
        bm25: dict[Any, tuple[float, int]],
        vector: dict[Any, tuple[float, int]],
        sparse: dict[Any, tuple[float, int]],
        by_docnum: bool,
        norms: _Norms,
        limit: int,
        options: _Options,
    ) -> list[HybridResult]:
        """Fuse score maps keyed by docnum (native column) or by doc_id."""
        scored: list[tuple[float, Any, float, float, dict[str, ChannelScore]]] = []
        for key in set(bm25) | set(vector) | set(sparse):
            bm25_entry = bm25.get(key, _ABSENT)
            vector_entry = vector.get(key, _ABSENT)
            sparse_entry = sparse.get(key, _ABSENT)
            score, _ = self._fusion_parts(bm25_entry, vector_entry, sparse_entry, norms, options)
            channels = {
                name: ChannelScore(*found[key])
                for name, found in (("lexical", bm25), ("vector", vector), ("sparse", sparse))
                if key in found
            }
            scored.append((score, key, bm25_entry[0], vector_entry[0], channels))

        # Ties are broken by key so the order does not depend on set order;
        # stored fields are only loaded for the results actually returned.
        scored.sort(key=lambda item: (-item[0], item[1]))
        results: list[HybridResult] = []
        for rank, (score, key, bm25_score, vector_score, channels) in enumerate(scored[:limit]):
            if by_docnum:
                docnum = key
                stored = self._searcher.stored_fields(key)
                doc_id = self._doc_id_for(key) or str(key)
                fields: dict[str, object] = dict(stored) if stored else {}
            else:
                docnum = self._docnum_for(key)
                doc_id, fields = key, self._fields_for(key)
            results.append(
                HybridResult(
                    doc_id=doc_id,
                    score=score,
                    bm25_score=bm25_score,
                    vector_score=vector_score,
                    rank=rank,
                    fields=fields,
                    channels={**channels, "fusion": ChannelScore(score, rank)},
                    docnum=docnum,
                )
            )
        return results

    def _normalize(self, scores: Iterable[tuple[float, int]]) -> tuple[float, float]:
        """Return (min, max) of the score values."""
        values = [s for s, _ in scores]
        if not values:
            return (0.0, 1.0)
        return (min(values), max(values))

    @staticmethod
    def _min_max_scale(value: float, min_val: float, max_val: float) -> float:
        """Scale ``value`` to ``[0, 1]`` using min-max normalization.

        When every score of a list is equal (a single hit, for instance), each
        is the best of its list and scales to 1.0.
        """
        if max_val == min_val:
            return 1.0 if value >= max_val else 0.0
        return (value - min_val) / (max_val - min_val)

    def _fields_for(self, doc_id: str) -> dict[str, object]:
        """Return stored fields for a given doc_id."""
        docnum = self._docnum_for(doc_id)
        if docnum is not None:
            fields = self._searcher.stored_fields(docnum)
            return dict(fields) if fields else {}
        return {}


__all__ = ["ChannelScore", "HybridResult", "HybridSearcher", "VectorResult"]
