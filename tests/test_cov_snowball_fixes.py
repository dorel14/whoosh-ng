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

from whoosh.analysis.morph import SNOWBALL_VERSION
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


# --- Version 1 compatibility for existing indexes ---------------------------

# (language, word, version 1 stem, version 2 stem)
_VERSION_DIFFS = [
    ("da", "kaffehh", "kaffeh", "kaffehh"),
    ("en", "realization", "realize", "realiz"),
    ("en", "ionization", "ionize", "ioniz"),
    ("pt", "revoluci\xf3n", "revolu", "revoluci\xf3n"),
    ("pt", "evoluciones", "evolu", "evolucion"),
]


@pytest.mark.parametrize(("lang", "word", "v1", "v2"), _VERSION_DIFFS)
def test_stemmer_for_language_legacy(lang: str, word: str, v1: str, v2: str) -> None:
    """``legacy=True`` returns the version 1 port, the default version 2."""
    from whoosh.lang import stemmer_for_language

    assert stemmer_for_language(lang, legacy=True)(word) == v1
    assert stemmer_for_language(lang)(word) == v2


def test_legacy_flag_ignored_for_unchanged_languages() -> None:
    """Languages whose port did not change ignore ``legacy``."""
    from whoosh.lang import stemmer_for_language

    assert stemmer_for_language("fr", legacy=True)("chevaux") == stemmer_for_language("fr")(
        "chevaux"
    )


@pytest.mark.parametrize(("lang", "word", "v1", "v2"), _VERSION_DIFFS)
def test_stemfilter_unpickled_without_version_keeps_v1(
    lang: str, word: str, v1: str, v2: str
) -> None:
    """A StemFilter pickled before versioning (an existing index) keeps v1."""
    import pickle

    from whoosh.analysis import StemFilter

    new = StemFilter(lang=lang)
    assert new.snowball_version == SNOWBALL_VERSION
    assert pickle.loads(pickle.dumps(new))._stem(word) == v2

    old_state = new.__getstate__()
    del old_state["snowball_version"]
    old = StemFilter.__new__(StemFilter)
    old.__setstate__(old_state)
    assert old.snowball_version == 1
    assert old._stem(word) == v1


def test_index_keeps_its_snowball_version() -> None:
    """An index built with version 1 still matches its documents on reopen."""
    from whoosh import fields
    from whoosh.analysis import LowercaseFilter, RegexTokenizer, StemFilter
    from whoosh.filedb.filestore import RamStorage
    from whoosh.qparser import QueryParser

    stem_filter = StemFilter(lang="en")
    analyzer = RegexTokenizer() | LowercaseFilter() | stem_filter
    stem_filter.snowball_version = 1  # as unpickled from an old index
    stem_filter.clear()

    storage = RamStorage()
    ix = storage.create_index(fields.Schema(body=fields.TEXT(analyzer=analyzer)))
    with ix.writer() as writer:
        writer.add_document(body="realization")

    reopened = storage.open_index()
    with reopened.searcher() as searcher:
        assert list(searcher.lexicon("body")) == [b"realize"]
        query = QueryParser("body", reopened.schema).parse("realization")
        assert len(searcher.search(query)) == 1


# --- Version 3: Finnish, Hungarian and Spanish ------------------------------

# (language, word, version 2 stem, version 3 stem = reference Snowball)
_V3_DIFFS = [
    ("hu", "kertről", "kertről", "kert"),
    ("fi", "bamylh\xf6n", "bamylh\xf6n", "bamylh\xf6"),
    ("fi", "hosuhun", "hosuhu", "hosu"),
    ("es", "derevoda\xe9amos", "derevod", "derevoda"),
]


@pytest.mark.parametrize(("lang", "word", "v2", "v3"), _V3_DIFFS)
def test_snowball_version_3(lang: str, word: str, v2: str, v3: str) -> None:
    """Version 2 keeps the old Finnish/Hungarian/Spanish ports, 3 aligns them."""
    from whoosh.lang import stemmer_for_language

    assert stemmer_for_language(lang, snowball_version=2)(word) == v2
    assert stemmer_for_language(lang, snowball_version=1)(word) == v2
    assert stemmer_for_language(lang, legacy=True)(word) == v2
    assert stemmer_for_language(lang)(word) == v3
    assert stemmer_for_language(lang, snowball_version=3)(word) == v3


def test_version_2_keeps_danish_english_portuguese_fixes() -> None:
    """An index saved in version 2 keeps the version 2 Danish stems."""
    from whoosh.lang import stemmer_for_language

    assert stemmer_for_language("da", snowball_version=2)("kaffehh") == "kaffehh"


@pytest.mark.parametrize(("lang", "word", "v2", "v3"), _V3_DIFFS)
def test_stemfilter_saved_in_version_2_keeps_its_stems(
    lang: str, word: str, v2: str, v3: str
) -> None:
    """A StemFilter unpickled with snowball_version=2 keeps the v2 stems."""
    from whoosh.analysis import StemFilter

    state = StemFilter(lang=lang).__getstate__()
    state["snowball_version"] = 2
    old = StemFilter.__new__(StemFilter)
    old.__setstate__(state)
    assert old._stem(word) == v2
    assert StemFilter(lang=lang)._stem(word) == v3


@pytest.mark.parametrize(
    ("module", "cls", "word", "old"),
    [
        ("danish", "DanishStemmer", "kaffehh", "kaffeh"),
        ("finnish", "FinnishStemmer", "bamylh\xf6n", "bamylh\xf6n"),
    ],
)
def test_stemmer_unpickled_without_legacy_keeps_old_stems(
    module: str, cls: str, word: str, old: str
) -> None:
    """A stemmer pickled before ``legacy`` existed (empty state) keeps the old stems.

    ``__new__`` without ``__init__`` is what unpickling such an instance gives,
    for example from a schema that stored ``InternalStemmerProvider``.
    """
    import importlib

    stemmer_class = getattr(importlib.import_module(f"whoosh.lang.snowball.{module}"), cls)
    old_instance = stemmer_class.__new__(stemmer_class)
    assert old_instance.stem(word) == old
    assert stemmer_class().stem(word) != old
