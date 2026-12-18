"""Query expansion: synonyms, pseudo-relevance feedback, multi-source, LLM.

Author: dorel14
Version: 1.1.0
"""

from __future__ import annotations

from .base import BaseExpander
from .dictionary_expander import DictionaryExpander
from .explain import ExpandedTerm, ExpansionExplanation
from .llm import DEFAULT_PROMPT, ExpansionGenerator, LLMExpander, resolve_generator
from .middleware import QueryExpansionMiddleware
from .multi_source import MultiSourceExpander
from .presets import QueryExpansionPresets
from .prf import PseudoRelevanceFeedbackExpander
from .query_builder import QueryExpander

__all__ = [
    "DEFAULT_PROMPT",
    "BaseExpander",
    "DictionaryExpander",
    "ExpandedTerm",
    "ExpansionGenerator",
    "ExpansionExplanation",
    "LLMExpander",
    "MultiSourceExpander",
    "PseudoRelevanceFeedbackExpander",
    "QueryExpander",
    "QueryExpansionMiddleware",
    "QueryExpansionPresets",
    "resolve_generator",
]
