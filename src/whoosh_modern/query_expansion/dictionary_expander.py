"""Synonym-dictionary query expander.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from whoosh_modern.linguistics.synonyms.provider import StaticSynonymProvider

from .base import BaseExpander
from .explain import ExpandedTerm

if TYPE_CHECKING:
    from whoosh.searching import Searcher


class DictionaryExpander(BaseExpander):
    """Adds synonyms from a provider or a plain dict."""

    def __init__(
        self,
        provider: Any,
        weight: float = 0.5,
        max_per_term: int | None = None,
        lowercase: bool = True,
    ) -> None:
        """Initialize the expander.

        Args:
            provider: Object with ``get_synonyms(word) -> list[str]``, or a
                ``dict[str, list[str]]`` (wrapped in ``StaticSynonymProvider``).
            weight: Weight given to every added term, in ``(0, 1]``.
            max_per_term: Max synonyms kept per original term (None = all).
            lowercase: Lowercase terms before lookup and synonyms on output.

        Raises:
            ValueError: If ``weight`` is outside ``(0, 1]``.
        """
        if not 0 < weight <= 1:
            raise ValueError("weight must be in (0, 1]")
        if isinstance(provider, dict):
            provider = StaticSynonymProvider(provider)
        self.provider = provider
        self.weight = weight
        self.max_per_term = max_per_term
        self.lowercase = lowercase

    def expand(
        self,
        terms: Sequence[str],
        *,
        searcher: Searcher | None = None,
        fieldname: str | None = None,
    ) -> list[ExpandedTerm]:
        """Return synonyms of ``terms``, deduplicated, in deterministic order.

        Args:
            terms: The original query terms.
            searcher: Unused.
            fieldname: Unused.

        Returns:
            Added synonym terms.
        """
        norm = (lambda s: s.lower()) if self.lowercase else (lambda s: s)
        originals = {norm(t) for t in terms}
        seen: set[str] = set()
        out: list[ExpandedTerm] = []
        for term in terms:
            syns = {norm(s) for s in self.provider.get_synonyms(norm(term))}
            kept = 0
            for syn in sorted(syns):
                if syn in originals or syn in seen or not syn:
                    continue
                if self.max_per_term is not None and kept >= self.max_per_term:
                    break
                seen.add(syn)
                kept += 1
                out.append(ExpandedTerm(syn, self.weight, "dictionary", term))
        return out
