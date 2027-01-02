"""Look for an identifier, and say how: as written, normalized, by a part.

:func:`~whoosh_modern.searching.parsing.parse_query` is enough for a search box.
Use :class:`StructuredQuery` when the application knows what it is given: the
number on a label, or the first characters of a reference.

Example::

    query = StructuredQuery("phone", "06 12 34 56 78").build(schema)
    searcher.search(query)
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

from whoosh.query import (
    And,
    ConstantScoreQuery,
    DisjunctionMax,
    NullQuery,
    Or,
    Prefix,
    Term,
    Wildcard,
)
from whoosh_modern.analysis.structured.base import MAX_LENGTH, StructuredAnalyzer
from whoosh_modern.analysis.structured.results import ValidationStatus

if TYPE_CHECKING:
    from whoosh.fields import Schema

__all__ = ["DEFAULT_WEIGHTS", "MIN_PARTIAL", "SearchMode", "StructuredQuery"]

#: Fewest characters of a partial search: shorter ones match nearly everything.
MIN_PARTIAL = 3


class SearchMode(StrEnum):
    """How a value is looked for."""

    EXACT = "exact"
    """Without rewriting it: an identifier that is valid is found in its canonical form only."""
    NORMALIZED = "normalized"
    """Whatever its writing."""
    COMPONENT = "component"
    """As a part that is indexed: the domain of an address, the lot of a barcode."""
    PARTIAL = "partial"
    """By some of its characters. Never used unless asked for."""


#: Score of each mode. Identifiers are right or wrong: how often a term comes
#: says nothing of them, so the score does not depend on it.
DEFAULT_WEIGHTS: Mapping[str, float] = MappingProxyType(
    {"exact": 4.0, "normalized": 3.0, "component": 1.0, "partial": 0.5}
)


@dataclass(frozen=True)
class StructuredQuery:
    """A search for one identifier in one field.

    With several modes, a document counts once, with the score of its best one.

    Attributes:
        field: Name of a field whose analyzer is a structured one.
        value: The identifier, or a part of it.
        mode: A :class:`SearchMode`, its name, or several.
        match: Where the characters of a ``partial`` search are: ``prefix``,
            ``suffix`` or ``contains``. The last two read all the terms of
            the field.
        weights: Scores by mode, over :data:`DEFAULT_WEIGHTS`.
    """

    field: str
    value: str
    mode: SearchMode | str | Sequence[SearchMode | str] = SearchMode.NORMALIZED
    match: Literal["prefix", "suffix", "contains"] = "prefix"
    weights: Mapping[str, float] = dataclasses.field(default_factory=dict)

    def __repr__(self) -> str:  # the value may be private
        return f"StructuredQuery({self.field!r}, mode={self.mode!r})"

    def build(self, schema: Schema) -> Any:
        """Return the ``whoosh.query.Query``.

        ``exact`` and ``normalized`` find nothing for a value that is not a
        complete identifier; ``component`` looks it up as it is. An analyzer
        that checks nothing (``sku`` without names) cannot tell a part from a
        whole: all three then find both.

        Args:
            schema: Schema of the index.

        Raises:
            ValueError: If the field has no structured analyzer, if a mode or
                a weight is unknown, or if the partial search is too short or on a
                sensitive identifier.
        """
        analyzer = getattr(schema[self.field], "analyzer", None) if self.field in schema else None
        if not isinstance(analyzer, StructuredAnalyzer):
            raise ValueError(f"field {self.field!r} holds no structured identifier")
        names = [self.mode] if isinstance(self.mode, str) else list(self.mode)
        modes = [SearchMode(str(name).lower()) for name in names]
        if not modes:
            raise ValueError("a mode is needed")
        if unknown := sorted(set(self.weights) - set(DEFAULT_WEIGHTS)):
            raise ValueError(f"unknown mode {unknown[0]!r} in the weights")
        if len(self.value) > MAX_LENGTH:
            return NullQuery
        weights = {**DEFAULT_WEIGHTS, **self.weights}
        found = [
            ConstantScoreQuery(query, weights[mode])
            for mode in dict.fromkeys(modes)
            if (query := self._query(mode, analyzer)) is not NullQuery
        ]
        if len(found) < 2:
            return found[0] if found else NullQuery
        return DisjunctionMax(found)

    def _query(self, mode: SearchMode, analyzer: StructuredAnalyzer) -> Any:
        text = self.value.strip().casefold()
        if not text:
            return NullQuery
        if mode is SearchMode.COMPONENT:
            return Term(self.field, text)
        if mode is SearchMode.PARTIAL:
            return self._partial(text, analyzer)
        if analyzer.validate(self.value).status is ValidationStatus.INVALID:
            return NullQuery
        if mode is SearchMode.EXACT:
            return Term(self.field, text)
        terms = [Term(self.field, token.text) for token in analyzer(self.value, mode="query")]
        return And(terms) if len(terms) > 1 else terms[0] if terms else NullQuery

    def _partial(self, text: str, analyzer: StructuredAnalyzer) -> Any:
        if analyzer.sensitive:
            raise ValueError(f"{analyzer.name} is sensitive: it is not searched by a part")
        if self.match not in ("prefix", "suffix", "contains"):
            raise ValueError(f"unknown match {self.match!r}")
        # As written, and as the analyzer writes it: "wh-01" and "wh01".
        texts = dict.fromkeys((text, analyzer.normalize(self.value).strip().casefold()))
        if min(map(len, texts)) < MIN_PARTIAL:
            raise ValueError(f"a partial search needs {MIN_PARTIAL} characters")
        if self.match == "prefix":
            queries: list[Any] = [Prefix(self.field, t) for t in texts]
        else:
            if any(c in t for t in texts for c in "*?[]"):
                raise ValueError("a partial search has no wildcard of its own")
            end = "*" if self.match == "contains" else ""
            queries = [Wildcard(self.field, f"*{t}{end}") for t in texts]
        return Or(queries) if len(queries) > 1 else queries[0]
