"""Characterization tests for the French, Finnish, Hungarian, Italian and Spanish stemmers.

Stems are indexed, so the expected values pin the current output of each port
(including known divergences from the reference Snowball algorithms); a change
must go through ``StemFilter.snowball_version``.
"""

from __future__ import annotations

import importlib

import pytest

WORDS = {
    "french": {
        "continuellement": "continuel",
        "nationalité": "national",
        "mangeraient": "mang",
        "chanteuses": "chanteux",
        "finalement": "final",
        "heureusement": "heureux",
        "idéalisme": "idéal",
        "fermeture": "fermetur",
        "quiètement": "quiet",
        "lumineux": "lumin",
        "maisons": "maison",
        "grandement": "grand",
        "aimerions": "aim",
        "nourrissante": "nourr",
        "mouvements": "mouv",
        "agissait": "agiss",
        "complètement": "complet",
        "chevaux": "cheval",
        "journaux": "journal",
        "fèvikiment": "fèvik",
        "bejékatives": "bejek",
        "sanications": "saniqu",
        "nêpîdâjèasseamment": "nêpîdâjèass",
        "sikipiaiouèslogies": "sikipiaiouèslog",
        "dîmâvéasseseaux": "dîmâvéasseseau",
        "vêmegenuviissesences": "vêmegenuviissesent",
        "nusicéusions": "nusicéu",
        "betézîzolêifions": "betézîzolêif",
        "zinarêfalettissement": "zinarêfalet",
        "pimèissaitemment": "pimèissaitent",
        "pihizapîmeseuses": "pihizapîmes",
        "célièrement": "céli",
        "menêcâdoivements": "menêcâdo",
        "péfîmivités": "péfîm",
        "sâlèbêablement": "sâlèbê",
        "zofêicités": "zofêiqu",
        "lèzehudogabilités": "lèzehudog",
        "kêvèbibêenceière": "kêvèbibêencei",
        "nêruution": "nêruut",
        "donèhication": "doneh",
        "rejêjikicités": "rejêjik",
        "kosâceusement": "kosâc",
    },
    "finnish": {
        "talossa": "talo",
        "taloissa": "talo",
        "kirjoittaisimme": "kirjoittais",
        "ostamassa": "ostam",
        "hyvyydessä": "hyvyyd",
        "kauniimpi": "kauniimp",
        "nopeasti": "nopeast",
        "taloihin": "talo",
        "kaupunkeihin": "kaupunk",
        "lapsilla": "laps",
        "juoksemme": "juoks",
        "sanoisitte": "sanoisit",
        "tekeminen": "tekemin",
        "kirjastoistamme": "kirjasto",
        "pisäritimmäni": "pisär",
        "gäkösujettapa": "gäkösu",
        "nyvätizsiinsi": "nyvätizs",
        "hefelöbymmaa": "hefelöby",
        "nuvebäviiiseen": "nuvebäv",
        "bökäfivohänsti": "bökäfivohän",
        "rohabaiiden": "rohabai",
        "honekstaan": "honek",
        "gegänään": "gegä",
        "kehylleen": "kehy",
        "väfihejoj": "väfihej",
        "pöfevövöfföö": "pöfevövöfö",
        "misanasseen": "misanas",
    },
    "hungarian": {
        "házakban": "ház",
        "városokból": "város",
        "könyveitekkel": "könyv",
        "ablakunkon": "abl",
        "gyorsabban": "gyorsab",
        "szépségesen": "szépséges",
        "emberekért": "ember",
        "kutyáké": "kuty",
        "barátaimtól": "barát",
        "nízójusáastulkor": "nízójusa",
        "muhőjídijáinkké": "muhőjídija",
        "cokágabíjaéitekánként": "cokágabíjae",
        "fópókémokéöké": "fópókémoke",
        "hivöfákán": "hivöfa",
        "gúkálicuékéban": "gúkálicue",
        "bősoraratebanéé": "bősorarateban",
        "vápeástulért": "vápe",
        "fífúgúpákiéntõl": "fífúgúpa",
        "gükönízárüéstülképpen": "gükönízárü",
    },
    "italian": {
        "mangiarono": "mang",
        "velocemente": "veloc",
        "nazionalità": "nazional",
        "bellissimo": "bellissim",
        "ragazzi": "ragazz",
        "parlandogli": "parl",
        "dammelo": "dammel",
        "comprarlo": "compr",
        "felicemente": "felic",
        "abbracciamento": "abbracc",
        "lòdutivamente": "lòdut",
        "lìhacìzativi": "lìhacìz",
        "tètamìaeiouàèìòùazione": "tètamìaeiouàèìòù",
        "zìfàkànelogieamente": "zìfàkànelog",
        "vàdirebbeenze": "vàdirebbeent",
        "fàkìvèbitauzioni": "fàkìvèbitau",
        "ziràfikoclogie": "ziràfikoclog",
        "kadimilutosamente": "kadimilut",
        "cojìlapileicità": "cojìlapil",
        "kagabàdùgicazioni": "kagabàdùg",
        "siceròmghanti": "siceròmg",
    },
    "spanish": {
        "cantaríamos": "cant",
        "rápidamente": "rapid",
        "nacionalidad": "nacional",
        "dándomelo": "dandomel",
        "comiéndolas": "com",
        "hablaron": "habl",
        "generaciones": "gener",
        "felizmente": "feliz",
        "pueblos": "puebl",
        "jotíreiva": "jotir",
        "kadimilutuyendoselas": "kadimilutu",
        "ranéguemos": "raneg",
        "gófúmóhejadoresosas": "gofumohejadores",
        "dezéhágáramosamente": "dezehagaram",
        "codotifácarálogías": "codotifacaralog",
        "kekigófídóaraencia": "kekigofidoaraent",
        "metearéuciones": "meteareu",
        "gonákóicación": "gonak",
        "jenubopativas": "jenubop",
        "gucomisufúicidad": "gucomisufu",
        "hikujíantemente": "hikuj",
    },
}

CLASSES = {
    "french": "FrenchStemmer",
    "finnish": "FinnishStemmer",
    "hungarian": "HungarianStemmer",
    "italian": "ItalianStemmer",
    "spanish": "SpanishStemmer",
}

CASES = [(lang, word, stem) for lang, words in WORDS.items() for word, stem in words.items()]


@pytest.mark.parametrize(("lang", "word", "stem"), CASES)
def test_stem_snapshot(lang: str, word: str, stem: str) -> None:
    """Each stemmer returns the pinned stem for the word."""
    mod = importlib.import_module(f"whoosh.lang.snowball.{lang}")
    assert getattr(mod, CLASSES[lang])().stem(word) == stem


@pytest.mark.parametrize("lang", sorted(CLASSES))
def test_stemmer_reusable_and_idempotent_state(lang: str) -> None:
    """A stemmer instance gives the same result when stemming twice."""
    mod = importlib.import_module(f"whoosh.lang.snowball.{lang}")
    stemmer = getattr(mod, CLASSES[lang])()
    word = next(iter(WORDS[lang]))
    assert stemmer.stem(word) == stemmer.stem(word)


@pytest.mark.parametrize("lang", sorted(CLASSES))
def test_uppercase_and_short_words(lang: str) -> None:
    """Input is lower-cased and very short words are returned unchanged."""
    mod = importlib.import_module(f"whoosh.lang.snowball.{lang}")
    stemmer = getattr(mod, CLASSES[lang])()
    word = next(iter(WORDS[lang]))
    assert stemmer.stem(word.upper()) == stemmer.stem(word)
    assert stemmer.stem("a") == "a"
