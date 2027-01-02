"""Product codes, UUIDs and postal codes: codes are text, even when made of digits."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import gs1_check_digit, is_digits
from whoosh_modern.analysis.structured.results import AnalysisResult, ValidationResult

__all__ = ["GTINAnalyzer", "PostalCodeAnalyzer", "UUIDAnalyzer"]


class GTINAnalyzer(StructuredAnalyzer):
    """Product codes of GS1: EAN-8, UPC-A (12 digits), EAN-13 and GTIN-14.

    Spaces and hyphens are removed, zeros are kept. The same product may be
    written with 12, 13 or 14 digits: every form is indexed on 14 digits too,
    so one finds the others. A wrong check digit is reported, never corrected.

    Components: ``format`` (``GTIN-13``...), ``gtin14`` and ``check_digit``.

    Args:
        canonical: ``"as_is"`` keeps the length of the code, ``"gtin14"`` pads
            the canonical form to 14 digits.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "gtin"

    def __init__(
        self, *, canonical: str = "as_is", components: Iterable[str] | None = None
    ) -> None:
        super().__init__(components=components)
        if canonical not in ("as_is", "gtin14"):
            raise ValueError("canonical must be 'as_is' or 'gtin14'")
        self.canonical = canonical

    @staticmethod
    def _digits(value: str) -> str:
        return re.sub(r"[\s-]", "", value)

    @staticmethod
    def _sized(digits: str) -> bool:
        return is_digits(digits) and len(digits) in (8, 12, 13, 14)

    def normalize(self, value: str) -> str:
        """Return the digits alone, zeros included."""
        digits = self._digits(value)
        if not self._sized(digits):
            return value.strip()
        return digits.zfill(14) if self.canonical == "gtin14" else digits

    def validate(self, value: str) -> ValidationResult:
        """Check the length and the check digit."""
        digits = self._digits(value)
        if not is_digits(digits):
            return ValidationResult.invalid("characters")
        if not self._sized(digits):
            return ValidationResult.invalid("length")
        if gs1_check_digit(digits[:-1]) != int(digits[-1]):
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``format``, ``gtin14`` and ``check_digit``."""
        digits = self._digits(value)
        if not self._sized(digits):
            return {}
        return {
            "format": f"GTIN-{len(digits)}",
            "gtin14": digits.zfill(14),
            "check_digit": digits[-1],
        }

    def query_term(self, result: AnalysisResult) -> str:
        """Look for the 14-digit form, common to every length."""
        return str(result.components.get("gtin14", result.normalized))

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Index the 14-digit form, and the digits of a wrong code."""
        return (str(result.components["gtin14"]),) if result.components else ()


class UUIDAnalyzer(StructuredAnalyzer):
    """UUID and GUID, with or without hyphens, braces or ``urn:uuid:``.

    Components: ``version``, when the UUID declares one.
    """

    name: ClassVar[str] = "uuid"

    @staticmethod
    def _uuid(value: str) -> uuid.UUID | None:
        try:
            return uuid.UUID(value.strip())
        except ValueError:
            return None

    def normalize(self, value: str) -> str:
        """Return the usual form: lower case, with hyphens."""
        found = self._uuid(value)
        return value.strip() if found is None else str(found)

    def validate(self, value: str) -> ValidationResult:
        """Check that the value is a UUID."""
        return ValidationResult.ok() if self._uuid(value) else ValidationResult.invalid("format")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``version``."""
        found = self._uuid(value)
        return {} if found is None or found.version is None else {"version": found.version}


#: country: (form, place of the area in the code)
_POSTAL: dict[str, tuple[re.Pattern[str], slice]] = {
    "FR": (re.compile(r"\d{5}\Z"), slice(0, 2)),
    "DE": (re.compile(r"\d{5}\Z"), slice(0, 2)),
    "ES": (re.compile(r"(0[1-9]|[1-4]\d|5[0-2])\d{3}\Z"), slice(0, 2)),
    "IT": (re.compile(r"\d{5}\Z"), slice(0, 2)),
    "BE": (re.compile(r"[1-9]\d{3}\Z"), slice(0, 1)),
    "CH": (re.compile(r"[1-9]\d{3}\Z"), slice(0, 1)),
    "LU": (re.compile(r"[1-9]\d{3}\Z"), slice(0, 1)),
    "NL": (re.compile(r"[1-9]\d{3}[A-Z]{2}\Z"), slice(0, 4)),
    "PT": (re.compile(r"[1-9]\d{6}\Z"), slice(0, 4)),
    "GB": (re.compile(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}\Z"), slice(0, -3)),
    "US": (re.compile(r"\d{5}(\d{4})?\Z"), slice(0, 3)),
    "CA": (re.compile(r"[A-Z]\d[A-Z]\d[A-Z]\d\Z"), slice(0, 3)),
}


class PostalCodeAnalyzer(StructuredAnalyzer):
    """Postal codes of one country.

    Spaces and hyphens are removed, letters are put in upper case, zeros are
    kept: ``01000`` is a code of the Ain, ``1000`` is not.

    Components: ``country`` and ``area``, the first characters that name a
    region (the department in France, three characters overseas).

    Args:
        country: ISO code of the country (``FR``, ``BE``, ``GB``...).
        components: Names of the components to index.
    """

    name: ClassVar[str] = "postal_code"
    facet: ClassVar[str] = "area"

    def __init__(self, *, country: str = "FR", components: Iterable[str] | None = None) -> None:
        super().__init__(components=components)
        self.country = country.upper()
        if self.country not in _POSTAL:
            raise ValueError(f"country must be one of {', '.join(sorted(_POSTAL))}")

    def normalize(self, value: str) -> str:
        """Return the code without space or hyphen, in upper case."""
        return re.sub(r"[\s-]", "", value).upper()

    def validate(self, value: str) -> ValidationResult:
        """Check the form used by the country; not that the code exists."""
        code = self.normalize(value)
        if code.isascii() and _POSTAL[self.country][0].match(code):
            return ValidationResult.ok()
        return ValidationResult.invalid("format")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``country`` and ``area``."""
        if not self.validate(value).valid:
            return {}
        code = self.normalize(value)
        place = _POSTAL[self.country][1]
        if self.country == "FR" and code[:2] in ("97", "98"):
            place = slice(0, 3)
        return {"country": self.country, "area": code[place]}
