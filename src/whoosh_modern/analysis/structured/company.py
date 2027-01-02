"""Companies, people and bank accounts: SIREN, SIRET, VAT, IBAN, French NIR."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import (
    is_digits,
    iso7064_mod97,
    luhn_check_digit,
)
from whoosh_modern.analysis.structured.results import ValidationResult, ValidationStatus

__all__ = ["IBANAnalyzer", "NIRAnalyzer", "SIRENAnalyzer", "SIRETAnalyzer", "VATAnalyzer"]


def _compact(value: str) -> str:
    return re.sub(r"[\s.-]", "", value).upper()


def _luhn(digits: str) -> bool:
    return luhn_check_digit(digits[:-1]) == int(digits[-1])


class SIRENAnalyzer(StructuredAnalyzer):
    """SIREN numbers: the nine digits of a French company."""

    name: ClassVar[str] = "siren"

    def normalize(self, value: str) -> str:
        """Return the nine digits."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the length and the check digit."""
        text = _compact(value)
        if not is_digits(text):
            return ValidationResult.invalid("characters")
        if len(text) != 9:
            return ValidationResult.invalid("length")
        return ValidationResult.ok() if _luhn(text) else ValidationResult.invalid("check_digit")


class SIRETAnalyzer(StructuredAnalyzer):
    """SIRET numbers: an establishment of a French company, found by its SIREN too.

    Components: ``siren``, ``nic`` (the five digits of the establishment).
    """

    name: ClassVar[str] = "siret"
    searchable: ClassVar[tuple[str, ...]] = ("siren",)
    facet: ClassVar[str] = "siren"
    _LA_POSTE = "356000000"  # its establishments follow another rule

    def normalize(self, value: str) -> str:
        """Return the fourteen digits."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the length and the check digits."""
        text = _compact(value)
        if not is_digits(text):
            return ValidationResult.invalid("characters")
        if len(text) != 14:
            return ValidationResult.invalid("length")
        post = text.startswith(self._LA_POSTE) and sum(map(int, text)) % 5 == 0
        if post or (_luhn(text[:9]) and _luhn(text)):
            return ValidationResult.ok()
        return ValidationResult.invalid("check_digit")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the company and the establishment."""
        text = _compact(value)
        if not is_digits(text) or len(text) != 14:
            return {}
        return {"siren": text[:9], "nic": text[9:]}


# -- VAT --------------------------------------------------------------------


def _weighted(digits: str, weights: Iterable[int]) -> int:
    return sum(int(d) * w for d, w in zip(digits, weights, strict=False))


def _vat_fr(text: str) -> bool:
    key, siren = text[:2], text[2:]
    if not siren.startswith("000") and not _luhn(siren):  # 000: Monaco
        return False
    return not key.isdigit() or int(key) == (12 + 3 * (int(siren) % 97)) % 97


def _vat_de(text: str) -> bool:  # ISO 7064, mod 11,10
    product = 10
    for digit in text[:-1]:
        product = ((int(digit) + product) % 10 or 10) * 2 % 11
    return (11 - product) % 10 == int(text[-1])


#: Form of the number of each country after its two letters, and its check when known here.
_VAT: dict[str, tuple[str, Callable[[str], bool] | None]] = {
    "AT": (r"U\d{8}", None),
    "BE": (r"[01]\d{9}", lambda t: 97 - int(t[:8]) % 97 == int(t[8:])),
    "BG": (r"\d{9,10}", None),
    "CH": (r"E\d{9}(?:MWST|TVA|IVA)?", None),
    "CY": (r"\d{8}[A-Z]", None),
    "CZ": (r"\d{8,10}", None),
    "DE": (r"\d{9}", _vat_de),
    "DK": (r"\d{8}", lambda t: _weighted(t, (2, 7, 6, 5, 4, 3, 2, 1)) % 11 == 0),
    "EE": (r"\d{9}", None),
    "EL": (r"\d{9}", None),
    "ES": (r"[A-Z0-9]\d{7}[A-Z0-9]", None),
    "FI": (r"\d{8}", None),
    "FR": (r"[0-9A-HJ-NP-Z]{2}\d{9}", _vat_fr),
    "GB": (r"\d{9}(?:\d{3})?|GD\d{3}|HA\d{3}", None),
    "HR": (r"\d{11}", None),
    "HU": (r"\d{8}", None),
    "IE": (r"\d[A-Z0-9+*]\d{5}[A-Z]{1,2}", None),
    "IT": (r"\d{11}", _luhn),
    "LT": (r"\d{9}(?:\d{3})?", None),
    "LU": (r"\d{8}", lambda t: int(t[:6]) % 89 == int(t[6:])),
    "LV": (r"\d{11}", None),
    "MT": (r"\d{8}", None),
    "NL": (r"\d{9}B\d{2}", None),
    "PL": (r"\d{10}", lambda t: _weighted(t, (6, 5, 7, 2, 3, 4, 5, 6, 7)) % 11 == int(t[-1])),
    "PT": (r"\d{9}", lambda t: -_weighted(t[:8], range(9, 1, -1)) % 11 % 10 == int(t[-1])),
    "RO": (r"\d{2,10}", None),
    "SE": (r"\d{12}", None),
    "SI": (r"\d{8}", None),
    "SK": (r"\d{10}", None),
    "XI": (r"\d{9}(?:\d{3})?|GD\d{3}|HA\d{3}", None),
}
_VAT_FORMS = {
    country: re.compile(rf"(?:{form})\Z", re.ASCII) for country, (form, _) in _VAT.items()
}


class VATAnalyzer(StructuredAnalyzer):
    """VAT numbers of the European Union, of the United Kingdom and of Switzerland.

    The check digits are verified for Belgium, Denmark, France, Germany, Italy,
    Luxembourg, Poland and Portugal; elsewhere the form alone is, and the result
    carries the warning ``format_only``. Nobody is asked whether the number is
    active.

    Components: ``country`` (``EL`` for Greece), ``national_number`` (in
    France, the SIREN).

    Args:
        country: Country of the numbers written without one.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "vat"
    searchable: ClassVar[tuple[str, ...]] = ("national_number",)
    facet: ClassVar[str] = "country"

    def __init__(self, *, country: str = "", components: Iterable[str] | None = None) -> None:
        super().__init__(components=components)
        self.country = country.upper()
        if self.country and self.country not in _VAT:
            raise ValueError(f"unknown country {country!r}, known: {', '.join(_VAT)}")

    def _split(self, value: str) -> tuple[str, str] | None:
        """Return the country and the number, if they have the right form."""
        text = _compact(value)
        text = f"EL{text[2:]}" if text.startswith("GR") else text
        for country, number in ((text[:2], text[2:]), (self.country, text)):
            if country == "BE" and len(number) == 9:  # the former length
                number = f"0{number}"
            if country in _VAT and _VAT_FORMS[country].match(number):
                return country, number
        return None

    def normalize(self, value: str) -> str:
        """Return the country and the number, without spaces nor dots."""
        found = self._split(value)
        return "".join(found) if found else value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the form, and the check digits of the countries listed."""
        found = self._split(value)
        if found is None:
            return ValidationResult.invalid("format")
        check = _VAT[found[0]][1]
        if check is None:
            return ValidationResult.ok("format_only")
        return ValidationResult.ok() if check(found[1]) else ValidationResult.invalid("check_digit")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the country and the national number."""
        found = self._split(value)
        if found is None:
            return {}
        country, number = found
        return {"country": country, "national_number": number[2:] if country == "FR" else number}


# -- bank accounts ------------------------------------------------------------

_IBAN_LENGTHS = {
    item[:2]: int(item[2:])
    for item in [
        "AD24",
        "AE23",
        "AL28",
        "AT20",
        "AZ28",
        "BA20",
        "BE16",
        "BG22",
        "BH22",
        "BR29",
        "BY28",
        "CH21",
        "CR22",
        "CY28",
        "CZ24",
        "DE22",
        "DK18",
        "DO28",
        "EE20",
        "EG29",
        "ES24",
        "FI18",
        "FO18",
        "FR27",
        "GB22",
        "GE22",
        "GI23",
        "GL18",
        "GR27",
        "GT28",
        "HR21",
        "HU28",
        "IE22",
        "IL23",
        "IQ23",
        "IS26",
        "IT27",
        "JO30",
        "KW30",
        "KZ20",
        "LB28",
        "LC32",
        "LI21",
        "LT20",
        "LU20",
        "LV21",
        "MC27",
        "MD24",
        "ME22",
        "MK19",
        "MR27",
        "MT31",
        "MU30",
        "NL18",
        "NO15",
        "PK24",
        "PL28",
        "PS29",
        "PT25",
        "QA29",
        "RO24",
        "RS22",
        "SA24",
        "SC31",
        "SE24",
        "SI19",
        "SK24",
        "SM27",
        "ST25",
        "SV28",
        "TL23",
        "TN24",
        "TR26",
        "UA29",
        "VA22",
        "VG24",
        "XK20",
    ]
}


class IBANAnalyzer(StructuredAnalyzer):
    """International bank account numbers. Sensitive: found whole, never by a part.

    Components: ``country``, and ``bank_code`` in France and Monaco. Neither is
    indexed unless asked for.
    """

    name: ClassVar[str] = "iban"
    facet: ClassVar[str] = "country"
    sensitive: ClassVar[bool] = True
    _FORM = re.compile(r"[A-Z]{2}\d{2}[0-9A-Z]{11,30}\Z", re.ASCII)

    @staticmethod
    def _text(value: str) -> str:
        return _compact(value).removeprefix("IBAN").lstrip(":")

    def normalize(self, value: str) -> str:
        """Return the number without spaces, in capitals."""
        return self._text(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the form, the length for the country and the check digits."""
        text = self._text(value)
        if not self._FORM.match(text):
            return ValidationResult.invalid("format")
        length = _IBAN_LENGTHS.get(text[:2])
        if length is not None and len(text) != length:
            return ValidationResult.invalid("length")
        if iso7064_mod97(text[4:] + text[:4]) != 1:
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok(*(() if length else ("unknown_country",)))

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the country, and the bank in France."""
        text = self._text(value)
        if not self._FORM.match(text):
            return {}
        found = {"country": text[:2]}
        if text[:2] in ("FR", "MC"):
            found["bank_code"] = text[4:9]
        return found


# -- people -------------------------------------------------------------------


class NIRAnalyzer(StructuredAnalyzer):
    """French social security numbers (NIR). Sensitive: read this before using it.

    The number tells the sex, the date and the place of birth of a person, and
    French law restricts who may process it. So it is found whole, never by a
    part; it is not proposed for an index; and nothing is extracted from it
    unless ``components`` names what is needed.

    Components, on request: ``sex``, ``birth_year`` (two digits),
    ``birth_month``, ``department``.

    Args:
        components: Names of the components to extract and index.
    """

    name: ClassVar[str] = "nir"
    sensitive: ClassVar[bool] = True
    _FORM = re.compile(r"([123478])(\d{2})(\d{2})(\d{2}|2[AB])(\d{6})(\d{2})?\Z", re.ASCII)

    def normalize(self, value: str) -> str:
        """Return the number without spaces."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the form and the key; without its key, the number is ``partial``."""
        match = self._FORM.match(_compact(value))
        if match is None:
            return ValidationResult.invalid("format")
        if match[6] is None:
            return ValidationResult(ValidationStatus.PARTIAL, warnings=("key_missing",))
        number = "".join(match.groups()[:5]).replace("2A", "19").replace("2B", "18")
        if 97 - int(number) % 97 != int(match[6]):
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the components asked for, and no other."""
        match = self._FORM.match(_compact(value)) if self.components else None
        if match is None:
            return {}
        found = {
            "sex": "M" if match[1] in "137" else "F",
            "birth_year": match[2],
            "birth_month": match[3],
            "department": match[4],
        }
        return {name: found[name] for name in self.components if name in found}
