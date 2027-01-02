"""Phone numbers, read by the optional ``phonenumbers`` package."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

__all__ = ["PhoneNumberAnalyzer"]


class PhoneNumberAnalyzer(StructuredAnalyzer):
    """Phone numbers, in the E.164 form (``+33612345678``).

    ``06 12 34 56 78`` means nothing without its country: give ``region``, or
    only numbers that start with ``+`` are understood. The number as it is
    dialled inside its country is indexed too, so both forms find it.

    Components: ``country_code``, ``region``, ``national`` (as dialled in the
    country, digits alone) and ``extension``.

    Needs ``pip install "whoosh-ng[phone]"``.

    Args:
        region: ISO code of the country of national numbers (``FR``).
        components: Names of the components to index.

    Raises:
        ImportError: If ``phonenumbers`` is not installed.
        ValueError: If ``region`` is unknown.
    """

    name: ClassVar[str] = "phone"
    searchable: ClassVar[tuple[str, ...]] = ("national",)

    def __init__(
        self, *, region: str | None = None, components: Iterable[str] | None = None
    ) -> None:
        super().__init__(components=components)
        self.region = region.upper() if region else None
        if self.region is not None and self.region not in _library().SUPPORTED_REGIONS:
            raise ValueError("region must be the ISO code of a country, such as 'FR'")

    def _parse(self, value: str) -> Any:
        lib = _library()
        try:
            return lib.parse(value, self.region)
        except lib.NumberParseException:
            return None

    def normalize(self, value: str) -> str:
        """Return the E.164 form, without the extension."""
        number = self._parse(value)
        if number is None or not _library().is_possible_number(number):
            return value.strip()
        return str(_library().format_number(number, _library().PhoneNumberFormat.E164))

    def validate(self, value: str) -> ValidationResult:
        """Tell numbers of a known range from those that only have the right length."""
        number = self._parse(value)
        if number is None:
            has_digits = any(char.isdigit() for char in value)
            if self.region is None and has_digits and not value.strip().startswith("+"):
                return ValidationResult(ValidationStatus.UNKNOWN, warnings=("no_region",))
            return ValidationResult.invalid("format")
        if not _library().is_possible_number(number):
            return ValidationResult.invalid("length")
        if not _library().is_valid_number(number):
            return ValidationResult(ValidationStatus.PARTIAL, warnings=("unknown_range",))
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``country_code``, ``region``, ``national`` and ``extension``."""
        lib, number = _library(), self._parse(value)
        if number is None or not lib.is_possible_number(number):
            return {}
        bare = lib.PhoneNumber()
        bare.merge_from(number)
        bare.extension = None
        national = lib.format_number(bare, lib.PhoneNumberFormat.NATIONAL)
        found = {
            "country_code": str(number.country_code),
            "region": lib.region_code_for_number(number),
            "national": lib.normalize_digits_only(national),
            "extension": number.extension,
        }
        return {k: v for k, v in found.items() if v}

    def query_term(self, result: AnalysisResult) -> str:
        """Look for the E.164 form, or the digits of a number that is not complete."""
        if result.components:
            return result.normalized
        digits = "".join(char for char in result.raw if char.isdigit())
        return digits or result.normalized


def _library() -> Any:
    try:
        import phonenumbers
    except ImportError as exc:
        raise ImportError(
            'PhoneNumberAnalyzer needs phonenumbers: pip install "whoosh-ng[phone]"'
        ) from exc
    return phonenumbers
