"""Pseudo-relevance-feedback query expander.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from whoosh import classify
from whoosh.query import Or, Term

from .base import BaseExpander
from .explain import ExpandedTerm

if TYPE_CHECKING:
    from whoosh.searching import Searcher


class PseudoRelevanceFeedbackExpander(BaseExpander):
    """Adds key terms of the top documents of the original query."""

    def __init__(
        self,
        top_docs: int = 10,
        max_terms: int = 5,
        model: Any = classify.Bo1Model,
        weight: float = 0.5,
        min_score: float = 0.0,
    ) -> None:
        """Initialize the expander.

        Args:
            top_docs: Number of top documents used as feedback.
            max_terms: Max number of terms added.
            model: A ``whoosh.classify`` expansion model (class or instance).
            weight: Factor applied to the normalized score, in ``(0, 1]``.
            min_score: Drop terms whose final weight is not above this value.

        Raises:
            ValueError: If ``weight`` is outside ``(0, 1]``.
        """
        if not 0 < weight <= 1:
            raise ValueError("weight must be in (0, 1]")
        self.top_docs = top_docs
        self.max_terms = max_terms
        self.model = model
        self.weight = weight
        self.min_score = min_score

    def expand(
        self,
        terms: Sequence[str],
        *,
        searcher: Searcher | None = None,
        fieldname: str | None = None,
    ) -> list[ExpandedTerm]:
        """Return feedback terms.

        Args:
            terms: The original query terms.
            searcher: Searcher on the index (required).
            fieldname: Field to search and extract terms from (required).
                It must be vectored or stored.

        Returns:
            Added terms, best first. Empty if nothing matches.

        Raises:
            ValueError: If ``searcher`` or ``fieldname`` is missing.
        """
        if searcher is None or fieldname is None:
            raise ValueError("PseudoRelevanceFeedbackExpander requires searcher and fieldname")
        if not terms:
            return []
        query = Or([Term(fieldname, t) for t in terms])
        results = searcher.search(query, limit=self.top_docs)
        if len(results) == 0:
            return []
        expander = classify.Expander(searcher.reader(), fieldname, model=self.model)
        for hit in results:
            expander.add_document(hit.docnum)
        originals = set(terms)
        out: list[ExpandedTerm] = []
        for text, score in expander.expanded_terms(self.max_terms + len(originals), normalize=True):
            weight = min(1.0, score * self.weight)
            if text in originals or weight <= self.min_score:
                continue
            out.append(ExpandedTerm(text, weight, "prf", None))
            if len(out) >= self.max_terms:
                break
        return out
