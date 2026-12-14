"""Dictionary stem override for custom stemming rules.

Allows overriding the Snowball stemmer with business dictionaries
(JSON/Wiktionary). :class:`OverrideStemFilter` applies such a dictionary in an
analyzer chain, before the stemmer.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

from collections.abc import Generator, Iterable, Mapping
from typing import Any

from whoosh.analysis import StemFilter


class DictionaryStemOverride:
    """Stem override using custom dictionaries.

    Args:
        dictionary: Optional mapping of word -> stemmed form.
    """

    def __init__(self, dictionary: dict[str, str] | None = None) -> None:
        self._dictionary = dictionary or {}

    def stem(self, word: str) -> str:
        """Return the stemmed form of a word.

        If the word is in the dictionary, the dictionary form is returned.
        Otherwise, the word is returned unchanged.

        Args:
            word: The word to stem.

        Returns:
            The stemmed form.
        """
        return self._dictionary.get(word, word)

    @property
    def rules(self) -> dict[str, str]:
        """dict: A copy of the word -> stem rules."""
        return dict(self._dictionary)

    def add_rule(self, word: str, stem: str) -> None:
        """Add a custom stemming rule.

        Args:
            word: The original word.
            stem: The stemmed form.
        """
        self._dictionary[word] = stem

    def load_dict(self, dictionary: dict[str, str]) -> None:
        """Load a complete dictionary of stemming rules.

        Args:
            dictionary: Mapping of word -> stemmed form.
        """
        self._dictionary.update(dictionary)


class OverrideStemFilter(StemFilter):
    """A stem filter that looks words up in a dictionary before stemming.

    A word found in ``overrides`` becomes its dictionary form; other words
    are stemmed as by :class:`whoosh.analysis.StemFilter`. Words are looked
    up as they reach the filter (after lowercasing in the usual chains).

    The overrides are pickled with the schema, so an index keeps them.

    Args:
        overrides: Word -> stem mapping.
        **kwargs: Passed to :class:`whoosh.analysis.StemFilter` (``lang``,
            ``stemfn``, ``ignore``, ``cachesize``).
    """

    def __init__(self, overrides: Mapping[str, str] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.overrides = dict(overrides or {})

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, OverrideStemFilter)
            and self.lang == other.lang
            and self.stemfn == other.stemfn
            and self.overrides == other.overrides
        )

    def __hash__(self) -> int:
        return hash((type(self), self.lang, tuple(sorted(self.overrides.items()))))

    def __call__(self, tokens: Iterable[Any]) -> Generator[Any, None, None]:
        stemfn = self._stem
        ignore = self.ignore
        overrides = self.overrides
        for token in tokens:
            if not token.stopped:
                text = token.text
                if text in overrides:
                    token.text = overrides[text]
                elif text not in ignore:
                    token.text = stemfn(text)
            yield token


__all__ = ["DictionaryStemOverride", "OverrideStemFilter"]
