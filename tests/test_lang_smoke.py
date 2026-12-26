"""Smoke tests for the standalone language modules of ``whoosh.lang``.

Covers the Lovins and Paice/Husk English stemmers, the ISRI Arabic stemmer,
the quasi-phonetic encoders (English, Spanish and Arabic Soundex) and the
WordNet thesaurus parser. Each test calls the public functions on a handful
of known inputs and locks in their deterministic output, so that an
accidental change to a rule table or code map is caught early. The WordNet
test feeds a tiny in-memory Prolog excerpt, so no external data file is
needed.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import io

import pytest

from whoosh.lang import isri, lovins, paicehusk, phonetic, wordnet


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("running", "run"),
        ("generalization", "general"),
        ("maximum", "maxim"),
        ("nationally", "nat"),
        ("happiness", "hap"),
        ("relational", "rel"),
        ("connection", "connect"),
        ("computers", "computer"),
        ("studies", "stud"),
        ("sleeping", "sleep"),
    ],
)
def test_lovins_stem(word: str, expected: str) -> None:
    """Lovins stemmer returns the locked-in stem for known English words."""
    assert lovins.stem(word) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("happiness", "happy"),
        ("computers", "comput"),
        ("studies", "study"),
        ("running", "run"),
        ("connection", "connect"),
    ],
)
def test_paicehusk_stem(word: str, expected: str) -> None:
    """Paice/Husk stemmer returns the locked-in stem for known English words."""
    assert paicehusk.stem(word) == expected


def test_paicehusk_stemmer_is_deterministic() -> None:
    """A fresh stemmer built from the default rules agrees with the module-level stem."""
    stemmer = paicehusk.PaiceHuskStemmer(paicehusk.defaultrules)
    for word in ("studies", "computers", "happiness"):
        assert stemmer.stem(word) == paicehusk.stem(word)


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("كتاب", "كتب"),
        ("المكتبات", "كتب"),
        ("يكتبون", "كتب"),
        ("مدرسة", "درس"),
        ("الطلاب", "طلب"),
        ("كتابهم", "كتب"),
    ],
)
def test_isri_stem(word: str, expected: str) -> None:
    """ISRI Arabic stemmer returns the locked-in root for known Arabic tokens."""
    assert isri.ISRIStemmer().stem(word) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("Robert", "r01063"),
        ("Rupert", "r01063"),
        ("Tymczak", "t05202"),
        ("Pfister", "p02306"),
        ("Honeyman", "h50505"),
        ("Smith", "s5030"),
        ("Lloyd", "l03"),
    ],
)
def test_soundex_en(word: str, expected: str) -> None:
    """English quasi-phonetic encoder returns the locked-in code."""
    assert phonetic.soundex_en(word) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("Gonzalez", "gnsls"),
        ("Hernandez", "rnnds"),
        ("Garcia", "grs"),
        ("Ruiz", "rs"),
        ("Perez", "prs"),
        ("Lopez", "lps"),
    ],
)
def test_soundex_esp(word: str, expected: str) -> None:
    """Spanish quasi-phonetic encoder returns the locked-in code."""
    assert phonetic.soundex_esp(word) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("كتاب", "031"),
        ("محمد", "053"),
        ("علي", "04"),
        ("احمد", "053"),
    ],
)
def test_soundex_ar(word: str, expected: str) -> None:
    """Arabic quasi-phonetic encoder returns the locked-in code."""
    assert phonetic.soundex_ar(word) == expected


def test_wordnet_thesaurus_from_in_memory_prolog() -> None:
    """WordNet parser builds synonym sets from a small wn_s.pl excerpt."""
    prolog = (
        "s(200001,1,'dog',n,1,0).\n"
        "s(200001,2,'canine',n,1,0).\n"
        "s(200002,1,'frank',n,1,0).\n"
        "s(200002,2,'hotdog',n,1,0).\n"
        "s(200002,3,'dog',n,1,0).\n"
        "s(300001,1,'cat',n,1,0).\n"
    )
    thesaurus = wordnet.Thesaurus.from_file(io.StringIO(prolog))
    assert thesaurus.synonyms("dog") == ["canine", "frank", "hotdog"]
    assert thesaurus.synonyms("frank") == ["dog", "hotdog"]
    assert thesaurus.synonyms("cat") == []
    assert thesaurus.synonyms("unknownword") == []


def test_french_stop_words_cover_common_function_words() -> None:
    """The French list removes les/cet/cette/leurs/dont/ni/donc and keeps été (#662)."""
    from whoosh.analysis import LanguageAnalyzer
    from whoosh.lang import stopwords_for_language

    fr = stopwords_for_language("fr")
    assert {"les", "cet", "cette", "leurs", "dont", "ni", "donc"} <= fr
    assert not {"été", "étés"} & fr
    tokens = [t.text for t in LanguageAnalyzer("fr")("les vacances d'été dont cette tenue")]
    assert "les" not in tokens
    assert "dont" not in tokens
    assert any(t.startswith("ét") for t in tokens)
