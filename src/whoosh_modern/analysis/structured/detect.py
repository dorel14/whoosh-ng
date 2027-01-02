"""Recognize the identifiers of a column from a sample of its values.

A single value proves little: thirteen digits may be an EAN, an order number or
a phone number. A whole column says more, and its name too. Every rule asks that
nearly all the values be *valid* (check digit, number range...), and types that
chance could imitate ask for a name that says so. No type is better than a
wrong one: the result is a proposal, and ``None`` is a normal answer.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.registry import (
    AnalyzerConfigError,
    StructuredAnalyzerRegistry,
    get_registry,
)
from whoosh_modern.analysis.structured.results import ValidationStatus

__all__ = ["COUNTRIES", "Detection", "detect_identifier"]

#: Countries tried for national phone numbers and postal codes, in this order.
COUNTRIES: tuple[str, ...] = (
    "FR",
    "BE",
    "CH",
    "LU",
    "DE",
    "ES",
    "IT",
    "NL",
    "PT",
    "GB",
    "US",
    "CA",
)

_GLANCE = 20  # values checked first
#: Types that a check protects, with the values needed to trust it without a name.
_CHECKED = {
    "iban": 1,
    "nir": 3,
    "container": 2,
    "mrn": 3,
    "incoterm": 3,
    "siret": 5,
    "isbn": 5,
    "issn": 5,
    "vat": 5,
    "siren": 5,
    "vin": 5,
}
_MIXED = re.compile(r"[A-Za-z].*\d|\d.*[A-Za-z]", re.DOTALL)
_SHARE = 0.9  # of the values that must be valid
_NAMED_SHARE = 0.6  # when the name of the column says the type
_NAMES = {
    "email": r"e?mail|courriel",
    "url": r"url|lien|link|site|web|website|homepage|href",
    "phone": r"tel|telephone|phone|mobile|portable|fax|gsm|cell",
    "gtin": r"ean|ean13|gtin|upc|gencod|barcode|code ?barres?",
    "sscc": r"sscc|palette|pallet|colis",
    "gs1": r"gs1|(?:gs1|ean) ?128|data ?matrix|etiquette",
    "postal_code": r"cp|code ?postal|codepostal|postal|postal ?code|postcode|zip|zip ?code|plz",
    "ip": r"ip|ip ?address|adresse ?ip",
    "uuid": r"uuid|guid",
    "isbn": r"isbn|isbn ?1[03]",
    "issn": r"issn",
    "isrc": r"isrc",
    "vin": r"vin|chassis|numero ?serie ?vehicule",
    "iban": r"iban|rib",
    "nir": r"nir|secu|securite ?sociale",
    "siren": r"siren",
    "siret": r"siret",
    "vat": r"tva|vat|tax ?id|ust ?id ?nr",
    "eori": r"eori",
    "mrn": r"mrn|declaration",
    "container": r"container|conteneur|ctr",
    "incoterm": r"incoterms?",
    "customs_code": (
        r"douanes?|douaniere?|nomenclatures?|taric|customs|commodity|tariff"
        r"|hs|sh|nc|ngp|hts"
    ),
}


@dataclass(frozen=True)
class Detection:
    """A likely type of identifier.

    Attributes:
        type: Name of the analyzer.
        options: Options of the analyzer (``{"region": "FR"}``).
        share: Share of the values that are valid, from 0 to 1.
        named: Whether the name of the column was needed to decide.
        facet: Component worth a facet, because several values share it.
    """

    type: str
    options: Mapping[str, Any] = field(default_factory=dict)
    share: float = 1.0
    named: bool = False
    facet: str | None = None


def _words(name: str) -> str:
    """Return a column name as plain words: ``Code_Postal`` -> ``code postal``."""
    text = unicodedata.normalize("NFKD", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z]+|\d+", text))


def _is_named(name: str, kind: str) -> bool:
    return re.search(rf"(?:^| )(?:{_NAMES[kind]})(?: |$)", _words(name)) is not None


def _share(analyzer: StructuredAnalyzer, values: Sequence[str], *accepted: str) -> float:
    allowed = {ValidationStatus.VALID, *accepted}
    return sum(analyzer.validate(v).status in allowed for v in values) / len(values)


def detect_identifier(
    values: Sequence[Any],
    name: str = "",
    *,
    countries: Sequence[str] = COUNTRIES,
    registry: StructuredAnalyzerRegistry | None = None,
) -> Detection | None:
    """Return the type of identifier that ``values`` most likely are.

    Args:
        values: Distinct values of one column; empty ones are ignored.
        name: Name of the column.
        countries: Countries to try, in order, for phone numbers and postal
            codes. Several may fit: the first one wins.
        registry: Analyzers to use; the shared registry if omitted.

    Returns:
        The type, or ``None`` when the values may be anything.
    """
    texts = [text for value in values if value is not None and (text := str(value).strip())]
    if not texts:
        return None
    known = registry or get_registry()

    def found(kind: str, *accepted: str, **options: Any) -> Detection | None:
        named = kind in _NAMES and _is_named(name, kind)
        analyzer = known.create(kind, options)
        if len(texts) > _GLANCE and _share(analyzer, texts[:_GLANCE], *accepted) < 0.3:
            return None  # most columns are something else: do not check every value
        share = _share(analyzer, texts, *accepted)
        if share < (_NAMED_SHARE if named else _SHARE):
            return None
        by_name = named and (share < _SHARE or kind in ("phone", "postal_code"))
        return Detection(kind, options, share, by_name, _facet(analyzer, texts))

    described = [kind for kind in known.list() if known.definition(kind)]
    for kind in described:  # the codes of the user, when the column has their name
        label = str((known.definition(kind) or {}).get("label") or "")
        if _words(name) in (_words(kind), _words(label)) and (detection := found(kind)):
            return detection
    for kind in ("email", "uuid", "ip"):
        if known.has(kind) and (detection := found(kind)):
            return detection
    for kind, least in _CHECKED.items():
        # A check digit that is right on enough values is no accident. Otherwise
        # the name of the column must say what they are.
        enough = len(texts) >= least and (kind != "vat" or all(t[:2].isalpha() for t in texts))
        if known.has(kind) and (enough or _is_named(name, kind)) and (detection := found(kind)):
            return detection
    for kind in ("isrc", "eori", "customs_code"):  # these have a form only
        if known.has(kind) and _is_named(name, kind) and (detection := found(kind)):
            return detection
    if known.has("vat") and _is_named(name, "vat"):
        for country in countries:
            try:
                detection = found("vat", country=country)
            except AnalyzerConfigError:  # no VAT number there
                continue
            if detection:
                return detection
    if known.has("url"):
        # "readme.md" has the form of a host: a bare name needs a hint.
        bare = _is_named(name, "url") or all(t.lower().startswith("www.") for t in texts)
        detection = found("url", *((ValidationStatus.PARTIAL,) if bare else ()))
        if detection:
            return detection
    if known.has("gtin"):
        # One random number in ten has the right check digit, and dates or
        # quantities often have eight digits.
        enough = len(texts) >= 5 and min(map(len, texts)) >= 12
        if (_is_named(name, "gtin") or enough) and (detection := found("gtin")):
            return detection
    if known.has("sscc"):
        enough = len(texts) >= 5 and all(len(t) >= 18 for t in texts)
        if (_is_named(name, "sscc") or enough) and (detection := found("sscc")):
            return detection
    if known.has("gs1"):
        # "10ABC" would read as the lot ABC: ask for the signs of a barcode, or a name.
        signs = all(t.startswith(("(", "]")) or "\x1d" in t for t in texts)
        if (_is_named(name, "gs1") or signs) and (detection := found("gs1")):
            return detection
    if known.has("phone") and (_is_named(name, "phone") or all(t[0] == "+" for t in texts)):
        try:
            tried = [{}] if all(t[0] == "+" for t in texts) else [{"region": c} for c in countries]
            for options in tried:
                if detection := found("phone", **options):
                    return detection
        except ImportError:  # the optional package is not installed
            pass
    if known.has("postal_code") and _is_named(name, "postal_code"):
        for country in countries:
            if detection := found("postal_code", country=country):
                return detection
    # Without the name, only values that mix letters and digits say enough.
    if len(texts) >= 3 and all(_MIXED.search(text) for text in texts):
        for kind in described:
            if detection := found(kind):
                return detection
    return None


def _facet(analyzer: StructuredAnalyzer, texts: Sequence[str]) -> str | None:
    """Return the facet of ``analyzer`` if its values are shared in the sample."""
    if not analyzer.facet or analyzer.sensitive:
        return None
    parts = [analyzer.extract(text).get(analyzer.facet) for text in texts]
    parts = [part for part in parts if part is not None]
    return analyzer.facet if len(set(parts)) * 2 <= len(parts) else None
