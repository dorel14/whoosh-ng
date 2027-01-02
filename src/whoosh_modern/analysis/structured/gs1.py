"""Logistics codes: pallets (SSCC) and GS1-128 barcodes.

GS1-128, formerly EAN-128, is not one identifier but several in a row, each
announced by an Application Identifier: ``(01)`` a product, ``(10)`` a lot,
``(17)`` an expiration date. The same content comes in two writings:

- for people, with parentheses: ``(01)03017620422003(10)LOT26A``;
- as read by a scanner: ``]C1010301762042200310LOT26A``, where a group separator
  (``GS``, character 29) ends a value of variable length when another follows.

Barcode pictures are not decoded here, only their content.
"""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import gs1_check_digit, is_digits
from whoosh_modern.analysis.structured.gs1_ai import (
    ApplicationIdentifier,
    ApplicationIdentifiers,
    Part,
)
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

__all__ = ["GS1Analyzer", "GS1Element", "SSCCAnalyzer", "parse_gs1"]

GS = "\x1d"
#: How text files and scanners write the separator when they cannot hold character 29.
_SEPARATORS = re.compile(r"<GS>|\{GS\}|\[GS\]|<FNC1>|\[FNC1\]|\u241d", re.IGNORECASE)
_SYMBOLOGY = re.compile(r"\][A-Za-z]\d")
_OPENING = re.compile(r"\((\d{2,4})\)")
_CHARSETS = {
    "N": re.compile(r"[0-9]*\Z"),
    "X": re.compile(r"[!-\"%-/0-9:-?A-Z_a-z]*\Z"),
    "Y": re.compile(r"[#\-/0-9A-Z]*\Z"),
    "Z": re.compile(r"[0-9A-Za-z_\-=]*\Z"),
}


@dataclass(frozen=True)
class GS1Element:
    """One value of a GS1 barcode.

    Attributes:
        ai: The Application Identifier, with its digit of decimals (``3102``).
        name: Its name (``net_weight_kg``), ``unknown`` if it is not known.
        value: The value as it is encoded.
        error: Why the value is wrong, as a code, or nothing.
        data: What the value means: a date as ``2026-12-31``, a measure or an
            amount with its decimal point, else the value itself.
    """

    ai: str
    name: str
    value: str
    error: str = ""
    data: str = ""

    def __repr__(self) -> str:
        return f"GS1Element(({self.ai}) {self.name}, {self.error or 'valid'})"


@lru_cache(maxsize=8)
def _identifiers(extra: tuple[str, ...]) -> ApplicationIdentifiers:
    return ApplicationIdentifiers(extra)


def _read_date(text: str, year: int) -> str | None:
    """Return ``YYMMDD`` as an ISO date; day ``00`` is the last of the month.

    The century is the one that puts the year within 50 years of ``year``.
    """
    short, month, day = int(text[:2]), int(text[2:4]), int(text[4:])
    full = year // 100 * 100 + short
    if short - year % 100 >= 51:
        full -= 100
    elif short - year % 100 <= -50:
        full += 100
    try:
        return date(full, month, day or monthrange(full, month)[1]).isoformat()
    except (ValueError, KeyError):  # no such month or day
        return None


def _check(part: Part, text: str) -> str:
    """Return what is wrong with one piece of a value."""
    if not _CHARSETS[part.charset].match(text):
        return "characters"
    if len(text) > part.length or (len(text) < part.length and not part.variable) or not text:
        return "length"
    if part.rule == "c" and gs1_check_digit(text[:-1]) != int(text[-1]):
        return "check_digit"
    return ""


def _element(known: ApplicationIdentifier, ai: str, value: str, year: int) -> GS1Element:
    """Check one value and say what it means."""
    rest, error, data = value, "", value
    for part in known.parts:
        if part.optional and not rest:
            break
        piece, rest = rest[: part.length], rest[part.length :]
        error = error or _check(part, piece)
        if part.rule == "d" and not error:
            found = _read_date(piece, year)
            if found is None:
                error = "date"
            elif len(known.parts) == 1:
                data = found
    if rest or not value:
        error = error or "length"
    if known.decimals and not error:
        places = int(ai[-1])
        digits = value[3:] if len(known.parts) == 2 else value  # after the currency
        digits = digits.zfill(places + 1)
        data = f"{int(digits[: len(digits) - places])}"
        data += f".{digits[len(digits) - places :]}" if places else ""
    return GS1Element(ai, known.name, value, error, value if error else data)


def parse_gs1(text: str, *, extra: Iterable[str] = (), year: int | None = None) -> list[GS1Element]:
    """Split the content of a GS1 barcode into its values.

    Both writings are accepted (see the module). What cannot be read is kept
    as an element with an ``error``; the original text is never corrected.

    Args:
        text: The decoded content.
        extra: More Application Identifiers (see
            :class:`~whoosh_modern.analysis.structured.gs1_ai.ApplicationIdentifiers`).
        year: Year from which the century of dates is found; this year if
            omitted.

    Returns:
        The elements, in order; empty for an empty text.
    """
    known = _identifiers(tuple(extra))
    now = year if year is not None else datetime.now(UTC).year
    content = text.strip(" \t\r\n")
    if _OPENING.match(content):
        return _parse_readable(content, known, now)
    content = _SYMBOLOGY.sub("", content, count=1) if content.startswith("]") else content
    content = _SEPARATORS.sub(GS, content).strip(GS)
    found = []
    while content:
        match = known.find(content)
        if match is None:  # the code is not known, so neither is the length: go to the next GS
            value, _, content = content.partition(GS)
            found.append(GS1Element(value[:2], "unknown", value[2:], "unknown_ai", value[2:]))
            continue
        identifier, size = match
        ai, content = content[:size], content[size:]
        if identifier.predefined:
            value, content = content[: identifier.max_length], content[identifier.max_length :]
            if GS in value:  # too short: do not eat the next value
                value, _, rest = (value + content).partition(GS)
                content = rest
            content = content.removeprefix(GS)
        else:
            value, _, content = content.partition(GS)
        found.append(_element(identifier, ai, value, now))
    return found


def _parse_readable(text: str, known: ApplicationIdentifiers, year: int) -> list[GS1Element]:
    """Read the writing with parentheses."""
    marks = []
    for match in _OPENING.finditer(text):
        found = known.find(match[1])
        exact = found is not None and found[1] == len(match[1])
        # A value may hold parentheses: only a known code starts a new one.
        if exact or not marks:
            marks.append((match, found[0] if exact and found else None))
    elements = []
    for position, (match, identifier) in enumerate(marks):
        end = marks[position + 1][0].start() if position + 1 < len(marks) else len(text)
        value = text[match.end() : end].strip(" \t\r\n")
        if identifier is None:
            elements.append(GS1Element(match[1], "unknown", value, "unknown_ai", value))
        else:
            elements.append(_element(identifier, match[1], value, year))
    return elements


class GS1Analyzer(StructuredAnalyzer):
    """Content of GS1-128, GS1 DataMatrix and GS1 QR barcodes.

    The canonical form is the writing with parentheses. Every element is found
    with its code, ``(10)LOT26A``; those of ``components`` are found by their
    value alone too, products with 8, 12, 13 or 14 digits. A query with
    several elements asks for all of them, whatever their order.

    Components: the elements by name (``gtin``, ``lot``, ``serial``,
    ``expiration_date``...), a list when a name comes twice, with dates as
    ``2026-12-31`` and measures with their decimal point.

    Args:
        extra: More Application Identifiers, such as
            ``"91 N..10 pallet_position"``.
        components: Names of the elements found by their value alone.
    """

    name: ClassVar[str] = "gs1"
    searchable: ClassVar[tuple[str, ...]] = (
        "sscc",
        "gtin",
        "content_gtin",
        "lot",
        "serial",
        "order_number",
        "customer_part_number",
        "additional_id",
        "consignment",
        "shipment",
        "expiration_date",
        "best_before_date",
    )

    def __init__(
        self, *, extra: Iterable[str] = (), components: Iterable[str] | None = None
    ) -> None:
        super().__init__(components=components)
        self.extra = tuple(extra)
        _identifiers(self.extra)  # refuse a wrong line now

    def _parse(self, value: str) -> list[GS1Element]:
        return parse_gs1(value, extra=self.extra)

    def normalize(self, value: str) -> str:
        """Return the elements with parentheses, in their order."""
        elements = self._parse(value)
        if not elements or elements[0].error == "unknown_ai":
            return value.strip()
        return "".join(f"({e.ai}){e.value}" for e in elements)

    def validate(self, value: str) -> ValidationResult:
        """Check every element; errors are ``code:AI``, such as ``check_digit:01``."""
        elements = self._parse(value)
        if not elements:
            return ValidationResult.invalid("format")
        errors = tuple(f"{e.error}:{e.ai}" for e in elements if e.error)
        if not errors:
            return ValidationResult.ok()
        if all(e.error for e in elements):
            return ValidationResult(ValidationStatus.INVALID, errors)
        return ValidationResult(ValidationStatus.PARTIAL, warnings=errors)

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the valid elements by name."""
        found: dict[str, Any] = {}
        for element in self._parse(value):
            if element.error:
                continue
            known = found.get(element.name)
            if known is None:
                found[element.name] = element.data
            else:
                found[element.name] = [
                    *(known if isinstance(known, list) else [known]),
                    element.data,
                ]
        return found

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Index each element with its code, and products with fewer digits."""
        terms = []
        for element in self._parse(result.raw):
            if element.error == "unknown_ai" and not element.value:
                continue
            terms.append(f"({element.ai}){element.value}")
            if element.name in ("gtin", "content_gtin") and element.name in self.components:
                terms += [
                    element.value[14 - size :]
                    for size in (13, 12, 8)
                    if element.value.startswith("0" * (14 - size))
                ]
        return terms

    def query_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Look for each element; a text that is not clearly GS1 is looked up as is.

        ``10ABC`` reads as the lot ``ABC``, and is more likely a reference.
        """
        text = result.raw.strip()
        clear = text.startswith(("(", "]")) or GS in text or _SEPARATORS.search(text)
        if not clear or result.validation.status is ValidationStatus.INVALID:
            return (text,)
        return [f"({e.ai}){e.value}" for e in self._parse(text)]


class SSCCAnalyzer(StructuredAnalyzer):
    """Serial Shipping Container Codes: the 18 digits of a pallet or a parcel.

    Spaces are removed, zeros are kept. The code is also accepted with its
    Application Identifier, ``(00)`` or ``00``, as labels print it.

    Components: ``extension_digit``, ``check_digit`` and, when
    ``company_prefix_length`` is given, ``company_prefix`` and
    ``serial_reference``: nothing in the code tells where one ends.

    Args:
        company_prefix_length: Digits of the GS1 company prefix, from 4 to 12.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "sscc"

    def __init__(
        self, *, company_prefix_length: int | None = None, components: Iterable[str] | None = None
    ) -> None:
        super().__init__(components=components)
        if company_prefix_length is not None and not 4 <= company_prefix_length <= 12:
            raise ValueError("company_prefix_length must be from 4 to 12")
        self.company_prefix_length = company_prefix_length

    @staticmethod
    def _digits(value: str) -> str:
        digits = re.sub(r"[\s.-]", "", value).replace("(00)", "00", 1)
        return digits[2:] if len(digits) == 20 and digits.startswith("00") else digits

    def normalize(self, value: str) -> str:
        """Return the 18 digits."""
        digits = self._digits(value)
        return digits if is_digits(digits) and len(digits) == 18 else value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the length and the check digit."""
        digits = self._digits(value)
        if not is_digits(digits):
            return ValidationResult.invalid("characters")
        if len(digits) != 18:
            return ValidationResult.invalid("length")
        if gs1_check_digit(digits[:-1]) != int(digits[-1]):
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the components that can be told apart."""
        digits = self._digits(value)
        if not is_digits(digits) or len(digits) != 18:
            return {}
        found = {"extension_digit": digits[0], "check_digit": digits[-1]}
        if self.company_prefix_length is not None:
            end = 1 + self.company_prefix_length
            found["company_prefix"] = digits[1:end]
            found["serial_reference"] = digits[end:-1]
        return found
