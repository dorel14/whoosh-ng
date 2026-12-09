"""Abstract base class for query expanders.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import TYPE_CHECKING

from .explain import ExpandedTerm

if TYPE_CHECKING:
    from whoosh.searching import Searcher


class BaseExpander(ABC):
    """Produces extra terms for a list of query terms."""

    @abstractmethod
    def expand(
        self,
        terms: Sequence[str],
        *,
        searcher: Searcher | None = None,
        fieldname: str | None = None,
    ) -> list[ExpandedTerm]:
        """Expand query terms.

        Args:
            terms: The original query terms.
            searcher: Searcher on the index, needed by corpus-based expanders.
            fieldname: Field the terms belong to.

        Returns:
            Only the added terms (never the originals), weights in ``(0, 1]``.
        """
