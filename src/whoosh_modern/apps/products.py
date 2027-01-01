"""Canonical product schema: one field per language, facets, barcodes.

The schema covers any product source: a source adapter (see
:mod:`whoosh_modern.appdata.open_facts`) turns its rows into documents with
these field names, and leaves out what it does not know.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Mapping, Sequence
from typing import Any

from whoosh.analysis import (
    CharsetFilter,
    LowercaseFilter,
    RegexTokenizer,
    StemFilter,
    StopFilter,
)
from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, STORED, TEXT
from whoosh.lang import NoStopWords, has_stemmer, stopwords_for_language
from whoosh.sorting import FieldFacet
from whoosh.support.charset import accent_map

__all__ = [
    "COMMERCE_FIELDS",
    "PRODUCT_FACETS",
    "PRODUCT_LANGUAGES",
    "embedding_text",
    "gtin14",
    "keywords",
    "product_analyzer",
    "product_fields",
    "search_fields",
]

#: Languages that get their own field when none are given.
PRODUCT_LANGUAGES = ("fr", "en", "de", "es", "it")

#: Facets of the schema, for :meth:`SearchApplication.faceted_search`. A product counts
#: under each of its brands, categories...: a plain field name would count the first only.
PRODUCT_FACETS: dict[str, FieldFacet] = {
    name: FieldFacet(name, allow_overlap=True)
    for name in ("brands", "categories", "countries", "languages", "source", "labels")
}

#: Price and availability, for sources that give them: pass them in ``fields=``.
COMMERCE_FIELDS: dict[str, Any] = {
    "price": NUMERIC(float, stored=True, sortable=True),  # type: ignore[arg-type]
    "currency": ID(stored=True),
    "original_price": NUMERIC(float, stored=True, sortable=True),  # type: ignore[arg-type]
    "discount_percentage": NUMERIC(float, stored=True, sortable=True),  # type: ignore[arg-type]
    "availability": ID(stored=True),
    "merchant": ID(stored=True),
    "price_updated_at": DATETIME(stored=True, sortable=True),
}

#: A word, without the French or Italian elision before it: ``d'amande`` -> ``amande``.
_WORD = re.compile(r"\b(?!(?:[cdjlmnst]|qu|dell|all|un)['\u2019]\w)\w+", re.IGNORECASE)
#: Single letters that may be dropped: others matter ("vitamine C", "vitamin D").
_LETTERS = frozenset("aàeèioy")
_GTIN_LENGTHS = (8, 12, 13, 14)


def _stop_words(languages: Sequence[str]) -> frozenset[str]:
    words: set[str] = set()
    for language in languages:
        with contextlib.suppress(NoStopWords):
            words.update(stopwords_for_language(language))
    return frozenset(w for w in words if len(w) > 1 or w in _LETTERS)


def product_analyzer(
    language: str | None = None, languages: Sequence[str] = PRODUCT_LANGUAGES
) -> Any:
    """Return the analyzer of product texts in ``language``.

    Stop words go first, then accents are folded in the index and in the query,
    so "creme" finds "crème", then the stemmer of the language applies. Every
    field of an index must drop the same stop words: a query asks for each of
    its words, and one dropped from some fields only would have to be in the
    others. So the stop words are those of all ``languages``.

    Args:
        language: Language whose stemmer applies. ``None`` for brands, and for
            names whose language is unknown.
        languages: Languages of the index.
    """
    words: Any = _stop_words(languages)
    chain = (
        RegexTokenizer(_WORD)
        | LowercaseFilter()
        | StopFilter(stoplist=words, minsize=1)
        | CharsetFilter(accent_map)
    )
    if language is not None and has_stemmer(language):
        chain = chain | StemFilter(lang=language)
    return chain


def product_fields(languages: Sequence[str] = PRODUCT_LANGUAGES) -> dict[str, Any]:
    """Return the field types of the canonical product schema.

    Args:
        languages: Language codes that get their own ``product_name_<code>``
            field, with the analyzer of the language. Names in other
            languages go to ``product_name_other``.

    Raises:
        ValueError: If a code is not two or three lowercase letters.
    """
    for code in languages:
        if not re.fullmatch(r"[a-z]{2,3}", code):
            raise ValueError(f"invalid language code {code!r}: expected 'fr', 'en'...")
    plain = product_analyzer(languages=languages)

    def facet() -> KEYWORD:
        return KEYWORD(stored=True, commas=True, lowercase=False)

    return {
        "product_id": ID(stored=True, unique=True),
        "barcode": ID(stored=True),
        "gtin": ID(),
        "source": ID(stored=True),
        "product_name": TEXT(stored=True, analyzer=plain, field_boost=3.0),
        **{
            f"product_name_{code}": TEXT(stored=True, analyzer=product_analyzer(code, languages))
            for code in languages
        },
        "product_name_other": TEXT(stored=True, analyzer=plain),
        "generic_name": TEXT(stored=True, analyzer=plain),
        "brands": facet(),
        "brands_text": TEXT(analyzer=plain, field_boost=2.0),
        "categories": facet(),
        "categories_text": TEXT(analyzer=plain),
        "ingredients": TEXT(stored=True, analyzer=plain, field_boost=0.3),
        "packaging": TEXT(stored=True, analyzer=plain, field_boost=0.3),
        "labels": facet(),
        "countries": facet(),
        "languages": facet(),
        "main_language": ID(stored=True),
        "allergens": facet(),
        "quantity": STORED(),
        "completeness": NUMERIC(float, stored=True, sortable=True),  # type: ignore[arg-type]
        "last_modified": DATETIME(stored=True, sortable=True),
        "product_url": STORED(),
        "image_url": STORED(),
        "names_by_language": STORED(),
    }


def embedding_text(doc: Mapping[str, Any], language: str | None = None) -> str:
    """Return the text to embed for a canonical product document.

    One name only, then the generic name, the categories and the brands:
    mixing every language in one text would blur the vector. A multilingual
    model brings the languages together by itself.

    Args:
        doc: A canonical product document.
        language: Name to use when the product has one in this language;
            the main name otherwise.
    """
    name = (doc.get(f"product_name_{language}") if language else None) or doc.get("product_name")
    parts = (name, doc.get("generic_name"), doc.get("categories"), doc.get("brands"))
    return ". ".join(str(part).replace(",", ", ") for part in parts if part)


def search_fields(schema: Any, language: str | None = None) -> list[str]:
    """Return the text fields searched in ``language`` (every language when ``None``).

    Raises:
        ValueError: If the schema has no field for ``language``.
    """
    if language is None:
        return [name for name, field in schema.items() if isinstance(field, TEXT)]
    name = f"product_name_{language}"
    if name not in schema:
        raise ValueError(f"no field for language {language!r} in this index")
    return [name, "brands_text", "categories_text"]


def gtin14(code: str) -> str | None:
    """Return the 14-digit form of an EAN-8, UPC-A, EAN-13 or GTIN-14, else ``None``.

    Spaces and hyphens are ignored. ``None`` means that ``code`` is not a whole
    barcode: another length, other characters or a wrong check digit.
    """
    digits = re.sub(r"[\s-]", "", code)
    if len(digits) not in _GTIN_LENGTHS or not (digits.isascii() and digits.isdigit()):
        return None
    body, check = digits[:-1], int(digits[-1])
    # GS1: weights 3, 1, 3... from the digit next to the check digit, whatever the length.
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return digits.zfill(14) if (10 - total % 10) % 10 == check else None


def keywords(values: Sequence[str]) -> str:
    """Join facet values for a comma-separated field, without duplicates.

    A comma inside a value would split it: it becomes a space.
    """
    cleaned = (" ".join(value.replace(",", " ").split()) for value in values)
    return ",".join(dict.fromkeys(value for value in cleaned if value))
