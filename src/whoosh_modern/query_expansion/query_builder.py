"""Rewrite queries with expanded terms.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from whoosh.query import Or, Query, Term

from .base import BaseExpander
from .explain import ExpansionExplanation

if TYPE_CHECKING:
    from whoosh.searching import Results, Searcher


class QueryExpander:
    """Expands a Whoosh query with the terms of a :class:`BaseExpander`."""

    def __init__(self, expander: BaseExpander, fieldname: str, original_boost: float = 1.0) -> None:
        """Initialize the query expander.

        Args:
            expander: Strategy that produces the extra terms.
            fieldname: Field whose terms are expanded.
            original_boost: Multiplier applied to the original query's boost.
        """
        self.expander = expander
        self.fieldname = fieldname
        self.original_boost = original_boost

    def _terms(self, query: Query) -> list[str]:
        seen: list[str] = []
        for fname, text in query.iter_all_terms():
            if fname != self.fieldname:
                continue
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            if text not in seen:
                seen.append(text)
        return seen

    def expand_query(
        self, query: Query, searcher: Searcher | None = None
    ) -> tuple[Query, ExpansionExplanation]:
        """Expand a query.

        Args:
            query: The original query.
            searcher: Searcher, needed by corpus-based expanders.

        Returns:
            The expanded query (the original if nothing was added) and an
            explanation.
        """
        terms = self._terms(query)
        added = (
            self.expander.expand(terms, searcher=searcher, fieldname=self.fieldname)
            if terms
            else []
        )
        explanation = ExpansionExplanation(original_terms=terms, added=list(added))
        if not added:
            return query, explanation
        base = query
        if self.original_boost != 1.0:
            base = copy.copy(query)
            base.boost = getattr(query, "boost", 1.0) * self.original_boost  # type: ignore[attr-defined]
        extra = [Term(self.fieldname, t.term, boost=t.weight) for t in added]
        return Or([base, *extra]), explanation

    def search(
        self, searcher: Searcher, query: Query, **kwargs: Any
    ) -> tuple[Results, ExpansionExplanation]:
        """Expand ``query`` then run it.

        Args:
            searcher: Searcher to use.
            query: The original query.
            **kwargs: Forwarded to ``Searcher.search``.

        Returns:
            Results and the expansion explanation.
        """
        expanded, explanation = self.expand_query(query, searcher)
        return searcher.search(expanded, **kwargs), explanation
