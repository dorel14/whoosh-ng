"""Regression tests for the Danish, English and Portuguese Snowball stemmers.

The legacy ports diverged from the reference Snowball algorithms: Danish
removed "igst" only inside R1 and undoubled consonants Snowball keeps,
English sliced R1/R2 wrongly after "izer"/"ization", and Portuguese carried
the Spanish "ución" rule. The expected stems come from the reference
implementation (PyStemmer); when it is installed, a vocabulary is also
compared word by word.
"""

from __future__ import annotations

import random

import pytest

from whoosh.lang.snowball.danish import DanishStemmer
from whoosh.lang.snowball.english import EnglishStemmer
from whoosh.lang.snowball.portugese import PortugueseStemmer


@pytest.mark.parametrize(
    ("word", "stem"),
    [("venligst", "ven"), ("hurtigst", "hurt"), ("kaffehh", "kaffehh")],
)
def test_danish_matches_snowball(word: str, stem: str) -> None:
    """Danish strips "igst" outside R1 and keeps doubled "hh"."""
    assert DanishStemmer().stem(word) == stem


@pytest.mark.parametrize(
    ("word", "stem"),
    [
        ("civilization", "civil"),
        ("normalizations", "normal"),
        ("fertilizer", "fertil"),
    ],
)
def test_english_izer_ization_matches_snowball(word: str, stem: str) -> None:
    """English keeps R1/R2 consistent after the "izer"/"ization" rewrite."""
    assert EnglishStemmer().stem(word) == stem


@pytest.mark.parametrize(
    ("word", "stem"),
    [("soluci\xf3n", "soluci\xf3n"), ("soluciones", "solucion")],
)
def test_portuguese_has_no_spanish_ucion_rule(word: str, stem: str) -> None:
    """Portuguese no longer rewrites "ución"/"uciones" to "u"."""
    assert PortugueseStemmer().stem(word) == stem


def _vocabulary(alphabet: str, suffixes: list[str], size: int = 3000) -> set[str]:
    """Build pseudo-words from random stems and real suffixes."""
    rng = random.Random(7)
    words: set[str] = set()
    for _ in range(size):
        stem = "".join(rng.choice(alphabet) for _ in range(rng.randint(3, 7)))
        words.add(stem + rng.choice(suffixes))
    return words


@pytest.mark.parametrize(
    ("stemmer", "language", "alphabet", "suffixes"),
    [
        (
            DanishStemmer(),
            "danish",
            "abdefgiklmnoprstuvy\xe6\xf8\xe5",
            ["igst", "elig", "l\xf8st", "erne", "ende", "ets", "hhet"],
        ),
        (
            EnglishStemmer(),
            "english",
            "abdefgiklmnoprstu",
            ["izer", "ization", "izers", "izations", "ational", "ness"],
        ),
        (
            PortugueseStemmer(),
            "portuguese",
            "abdefgilmnoprstu",
            ["uci\xf3n", "uciones", "amento", "mente", "idade", "a\xe7\xe3o"],
        ),
    ],
)
def test_vocabulary_agrees_with_reference(
    stemmer: object, language: str, alphabet: str, suffixes: list[str]
) -> None:
    """At least 99 % of a pseudo-vocabulary matches the reference stemmer."""
    reference = pytest.importorskip("Stemmer").Stemmer(language)
    words = _vocabulary(alphabet, suffixes)
    bad = [w for w in words if stemmer.stem(w) != reference.stemWord(w)]  # type: ignore[attr-defined]
    assert len(bad) <= len(words) // 100, bad[:10]
