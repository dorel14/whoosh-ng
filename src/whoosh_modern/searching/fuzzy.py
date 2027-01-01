"""Typo tolerance: widen the words of a parsed query to their close spellings.

:func:`fuzzy_query` reads the terms of the index, so a word only widens to
spellings that exist. Three rules keep the results precise:

- short words and anything with a digit (references, sizes, barcodes) stay
  exact, and so do fields that are not ``TEXT``, phrases, wildcards and
  excluded words;
- the first letters must be right, which also bounds the cost;
- a close spelling never outscores the word as typed: it is weighted down by
  its distance, and by its rarity (BM25 would otherwise favour rare typos).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from whoosh.fields import TEXT
from whoosh.query import AndNot, DisjunctionMax, Not, Term

__all__ = ["FuzzyOptions", "close_spellings", "fuzzy_query"]


@dataclass(frozen=True)
class FuzzyOptions:
    """Settings of :func:`fuzzy_query`.

    Attributes:
        min_length: Shortest word widened (one edit).
        two_edits_length: Shortest word allowed two edits.
        max_edits: Most typos accepted in a word, 1 or 2.
        prefix: First letters that must be right.
        max_variants: Most spellings added per word and field, the closest
            then the most frequent first.
        penalty: Factor applied to the score of a spelling, per edit.
    """

    min_length: int = 4
    two_edits_length: int = 8
    max_edits: int = 2
    prefix: int = 1
    max_variants: int = 10
    penalty: float = 0.7

    def __post_init__(self) -> None:
        """Check the ranges.

        Raises:
            ValueError: If a value is out of range.
        """
        if not 1 <= self.min_length <= self.two_edits_length:
            raise ValueError("min_length must be between 1 and two_edits_length")
        if self.max_edits not in (1, 2):
            raise ValueError("max_edits must be 1 or 2")
        if self.prefix < 0 or self.max_variants < 1:
            raise ValueError("prefix must be 0 or more and max_variants 1 or more")
        if not 0.0 < self.penalty <= 1.0:
            raise ValueError("penalty must be above 0 and at most 1")


def _swapped(text: str, prefix: int) -> list[str]:
    """Return ``text`` with each pair of neighbouring letters swapped.

    The commonest typo; the automaton of the index counts it as two edits.
    """
    return [
        text[:i] + text[i + 1] + text[i] + text[i + 2 :]
        for i in range(prefix, len(text) - 1)
        if text[i] != text[i + 1]
    ]


def close_spellings(
    searcher: Any, name: str, text: str, options: FuzzyOptions
) -> list[tuple[int, int, str]]:
    """Return ``(edits, -documents, word)`` of the words of field ``name`` near ``text``.

    Best first. Empty when ``text`` is too short or has a digit.
    """
    if len(text) < options.min_length or any(char.isdigit() for char in text):
        return []
    reader = searcher.reader()
    furthest = options.max_edits if len(text) >= options.two_edits_length else 1
    found = dict.fromkeys(_swapped(text, options.prefix), 1)
    for edits in range(1, furthest + 1):
        for word in reader.terms_within(name, text, edits, prefix=options.prefix):
            if word != text:
                found.setdefault(word, edits)
    ranked = [(edits, -reader.doc_frequency(name, word), word) for word, edits in found.items()]
    return sorted(variant for variant in ranked if variant[1])[: options.max_variants]


def _widen(searcher: Any, term: Any, options: FuzzyOptions) -> Any:
    name, text = term.fieldname, term.text
    schema = searcher.schema
    if not isinstance(text, str) or name not in schema or not isinstance(schema[name], TEXT):
        return term
    variants = close_spellings(searcher, name, text, options)
    if not variants:
        return term
    words = [text] if searcher.doc_frequency(name, text) else [v[2] for v in variants]
    reference = min(searcher.idf(name, word) for word in words)
    spellings = [
        Term(
            name,
            word,
            boost=term.boost
            * options.penalty**edits
            * min(1.0, reference / max(searcher.idf(name, word), 1e-9)),
        )
        for edits, _, word in variants
    ]
    return DisjunctionMax([term, *spellings])


def fuzzy_query(query: Any, searcher: Any, options: FuzzyOptions | None = None) -> Any:
    """Return ``query`` with its words widened to the close spellings of the index.

    Args:
        query: A parsed ``whoosh.query.Query``; it is not modified.
        searcher: The searcher that will run the query.
        options: The settings; default :class:`FuzzyOptions`.

    Returns:
        The widened query, or an equal one when no word has a close spelling.
    """
    options = options or FuzzyOptions()
    if type(query) is Term:
        return _widen(searcher, query, options)
    if isinstance(query, Not) or query.is_leaf():
        return query
    if isinstance(query, AndNot):
        return AndNot(fuzzy_query(query.a, searcher, options), query.b)
    return query.apply(lambda child: fuzzy_query(child, searcher, options))
