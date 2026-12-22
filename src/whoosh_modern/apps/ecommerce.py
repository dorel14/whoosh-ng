"""Product search template: boosted title, class and category facets, synonyms.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping, Sequence
from typing import Any

from whoosh.fields import ID, NUMERIC, TEXT
from whoosh_modern.application import SearchApplication
from whoosh_modern.autocomplete.inverted import InvertedIndexAutocomplete

__all__ = ["DEFAULT_FIELDS", "FACETS", "EcommerceSearchApplication"]

#: Field types of the template, named after the Wayfair WANDS product columns.
#: The title weighs three times a description term; ``field_boost`` is applied by BM25F.
DEFAULT_FIELDS: dict[str, Any] = {
    "product_id": ID(stored=True, unique=True),
    "product_name": TEXT(stored=True, field_boost=3.0),
    "product_description": TEXT(field_boost=1.0),
    "product_features": TEXT(field_boost=1.0),
    "product_class": ID(stored=True),
    "category_hierarchy": ID(stored=True),
    "rating_count": NUMERIC(int, stored=True, sortable=True),
    "average_rating": NUMERIC(float, stored=True, sortable=True),  # type: ignore[arg-type]
    "review_count": NUMERIC(int, stored=True, sortable=True),
}

#: Facets offered by :meth:`SearchApplication.faceted_search` for this template.
FACETS = ("product_class", "category_hierarchy")

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)


class EcommerceSearchApplication(SearchApplication):
    """A :class:`SearchApplication` pre-configured for a product catalog.

    The schema weights the title over the description and features, keeps the
    class and the category path as facet values and the rating columns as
    sortable numbers. Pass ``fields=`` to add or replace field types (price,
    brand...); other arguments are those of :class:`SearchApplication`
    (``vector_provider`` turns on ``hybrid_search``).

    Args:
        synonyms: Term -> equivalent terms. A query word found in the mapping
            also matches its equivalents (one-way: list both directions if
            needed). Single words only.
        title_field: Stored field used by :meth:`suggest`.
        **kwargs: Passed to :class:`SearchApplication`.

    Example::

        app = EcommerceSearchApplication(source=source, synonyms={"sofa": ["couch"]})
        app.build()
        app.faceted_search("sofa", facets=FACETS)
    """

    def __init__(
        self,
        *,
        synonyms: Mapping[str, Sequence[str]] | None = None,
        title_field: str = "product_name",
        **kwargs: Any,
    ) -> None:
        kwargs["fields"] = {**DEFAULT_FIELDS, **(kwargs.get("fields") or {})}
        super().__init__(**kwargs)
        self._synonyms = {k.lower(): [s.lower() for s in v] for k, v in (synonyms or {}).items()}
        self._title_field = title_field
        self._suggest: InvertedIndexAutocomplete | None = None
        self._suggest_lock = threading.Lock()

    def _expand(self, text: str) -> str:
        """Rewrite each word with synonyms as ``(word OR syn ...)``."""
        if not self._synonyms:
            return text

        def swap(match: re.Match[str]) -> str:
            word = match.group(0)
            alts = self._synonyms.get(word.lower())
            return f"({' OR '.join([word, *alts])})" if alts else word

        # shortcut: field prefixes and operators are rewritten like words;
        # upgrade to a query-tree rewrite if needed.
        return _WORD.sub(swap, text)

    def search(self, query: Any, **kwargs: Any) -> Any:
        """Search like :meth:`SearchApplication.search`, with the synonyms applied."""
        if isinstance(query, str):
            query = self._expand(query)
        return super().search(query, **kwargs)

    def suggest(self, prefix: str, limit: int = 10) -> list[str]:
        """Return product titles starting with ``prefix`` (built on first use)."""
        with self._suggest_lock:
            if self._suggest is None:
                provider = InvertedIndexAutocomplete()
                with self.index.searcher() as searcher:
                    provider.add(
                        {
                            str(title)
                            for d in searcher.documents()
                            if (title := d.get(self._title_field)) not in (None, "")
                        }
                    )
                self._suggest = provider
        return [hit.text for hit in self._suggest.search(prefix, limit)]

    def build(self) -> EcommerceSearchApplication:
        """Build the index and reset the suggestions."""
        self._suggest = None
        super().build()
        return self
