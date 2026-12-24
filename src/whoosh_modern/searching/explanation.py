"""One explanation for every stage of a search.

:class:`SearchExplanation` tells why a document ranks where it does. It brings
together what the query became after analysis, the lexical score tree
(:class:`whoosh.searching.explain.Explanation`), the vector similarity, the
fusion of the two (weighted or RRF) and the reranker. Each stage is present
only when the search used it.

Build one with :meth:`whoosh_modern.searching.hybrid.HybridSearcher.explain`,
:meth:`whoosh_modern.application.SearchApplication.explain` or
:func:`explain_lexical`::

    explanation = hybrid.explain("blue car", "doc-7", query_vector=vector)
    print(explanation)
    payload = explanation.to_dict()  # JSON-ready
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from whoosh.searching.explain import Explanation

if TYPE_CHECKING:
    from whoosh_modern.query_expansion import ExpansionExplanation

__all__ = [
    "FusionExplanation",
    "RerankExplanation",
    "SearchExplanation",
    "StageScore",
    "explain_lexical",
    "query_terms",
]


@dataclass
class StageScore:
    """Score of a document in one retrieval list (lexical or vector).

    Attributes:
        score: Raw score in that list (BM25F score or vector similarity).
        rank: 0-based rank in that list, or None when the document is not
            among the candidates the list returned.
    """

    score: float
    rank: int | None

    def to_dict(self) -> dict[str, Any]:
        """Return the stage as plain data.

        Returns:
            A dict with ``score`` and ``rank``.
        """
        return {"score": self.score, "rank": self.rank}


@dataclass
class FusionExplanation:
    """How the lexical and vector scores were combined.

    Attributes:
        method: ``"weighted"`` or ``"rrf"``.
        score: Fused score of the document.
        lexical_part: Share of ``score`` that comes from the lexical list.
        vector_part: Share of ``score`` that comes from the vector list.
        params: Fusion settings: ``alpha`` and the ``(min, max)`` ranges used
            for min-max normalization (weighted), or ``rrf_k`` (RRF).
        lexical_norm: Normalized lexical score (weighted only).
        vector_norm: Normalized vector score (weighted only).
        sparse_part: Share of ``score`` that comes from the sparse list.
        sparse_norm: Normalized sparse score (weighted, with a sparse
            vector only).
    """

    method: str
    score: float
    lexical_part: float
    vector_part: float
    params: dict[str, Any] = field(default_factory=dict)
    lexical_norm: float | None = None
    vector_norm: float | None = None
    sparse_part: float = 0.0
    sparse_norm: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the fusion as plain data.

        Returns:
            A dict with the same keys as the attributes.
        """
        return {
            "method": self.method,
            "score": self.score,
            "lexical_part": self.lexical_part,
            "vector_part": self.vector_part,
            "params": dict(self.params),
            "lexical_norm": self.lexical_norm,
            "vector_norm": self.vector_norm,
            "sparse_part": self.sparse_part,
            "sparse_norm": self.sparse_norm,
        }


@dataclass
class RerankExplanation:
    """What the reranker did to the document.

    Attributes:
        reranked: Whether the reranker scored this document. Documents beyond
            ``rerank_top_n`` or without text in the rerank field keep their
            fused score.
        fused_rank: 0-based rank before reranking.
        fused_score: Score before reranking.
        score: Score after reranking (the reranker's score when ``reranked``),
            or None when the document is not in the final results (reranked
            candidates beyond ``limit`` are cut).
    """

    reranked: bool
    fused_rank: int | None
    fused_score: float | None
    score: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return the rerank stage as plain data.

        Returns:
            A dict with the same keys as the attributes.
        """
        return {
            "reranked": self.reranked,
            "fused_rank": self.fused_rank,
            "fused_score": self.fused_score,
            "score": self.score,
        }


@dataclass
class SearchExplanation:
    """Why a document ranks where it does, stage by stage.

    Attributes:
        query: The query as given (text, or the query object's text form).
        parsed_query: The parsed query, as text.
        terms: Terms the query searches after analysis (and expansion), by
            field.
        doc_id: The explained document's identifier.
        score: Final score of the document, or None when it is not in the
            returned results.
        rank: 0-based final rank, or None when it is not in the returned
            results.
        lexical: Lexical score and rank of the document, if a lexical search
            ran.
        lexical_tree: Score tree of the lexical score (see
            :class:`whoosh.searching.explain.Explanation`).
        vector: Vector similarity and rank, if a vector search ran.
        sparse: Sparse dot product and rank, if a sparse search ran.
        fusion: Fusion details, if lexical and vector lists were fused.
        rerank: Reranker details, if a reranker is set.
        expansion: Terms the query expander added, if one is set.
    """

    query: str
    parsed_query: str
    terms: dict[str, list[str]]
    doc_id: str
    score: float | None
    rank: int | None
    lexical: StageScore | None = None
    lexical_tree: Explanation | None = None
    vector: StageScore | None = None
    sparse: StageScore | None = None
    fusion: FusionExplanation | None = None
    rerank: RerankExplanation | None = None
    expansion: ExpansionExplanation | None = None

    @property
    def matched(self) -> bool:
        """Whether the document is in the returned results."""
        return self.rank is not None

    def to_dict(self) -> dict[str, Any]:
        """Return the explanation as plain data (for JSON).

        Returns:
            A dict with the same keys as the attributes; absent stages are
            None.
        """
        return {
            "query": self.query,
            "parsed_query": self.parsed_query,
            "terms": {name: list(texts) for name, texts in self.terms.items()},
            "doc_id": self.doc_id,
            "score": self.score,
            "rank": self.rank,
            "lexical": self.lexical.to_dict() if self.lexical else None,
            "lexical_tree": self.lexical_tree.to_dict() if self.lexical_tree else None,
            "vector": self.vector.to_dict() if self.vector else None,
            "sparse": self.sparse.to_dict() if self.sparse else None,
            "fusion": self.fusion.to_dict() if self.fusion else None,
            "rerank": self.rerank.to_dict() if self.rerank else None,
            "expansion": self.expansion.to_dict() if self.expansion else None,
        }

    def __str__(self) -> str:
        """Render the explanation as readable text, one stage per block."""
        lines = [f"document {self.doc_id!r} for {self.query!r}"]
        if self.rank is None:
            lines.append("  not in the results")
        else:
            lines.append(f"  rank {self.rank}, score {self.score:.4f}")
        lines.append(f"  parsed query: {self.parsed_query}")
        for name, texts in self.terms.items():
            lines.append(f"  terms in {name}: {', '.join(texts)}")
        if self.expansion is not None:
            added = ", ".join(
                f"{t.term} ({t.source}, {t.weight:.3f})" for t in self.expansion.added
            )
            lines.append(f"  expansion: {added or 'no terms added'}")
        if self.lexical is not None:
            lines.append(f"  lexical: {_stage(self.lexical)}")
            if self.lexical_tree is not None:
                lines.extend("    " + line for line in str(self.lexical_tree).splitlines())
        if self.vector is not None:
            lines.append(f"  vector: {_stage(self.vector)}")
        if self.sparse is not None:
            lines.append(f"  sparse: {_stage(self.sparse)}")
        if self.fusion is not None:
            f = self.fusion
            lines.append(
                f"  fusion ({f.method}): {f.score:.4f} = lexical {f.lexical_part:.4f}"
                f" + vector {f.vector_part:.4f}"
                + (f" + sparse {f.sparse_part:.4f}" if self.sparse is not None else "")
            )
        if self.rerank is not None:
            r = self.rerank
            if r.reranked and r.score is None:
                lines.append(f"  rerank: fused rank {r.fused_rank}, cut after reranking")
            elif r.reranked:
                lines.append(f"  rerank: fused rank {r.fused_rank} -> score {r.score:.4f}")
            else:
                lines.append("  rerank: not reranked")
        return "\n".join(lines)


def _stage(stage: StageScore) -> str:
    where = "not in the candidates" if stage.rank is None else f"rank {stage.rank}"
    return f"{stage.score:.4f} ({where})"


def query_terms(query: Any) -> dict[str, list[str]]:
    """Return the terms a parsed query searches, by field, in query order.

    Args:
        query: A :class:`whoosh.query.Query`.

    Returns:
        A dict mapping field names to the term texts searched in them
        (duplicates removed). Byte texts are decoded as UTF-8.
    """
    terms: dict[str, list[str]] = {}
    for fieldname, text in query.iter_all_terms():
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        texts = terms.setdefault(fieldname, [])
        if str(text) not in texts:
            texts.append(str(text))
    return terms


def explain_lexical(
    searcher: Any,
    query: Any,
    docnum: int,
    *,
    doc_id: str | None = None,
    limit: int | None = 10,
    filter: Any = None,
) -> SearchExplanation:
    """Explain a document of a plain (lexical) search.

    Args:
        searcher: An open Whoosh searcher.
        query: A parsed :class:`whoosh.query.Query`.
        docnum: The document number to explain.
        doc_id: Identifier to report; defaults to ``str(docnum)``.
        limit: Number of results the search returns, used to find the
            document's rank. None ranks over all matches.
        filter: Filter of the search (query or docnums), so the rank is the
            one the filtered search gives.

    Returns:
        A :class:`SearchExplanation` with the lexical stage only.

    Raises:
        ValueError: If ``docnum`` is not in the index.
    """
    tree = searcher.explain(query, docnum)
    results = searcher.search(query, limit=limit, filter=filter)
    rank: int | None = None
    for position, hit in enumerate(results):
        if hit.docnum == docnum:
            rank = position
            break
    stage = StageScore(score=tree.score, rank=rank)
    return SearchExplanation(
        query=str(query),
        parsed_query=str(query),
        terms=query_terms(query),
        doc_id=str(docnum) if doc_id is None else doc_id,
        score=tree.score if rank is not None else None,
        rank=rank,
        lexical=stage,
        lexical_tree=tree,
    )
