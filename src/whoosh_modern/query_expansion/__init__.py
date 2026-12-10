"""Query expansion: synonyms, pseudo-relevance feedback, multi-source.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from .base import BaseExpander
from .dictionary_expander import DictionaryExpander
from .explain import ExpandedTerm, ExpansionExplanation
from .middleware import QueryExpansionMiddleware
from .multi_source import MultiSourceExpander
from .presets import QueryExpansionPresets
from .prf import PseudoRelevanceFeedbackExpander
from .query_builder import QueryExpander

__all__ = [
    "BaseExpander",
    "DictionaryExpander",
    "ExpandedTerm",
    "ExpansionExplanation",
    "MultiSourceExpander",
    "PseudoRelevanceFeedbackExpander",
    "QueryExpander",
    "QueryExpansionMiddleware",
    "QueryExpansionPresets",
]
