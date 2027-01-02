"""Warehouse locations (``WH-01 A-123``) and bins with a check letter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured import (
    AnalyzerPlugin,
    StructuredAnalyzer,
    StructuredAnalyzerBuilder,
    ValidationResult,
)

__all__ = ["BinAnalyzer", "plugin"]

LOCATION = (
    StructuredAnalyzerBuilder("warehouse_location", "Warehouse location")
    .strip()
    .uppercase()
    .remove(" -")
    .pattern(r"WH(?P<site>\d{2})(?P<aisle>[A-Z])(?P<rack>\d{3})")
    .search_by("aisle")
    .facet("site")
    .definition()
)


class BinAnalyzer(StructuredAnalyzer):
    """Bins such as ``4711-K``: a number, and the letter that checks it."""

    name: ClassVar[str] = "warehouse_bin"
    searchable: ClassVar[tuple[str, ...]] = ("number",)
    letters = "ABCDEFGHJKLMNPRSTUVWXYZ"

    def normalize(self, value: str) -> str:
        """Return ``4711K``."""
        return value.strip().upper().replace("-", "")

    def validate(self, value: str) -> ValidationResult:
        """Check the letter."""
        text = self.normalize(value)
        number, letter = text[:-1], text[-1:]
        if not (number.isascii() and number.isdigit()):
            return ValidationResult.invalid("format")
        if self.letters[int(number) % 23] != letter:
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the number alone."""
        return {"number": self.normalize(value)[:-1]}


plugin = AnalyzerPlugin(
    name="warehouse",
    version="1.0.0",
    analyzers=(LOCATION, BinAnalyzer),
)
