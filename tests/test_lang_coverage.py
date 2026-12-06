"""Branch coverage tests for the ``whoosh.lang`` stemmers.

Each test pins a known input to its expected stem or code. The pairs were
chosen to reach suffix and step branches that the smoke tests leave
unexecuted: the Snowball stemmers (generated from the Snowball algorithm
definitions), the ISRI Arabic root extractor, the Double Metaphone encoder,
the Lovins stemmer and the Porter2 (English) stemmer.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import pytest

from whoosh.lang import dmetaphone, isri, lovins, porter2
from whoosh.lang.snowball.danish import DanishStemmer
from whoosh.lang.snowball.dutch import DutchStemmer
from whoosh.lang.snowball.english import EnglishStemmer
from whoosh.lang.snowball.finnish import FinnishStemmer
from whoosh.lang.snowball.french import FrenchStemmer
from whoosh.lang.snowball.german import GermanStemmer
from whoosh.lang.snowball.hungarian import HungarianStemmer
from whoosh.lang.snowball.italian import ItalianStemmer
from whoosh.lang.snowball.norwegian import NorwegianStemmer
from whoosh.lang.snowball.portugese import PortugueseStemmer
from whoosh.lang.snowball.romanian import RomanianStemmer
from whoosh.lang.snowball.russian import RussianStemmer
from whoosh.lang.snowball.spanish import SpanishStemmer
from whoosh.lang.snowball.swedish import SwedishStemmer


def _stem_cases(cases):
    return pytest.mark.parametrize(
        ("word", "expected"),
        cases,
        ids=[w for w, _ in cases],
    )


class TestEnglishSnowball:
    @_stem_cases(
        [
            ("consign", "consign"),
            ("consigned", "consign"),
            ("consigning", "consign"),
            ("consistently", "consist"),
            ("generously", "generous"),
            ("running", "run"),
            ("hopefulness", "hope"),
            ("callousness", "callous"),
            ("decisiveness", "decis"),
            ("formalize", "formal"),
            ("formative", "format"),
            ("hopeful", "hope"),
            ("goodness", "good"),
            ("replacement", "replac"),
            ("adjustment", "adjust"),
            ("adoption", "adopt"),
            ("electrical", "electr"),
            ("dependent", "depend"),
        ],
    )
    def test_stem(self, word, expected):
        assert EnglishStemmer().stem(word) == expected


class TestPorter2English:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("skis", "ski"),
            ("skies", "sky"),
            ("dying", "die"),
            ("lying", "lie"),
            ("tying", "tie"),
            ("idly", "idl"),
            ("gently", "gentl"),
            ("ugly", "ugli"),
            ("early", "earli"),
            ("only", "onli"),
            ("singly", "singl"),
            ("inning", "inning"),
            ("outing", "outing"),
            ("herring", "herring"),
            ("exceed", "exceed"),
            ("proceed", "proceed"),
            ("succeed", "succeed"),
            ("news", "news"),
            ("atlas", "atlas"),
            ("cosmos", "cosmos"),
            ("bias", "bias"),
            ("generously", "generous"),
            ("generation", "generat"),
            ("running", "run"),
            ("happiness", "happi"),
            ("relational", "relat"),
            ("conditional", "condit"),
            ("rational", "ration"),
            ("valenci", "valenc"),
            ("hesitancy", "hesit"),
            ("digitizer", "digit"),
            ("conformabli", "conform"),
            ("radicalli", "radic"),
            ("differentli", "differ"),
            ("vileli", "vile"),
            ("analogousli", "analog"),
            ("vietnamization", "vietnam"),
            ("predication", "predic"),
            ("operator", "oper"),
            ("feudalism", "feudal"),
            ("sensitiviti", "sensit"),
            ("triplicate", "triplic"),
            ("electriciti", "electr"),
        ],
    )
    def test_stem(self, word, expected):
        assert porter2.stem(word) == expected


class TestLovinsCoverage:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("generously", "gener"),
            ("relational", "rel"),
            ("conditional", "condit"),
        ],
    )
    def test_stem(self, word, expected):
        assert lovins.stem(word) == expected


class TestDoubleMetaphone:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("Smith", ("SM0", "XMT")),
            ("Schmidt", ("XMT", "SMT")),
            ("Thompson", ("TMPSN", None)),
            ("Jose", ("HS", None)),
            ("Michael", ("MKL", "MXL")),
            ("Caesar", ("SSR", None)),
            pytest.param(
                "Thumb",
                ("0M", "TM"),
                marks=pytest.mark.xfail(
                    reason="MB at end of word: B should be silent (dumb/thumb), impl emits P",
                    strict=True,
                ),
            ),
        ],
    )
    def test_encode(self, word, expected):
        assert dmetaphone.double_metaphone(word) == expected


class TestISRIArabic:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("الكتاب", "كتب"),
            ("يكتبون", "كتب"),
            ("المكتبات", "كتب"),
        ],
    )
    def test_root(self, word, expected):
        assert isri.ISRIStemmer().stem(word) == expected


class TestRussianSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("\u043a\u043d\u0438\u0433\u0438", "\u043a\u043d\u0438\u0433"),
            ("\u043a\u043d\u0438\u0433\u0430\u043c\u0438", "\u043a\u043d\u0438\u0433"),
            (
                "\u043a\u0440\u0430\u0441\u0438\u0432\u044b\u0435",
                "\u043a\u0440\u0430\u0441\u0438\u0432",
            ),
            ("\u0433\u043e\u0432\u043e\u0440\u0438\u043b\u0438", "\u0433\u043e\u0432\u043e\u0440"),
            (
                "\u0440\u0430\u0431\u043e\u0442\u0430\u044e\u0449\u0438\u0439",
                "\u0440\u0430\u0431\u043e\u0442\u0430",
            ),
            (
                "\u0443\u0447\u0438\u0442\u0435\u043b\u044f\u043c\u0438",
                "\u0443\u0447\u0438\u0442\u0435\u043b",
            ),
            ("\u0436\u0438\u0437\u043d\u044c", "\u0436\u0438\u0437\u043d"),
            (
                "\u043a\u0440\u0430\u0441\u0438\u0432\u0435\u0439\u0448\u0438\u0439",
                "\u043a\u0440\u0430\u0441\u0438\u0432",
            ),
        ],
    )
    def test_stem(self, word, expected):
        assert RussianStemmer().stem(word) == expected


class TestHungarianSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("h\u00e1zakban", "h\u00e1z"),
            ("emberek", "ember"),
            ("gyerekeknek", "gyerek"),
        ],
    )
    def test_stem(self, word, expected):
        assert HungarianStemmer().stem(word) == expected


class TestFinnishSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("talossa", "talo"),
            ("taloissa", "talo"),
            ("lapsille", "laps"),
            ("kauniin", "kaun"),
        ],
    )
    def test_stem(self, word, expected):
        assert FinnishStemmer().stem(word) == expected


class TestSpanishSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("cantando", "cant"),
            ("r\u00e1pidamente", "rapid"),
            ("perfectamente", "perfect"),
            ("hablamos", "habl"),
            ("amigos", "amig"),
            ("casas", "cas"),
            ("comunicaci\u00f3n", "comun"),
            ("ni\u00f1os", "ni\u00f1"),
        ],
    )
    def test_stem(self, word, expected):
        assert SpanishStemmer().stem(word) == expected


class TestFrenchSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("adresses", "adress"),
            ("chanteuses", "chanteux"),
            ("programmation", "programm"),
        ],
    )
    def test_stem(self, word, expected):
        assert FrenchStemmer().stem(word) == expected


class TestGermanSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("H\u00e4user", "haus"),
            ("Kinder", "kind"),
            ("laufende", "laufend"),
            ("gehen", "geh"),
        ],
    )
    def test_stem(self, word, expected):
        assert GermanStemmer().stem(word) == expected


class TestDutchSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("fietsen", "fiets"),
            ("kinderen", "kinder"),
            ("mogelijkheden", "mogelijk"),
        ],
    )
    def test_stem(self, word, expected):
        assert DutchStemmer().stem(word) == expected


class TestItalianSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("ragazzi", "ragazz"),
            ("cantavano", "cant"),
            ("possibilit\u00e0", "possibil"),
            ("difficilmente", "difficil"),
        ],
    )
    def test_stem(self, word, expected):
        assert ItalianStemmer().stem(word) == expected


class TestPortugueseSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("cantando", "cant"),
            ("amizades", "amizad"),
            ("felizmente", "feliz"),
        ],
    )
    def test_stem(self, word, expected):
        assert PortugueseStemmer().stem(word) == expected


class TestScandinavianSnowball:
    @pytest.mark.parametrize(
        ("stemmer_cls", "word", "expected"),
        [
            (DanishStemmer, "husene", "hus"),
            (SwedishStemmer, "flickorna", "flick"),
            (NorwegianStemmer, "bilene", "bil"),
        ],
    )
    def test_stem(self, stemmer_cls, word, expected):
        assert stemmer_cls().stem(word) == expected


class TestRomanianSnowball:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("prietenii", "prieten"),
            ("ma\u0219inile", "ma\u0219in"),
            ("ora\u0219ele", "ora\u0219"),
            ("rom\u00e2neasc\u0103", "rom\u00e2n"),
            ("regretabil", "regret"),
            ("adev\u0103rat", "adev\u0103r"),
            ("vorbind", "vorb"),
            ("pomii", "pom"),
        ],
    )
    def test_stem(self, word, expected):
        assert RomanianStemmer().stem(word) == expected


class TestDoubleMetaphoneNames:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("Katherine", ("K0RN", "KTRN")),
            ("Chris", ("KRS", None)),
            ("Phillip", ("FLP", None)),
            ("Gnome", ("NM", None)),
            ("Knight", ("NT", None)),
            ("Wright", ("RT", None)),
            ("Campbell", ("KMPL", None)),
            ("Cough", ("KF", None)),
            ("Vincent", ("FNSNT", None)),
            ("Jacques", ("JKS", "AKS")),
            ("Jones", ("JNS", "ANS")),
            ("Sean", ("SN", None)),
            ("Mac", ("MK", None)),
            ("Laugh", ("LF", None)),
            ("Ocean", ("ASN", None)),
            ("Accident", ("AKSTNT", None)),
            ("Schneider", ("XNTR", "SNTR")),
            ("McGowan", ("MKN", None)),
            ("Edge", ("AJ", None)),
            ("Aubrey", ("APR", None)),
            ("Pieter", ("PTR", None)),
            ("Breaux", ("PR", None)),
            ("Ricardo", ("RKRT", None)),
            ("Bacher", ("PKR", None)),
            ("Zhang", ("JNK", None)),
            ("Rogers", ("RJRS", "RKRS")),
        ],
    )
    def test_encode(self, word, expected):
        assert dmetaphone.double_metaphone(word) == expected

    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            pytest.param(
                "Dumb",
                ("TM", None),
                marks=pytest.mark.xfail(reason="silent B after M at end not applied", strict=True),
            ),
            pytest.param(
                "Lamb",
                ("LM", None),
                marks=pytest.mark.xfail(reason="silent B after M at end not applied", strict=True),
            ),
        ],
    )
    def test_silent_b_after_m(self, word, expected):
        assert dmetaphone.double_metaphone(word) == expected


class TestISRIBranches:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("\u0643\u064e\u062a\u064e\u0628\u064e", "\u0643\u062a\u0628"),  # diacritics
            ("\u0623\u0643\u062a\u0628", "\u0643\u062a\u0628"),  # initial hamza
            ("\u0648\u0644\u064a\u0633", "\u0648\u0644\u064a\u0633"),  # stop word
            ("\u0648\u0648\u062c\u062f", "\u0648\u062c\u062f"),  # connective waw
            ("\u0648\u0627\u0644\u0643\u062a\u0627\u0628", "\u0643\u062a\u0628"),  # prefix
            pytest.param(
                "مكتبتان",
                "كتب",
                marks=pytest.mark.xfail(
                    reason="suf32 tries 2-letter suffixes before 3-letter list is exhausted",
                    strict=True,
                ),
            ),
            ("\u0645\u0643\u062a\u0628\u0627\u062a", "\u0643\u062a\u0628"),  # suffix 2
            ("\u0645\u0643\u062a\u0628", "\u0643\u062a\u0628"),
            ("\u0645\u0633\u062a\u0639\u0645\u0644", "\u0639\u0645\u0644"),
        ],
    )
    def test_normalisation_and_affixes(self, word, expected):
        assert isri.ISRIStemmer().stem(word) == expected


class TestISRIPatterns:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            # four-letter patterns (pro_w4)
            ("\u0645\u0643\u062a\u0628", "\u0643\u062a\u0628"),  # initial mim
            ("\u0643\u0627\u062a\u0628", "\u0643\u062a\u0628"),  # alif in 2nd place
            ("\u0631\u0633\u0648\u0644", "\u0631\u0633\u0644"),  # waw in 3rd place
            ("\u0643\u062a\u0628\u0629", "\u0643\u062a\u0628"),  # ta marbuta ending
            ("\u0631\u0643\u0628\u062a", "\u0631\u0643\u0628"),  # short suffix removed
            ("\u0644\u0643\u062a\u0628", "\u0643\u062a\u0628"),  # short prefix removed
            # five-letter patterns (pro_w53, pro_w54)
            ("\u0627\u0641\u062a\u0639\u0644", "\u0641\u0639\u0644"),
            ("\u0645\u0641\u0639\u0648\u0644", "\u0641\u0639\u0644"),
            ("\u0645\u062f\u0631\u0633\u0629", "\u062f\u0631\u0633"),
            ("\u064a\u0641\u062a\u0639\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0639\u0648\u0644\u0629", "\u0641\u0639\u0644"),
            ("\u0645\u0646\u0641\u0639\u0644", "\u0641\u0639\u0644"),
            ("\u0627\u0641\u0639\u0627\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0639\u0644\u0627\u0646", "\u0641\u0639\u0644"),
            ("\u062a\u0641\u0639\u064a\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0627\u0639\u0648\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0648\u0627\u0639\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0639\u0627\u0626\u0644", "\u0641\u0639\u0644"),
            ("\u0641\u0627\u0639\u0644\u0629", "\u0641\u0639\u0644"),
            ("\u0641\u0639\u0627\u0644\u064a", "\u0641\u0639\u0644"),
            ("\u0631\u0639\u0627\u0644\u062f", "\u0631\u0639\u0644\u062f"),
            ("\u0645\u0643\u0628\u0631\u062f", "\u0643\u0628\u0631\u062f"),
            ("\u0644\u0643\u0628\u0631\u062f", "\u0643\u0628\u0631\u062f"),
            # six-letter patterns (pro_w6)
            ("\u0627\u0633\u062a\u0639\u0645\u0644", "\u0639\u0645\u0644"),
            ("\u0645\u0641\u0639\u0627\u0644\u0629", "\u0641\u0639\u0644"),
            ("\u0627\u0641\u062a\u0639\u0627\u0644", "\u0641\u0639\u0644"),
            ("\u0627\u0641\u0639\u0648\u0639\u0644", "\u0641\u0639\u0644"),
            ("\u062a\u0641\u0627\u0639\u064a\u0644", "\u0641\u0639\u0644"),
            # seven-letter words reduced by suffix removal first
            pytest.param(
                "مكتبتان",
                "كتب",
                marks=pytest.mark.xfail(
                    reason="suf32 tries 2-letter suffixes before 3-letter list is exhausted",
                    strict=True,
                ),
            ),
        ],
    )
    def test_pattern(self, word, expected):
        assert isri.ISRIStemmer().stem(word) == expected


class TestLovinsConditions:
    """One ending per Lovins condition letter (A to Z, a to c).

    Each word is a base plus an ending from the Lovins table. The base
    satisfies the condition attached to that ending, so the ending must be
    removed. The expectations come from the table, not from running the code.
    """

    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("genera", "gener"),  # A
            ("raby", "rab"),  # B
            ("generent", "gener"),  # C
            ("generionate", "gener"),  # D
            ("genered", "gener"),  # E
            ("generen", "gener"),  # F
            ("statitic", "stat"),  # H
            ("generated", "gener"),  # I
            ("generinism", "gener"),  # J
            ("ceilarly", "ceil"),  # K
            ("generide", "gener"),  # L
            ("generine", "gener"),  # M
            ("genering", "gener"),  # N
            ("ceilars", "ceil"),  # O
            ("generies", "gener"),  # P
            ("generion", "gener"),  # Q
            ("generyl", "gener"),  # R
            ("staton", "stat"),  # S
            ("closor", "clos"),  # T
            ("generum", "gener"),  # U
            ("geners", "gener"),  # W
            ("ceilar", "ceil"),  # X
            ("genereature", "gener"),  # Z
            ("generite", "gener"),  # a
            ("general", "gener"),  # b
            ("ceilinity", "ceil"),  # c
        ],
    )
    def test_condition_gated_removal(self, word, expected):
        assert lovins.stem(word) == expected
