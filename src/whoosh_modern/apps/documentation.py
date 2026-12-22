"""Technical documentation search template: code identifiers, boosted titles, facets.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from typing import Any

from whoosh.analysis import FancyAnalyzer
from whoosh.fields import ID, TEXT
from whoosh_modern.application import SearchApplication

__all__ = ["CODE_ANALYZER", "DEFAULT_FIELDS", "FACETS", "DocumentationSearchApplication"]

#: Identifier runs (dots and spaces separate them) are split on case changes,
#: ``_`` and digits, and the whole token is kept: ``getElementById`` -> get,
#: element, by, id, getelementbyid. ``Array.prototype.map`` -> array, prototype, map.
CODE_ANALYZER = FancyAnalyzer(
    expression=r"[\w$]+",
    stoplist=None,  # type: ignore[arg-type]
    minsize=1,
    gaps=False,
    mergewords=True,
)

#: Title weighs three times and headings twice a body term (BM25F ``field_boost``).
DEFAULT_FIELDS: dict[str, Any] = {
    "id": ID(stored=True, unique=True),
    "title": TEXT(stored=True, analyzer=CODE_ANALYZER, field_boost=3.0),
    "headings": TEXT(analyzer=CODE_ANALYZER, field_boost=2.0),
    "body": TEXT(analyzer=CODE_ANALYZER, field_boost=1.0),
    "section": ID(stored=True),
    "product": ID(stored=True),
    "version": ID(stored=True),
    "language": ID(stored=True),
    "url": ID(stored=True),
}

#: Facets offered by :meth:`SearchApplication.faceted_search` for this template.
FACETS = ("section", "product", "version", "language")


class DocumentationSearchApplication(SearchApplication):
    """A :class:`SearchApplication` pre-configured for technical documentation.

    Text fields use :data:`CODE_ANALYZER`, so identifiers are found by their
    parts or as a whole. ``section``, ``product``, ``version`` and ``language``
    are facets; ``url`` is stored. Pass ``fields=`` to add or replace field
    types; other arguments are those of :class:`SearchApplication`.

    Example::

        app = DocumentationSearchApplication(source=source).build()
        app.search("getElementById")
        app.faceted_search("map", facets=FACETS, filters={"version": "2.0"})
    """

    def __init__(self, **kwargs: Any) -> None:
        kwargs["fields"] = {**DEFAULT_FIELDS, **(kwargs.get("fields") or {})}
        super().__init__(**kwargs)
