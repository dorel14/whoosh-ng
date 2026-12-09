"""Data structures describing a query expansion.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExpandedTerm:
    """A term added to a query by an expander.

    Attributes:
        term: The added term text.
        weight: Weight in ``(0, 1]``, used as the term boost.
        source: Origin of the term, e.g. ``"dictionary"`` or ``"prf"``.
        original: The query term this one comes from, ``None`` for PRF.
    """

    term: str
    weight: float
    source: str
    original: str | None = None


@dataclass
class ExpansionExplanation:
    """Explains how a query was expanded.

    Attributes:
        original_terms: Terms found in the original query.
        added: Terms added by the expansion.
    """

    original_terms: list[str] = field(default_factory=list)
    added: list[ExpandedTerm] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation.

        Returns:
            A dict with ``original_terms`` and ``added`` entries.
        """
        return {
            "original_terms": list(self.original_terms),
            "added": [
                {
                    "term": t.term,
                    "weight": t.weight,
                    "source": t.source,
                    "original": t.original,
                }
                for t in self.added
            ],
        }

    def __str__(self) -> str:
        """Return one line per added term."""
        if not self.added:
            return "no terms added"
        return "\n".join(f"{t.term} (source={t.source}, weight={t.weight:.3f})" for t in self.added)
