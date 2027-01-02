"""Books, periodicals, recordings, vehicles and product references."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import gs1_check_digit
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

__all__ = ["ISBNAnalyzer", "ISRCAnalyzer", "ISSNAnalyzer", "SKUAnalyzer", "VINAnalyzer"]


def _compact(value: str) -> str:
    return re.sub(r"[\s\u2010-\u2013-]", "", value).upper()


def _mod11(digits: str) -> str:
    """Return the check character of an ISBN-10 or of an ISSN."""
    total = sum(int(d) * w for d, w in zip(digits, range(len(digits) + 1, 1, -1), strict=True))
    return "0123456789X"[-total % 11]


class ISBNAnalyzer(StructuredAnalyzer):
    """ISBN of books, of 10 or 13 characters; both find the same book.

    The canonical form has 13 digits.

    Components: ``isbn10`` for the numbers that have one.
    """

    name: ClassVar[str] = "isbn"
    searchable: ClassVar[tuple[str, ...]] = ("isbn10",)
    _TEN = re.compile(r"\d{9}[\dX]\Z", re.ASCII)
    _THIRTEEN = re.compile(r"97[89]\d{10}\Z", re.ASCII)

    @staticmethod
    def _text(value: str) -> str:
        return re.sub(r"\AISBN(?:1[03])?:?(?=.)", "", _compact(value))

    def normalize(self, value: str) -> str:
        """Return the 13 digits."""
        text = self._text(value)
        if self._TEN.match(text) and _mod11(text[:9]) == text[9]:
            return f"978{text[:9]}{gs1_check_digit(f'978{text[:9]}')}"
        return text

    def validate(self, value: str) -> ValidationResult:
        """Check the form and the check digit."""
        text = self._text(value)
        if self._TEN.match(text):
            right = _mod11(text[:9]) == text[9]
        elif self._THIRTEEN.match(text):
            right = gs1_check_digit(text[:12]) == int(text[12])
        else:
            return ValidationResult.invalid("format")
        return ValidationResult.ok() if right else ValidationResult.invalid("check_digit")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the form of 10 characters."""
        if not self.validate(value).valid:
            return {}
        text = self.normalize(value)
        return {"isbn10": text[3:12] + _mod11(text[3:12])} if text.startswith("978") else {}


class ISSNAnalyzer(StructuredAnalyzer):
    """ISSN of periodicals: ``0378-5955``, found without its hyphen too."""

    name: ClassVar[str] = "issn"
    _FORM = re.compile(r"\d{7}[\dX]\Z", re.ASCII)

    @staticmethod
    def _text(value: str) -> str:
        return _compact(value).removeprefix("ISSN").lstrip(":")

    def normalize(self, value: str) -> str:
        """Return the number with its hyphen."""
        text = self._text(value)
        return f"{text[:4]}-{text[4:]}" if self._FORM.match(text) else value.strip()

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Index the number without its hyphen too."""
        return (result.normalized.replace("-", ""),)

    def validate(self, value: str) -> ValidationResult:
        """Check the form and the check character."""
        text = self._text(value)
        if not self._FORM.match(text):
            return ValidationResult.invalid("format")
        if _mod11(text[:7]) != text[7]:
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()


class ISRCAnalyzer(StructuredAnalyzer):
    """ISRC of recordings: ``FR-Z03-98-00212``.

    Components: ``country``, ``registrant``, ``year`` (two digits),
    ``designation``.
    """

    name: ClassVar[str] = "isrc"
    facet: ClassVar[str] = "country"
    _FORM = re.compile(r"([A-Z]{2})([0-9A-Z]{3})(\d{2})(\d{5})\Z", re.ASCII)

    def normalize(self, value: str) -> str:
        """Return the twelve characters."""
        return _compact(value).removeprefix("ISRC").lstrip(":")

    def validate(self, value: str) -> ValidationResult:
        """Check the form; there is no check digit."""
        if self._FORM.match(self.normalize(value)):
            return ValidationResult.ok()
        return ValidationResult.invalid("format")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the parts of the code."""
        match = self._FORM.match(self.normalize(value))
        names = ("country", "registrant", "year", "designation")
        return dict(zip(names, match.groups(), strict=True)) if match else {}


class VINAnalyzer(StructuredAnalyzer):
    """Vehicle identification numbers, found by their last eight characters too.

    The check digit is compulsory in North America only: a number of another
    region that does not follow it is valid, with the warning ``check_digit``.

    Components: ``wmi`` (manufacturer), ``vds`` (type), ``vis`` (vehicle).
    """

    name: ClassVar[str] = "vin"
    searchable: ClassVar[tuple[str, ...]] = ("vis",)
    facet: ClassVar[str] = "wmi"
    _FORM = re.compile(r"[0-9A-HJ-NPR-Z]{17}\Z", re.ASCII)
    _VALUES: ClassVar[dict[str, int]] = {
        **{str(n): n for n in range(10)},
        **dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", map(int, "12345678123457923456789"), strict=True)),
    }
    _WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)

    def normalize(self, value: str) -> str:
        """Return the 17 characters, in capitals."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the characters, and the check digit where it is compulsory."""
        text = _compact(value)
        if len(text) != 17:
            return ValidationResult.invalid("length")
        if not self._FORM.match(text):
            return ValidationResult.invalid("characters")
        total = sum(self._VALUES[c] * w for c, w in zip(text, self._WEIGHTS, strict=True))
        if "0123456789X"[total % 11] == text[8]:
            return ValidationResult.ok()
        if text[0] in "12345":
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok("check_digit")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the three sections."""
        text = _compact(value)
        if not self._FORM.match(text):
            return {}
        return {"wmi": text[:3], "vds": text[3:9], "vis": text[9:]}


class SKUAnalyzer(StructuredAnalyzer):
    """References of products, with or without their separators.

    ``VIS-M6/20`` is found by ``VISM620``, ``vis m6 20`` and by each of its
    parts. For a stricter form, describe yours with
    :class:`~whoosh_modern.analysis.structured.CustomAnalyzer`.

    Components: ``parts``, or the names given.

    Args:
        separators: Characters that may separate the parts.
        names: Names of the parts, in order.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "sku"
    searchable: ClassVar[tuple[str, ...]] = ("parts",)

    def __init__(
        self,
        *,
        separators: str = " -_/.",
        names: Iterable[str] = (),
        components: Iterable[str] | None = None,
    ) -> None:
        self.names = tuple(names)
        super().__init__(components=(self.names or None) if components is None else components)
        if not separators:
            raise ValueError("separators must not be empty")
        self.separators = separators

    def _parts(self, value: str) -> list[str]:
        for char in self.separators:
            value = value.replace(char, " ")
        return value.upper().split()

    def normalize(self, value: str) -> str:
        """Return the reference without separators, in capitals."""
        return "".join(self._parts(value)) or value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the number of parts when they have names; not applicable otherwise."""
        if not self.names:
            return ValidationResult(ValidationStatus.NOT_APPLICABLE)
        if len(self._parts(value)) != len(self.names):
            return ValidationResult.invalid("parts")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the parts."""
        parts = self._parts(value)
        if not self.names:
            return {"parts": parts} if len(parts) > 1 else {}
        return dict(zip(self.names, parts, strict=False))

    def query_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Look for the reference without its separators."""
        return (result.normalized,)
