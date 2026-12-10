"""Ready-made query expansion setups.

Each preset returns a :class:`QueryExpander` for one field. Presets that
use a synonym dictionary take it as ``synonyms``: a ``{word: [synonyms]}``
dict or any object with ``get_synonyms(word)``.

    >>> from whoosh_modern.query_expansion import QueryExpansionPresets
    >>> expander = QueryExpansionPresets.precise("body")
    >>> expander.original_boost
    2.0

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from typing import Any

from whoosh import classify

from .base import BaseExpander
from .dictionary_expander import DictionaryExpander
from .multi_source import MultiSourceExpander
from .prf import PseudoRelevanceFeedbackExpander
from .query_builder import QueryExpander

__all__ = ["QueryExpansionPresets"]


def _with_synonyms(
    prf: PseudoRelevanceFeedbackExpander,
    synonyms: Any,
    weight: float,
    max_terms: int | None,
) -> BaseExpander:
    """Combine a PRF expander with an optional dictionary expander.

    Args:
        prf: The pseudo-relevance feedback expander.
        synonyms: Synonym dict or provider, or ``None``.
        weight: Weight of the dictionary terms.
        max_terms: Cap on the total merged terms from all sources combined.

    Returns:
        ``prf`` alone when there are no synonyms, else both merged.
    """
    if synonyms is None:
        return prf
    return MultiSourceExpander([DictionaryExpander(synonyms, weight=weight), prf], max_terms)


class QueryExpansionPresets:
    """Factory of tuned :class:`QueryExpander` setups.

    ========== ============================================================
    Preset     Behaviour
    ========== ============================================================
    fast       PRF on the top 5 hits, 3 terms (Bo1); synonyms if given.
    precise    PRF on the top 10 hits, 3 strong terms (KL), original query
               boosted x2. Few, safe additions.
    semantic   Synonyms (required) first, then PRF (Bo2) on the top 10.
    aggressive PRF on the top 20 hits, 10 terms (Bo1) plus synonyms, up to
               15 added terms. Best recall, more drift.
    ========== ============================================================
    """

    @staticmethod
    def fast(fieldname: str, synonyms: Any = None) -> QueryExpander:
        """Cheap expansion: a small feedback pass.

        Args:
            fieldname: Field to expand. Must be vectored or stored for PRF.
            synonyms: Optional synonym dict or provider.

        Returns:
            The query expander.
        """
        prf = PseudoRelevanceFeedbackExpander(top_docs=5, max_terms=3, weight=0.3)
        return QueryExpander(_with_synonyms(prf, synonyms, 0.5, 5), fieldname)

    @staticmethod
    def precise(fieldname: str, synonyms: Any = None) -> QueryExpander:
        """Conservative expansion that keeps the original terms dominant.

        Args:
            fieldname: Field to expand. Must be vectored or stored for PRF.
            synonyms: Optional synonym dict or provider.

        Returns:
            The query expander.
        """
        prf = PseudoRelevanceFeedbackExpander(
            top_docs=10, max_terms=3, model=classify.KLModel, weight=0.3, min_score=0.1
        )
        return QueryExpander(_with_synonyms(prf, synonyms, 0.4, 5), fieldname, original_boost=2.0)

    @staticmethod
    def semantic(fieldname: str, synonyms: Any) -> QueryExpander:
        """Synonym-led expansion completed by feedback terms.

        Args:
            fieldname: Field to expand. Must be vectored or stored for PRF.
            synonyms: Synonym dict or provider.

        Returns:
            The query expander.

        Raises:
            ValueError: If ``synonyms`` is ``None``.
        """
        if synonyms is None:
            raise ValueError("the semantic preset needs a synonym dictionary or provider")
        prf = PseudoRelevanceFeedbackExpander(
            top_docs=10, max_terms=5, model=classify.Bo2Model, weight=0.4
        )
        return QueryExpander(_with_synonyms(prf, synonyms, 0.8, 10), fieldname)

    @staticmethod
    def aggressive(fieldname: str, synonyms: Any = None) -> QueryExpander:
        """Recall-oriented expansion with many feedback terms.

        Args:
            fieldname: Field to expand. Must be vectored or stored for PRF.
            synonyms: Optional synonym dict or provider.

        Returns:
            The query expander.
        """
        prf = PseudoRelevanceFeedbackExpander(top_docs=20, max_terms=10, weight=0.6)
        return QueryExpander(_with_synonyms(prf, synonyms, 0.7, 15), fieldname)
