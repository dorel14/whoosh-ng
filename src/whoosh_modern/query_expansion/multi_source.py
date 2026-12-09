"""Combine several expanders.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from .base import BaseExpander
from .explain import ExpandedTerm

if TYPE_CHECKING:
    from whoosh.searching import Searcher


class MultiSourceExpander(BaseExpander):
    """Runs several expanders and merges their output."""

    def __init__(self, expanders: Sequence[BaseExpander], max_terms: int | None = None) -> None:
        """Initialize the expander.

        Args:
            expanders: Expanders to run, in priority order.
            max_terms: Max number of terms kept after merging (None = all).
        """
        self.expanders = list(expanders)
        self.max_terms = max_terms

    def expand(
        self,
        terms: Sequence[str],
        *,
        searcher: Searcher | None = None,
        fieldname: str | None = None,
    ) -> list[ExpandedTerm]:
        """Merge the output of all expanders.

        A term proposed by several sources keeps the highest weight and the
        first source that proposed it. Result is sorted by weight descending,
        then term.

        Args:
            terms: The original query terms.
            searcher: Passed to each expander.
            fieldname: Passed to each expander.

        Returns:
            Merged added terms, truncated to ``max_terms``.
        """
        originals = set(terms)
        merged: dict[str, ExpandedTerm] = {}
        for expander in self.expanders:
            for et in expander.expand(terms, searcher=searcher, fieldname=fieldname):
                if et.term in originals:
                    continue
                prev = merged.get(et.term)
                if prev is None:
                    merged[et.term] = et
                elif et.weight > prev.weight:
                    merged[et.term] = ExpandedTerm(et.term, et.weight, prev.source, prev.original)
        out = sorted(merged.values(), key=lambda t: (-t.weight, t.term))
        return out if self.max_terms is None else out[: self.max_terms]
