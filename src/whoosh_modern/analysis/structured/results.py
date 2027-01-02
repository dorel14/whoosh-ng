"""What a structured analyzer says about one value."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

__all__ = ["AnalysisResult", "ValidationResult", "ValidationStatus"]


class ValidationStatus(StrEnum):
    """Outcome of a validation."""

    VALID = "valid"
    INVALID = "invalid"
    PARTIAL = "partial"
    """Usable, but something is missing (a URL without scheme)."""
    UNKNOWN = "unknown"
    """It cannot be decided (a national phone number without its country)."""
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class ValidationResult:
    """Whether a value has the form and the check digit of its type.

    It never says that the identifier is in use. ``errors`` and ``warnings``
    are codes for programs (``"check_digit"``), and never hold the value.

    Attributes:
        status: The outcome.
        errors: What makes the value invalid.
        warnings: What is odd but accepted.
    """

    status: ValidationStatus
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether the status is ``VALID``."""
        return self.status is ValidationStatus.VALID

    @classmethod
    def ok(cls, *warnings: str) -> ValidationResult:
        """Return a valid result."""
        return cls(ValidationStatus.VALID, warnings=warnings)

    @classmethod
    def invalid(cls, *errors: str) -> ValidationResult:
        """Return an invalid result."""
        return cls(ValidationStatus.INVALID, errors=errors)


@dataclass(frozen=True)
class AnalysisResult:
    """One value, analyzed.

    Attributes:
        raw: The value as it was given, always unchanged.
        normalized: The canonical form, the raw value when it has none.
        components: The parts of the identifier, by name.
        validation: Whether the value is well formed.
        identifier_type: Name of the analyzer.
    """

    raw: str
    normalized: str
    validation: ValidationResult
    identifier_type: str
    components: Mapping[str, Any] = field(default_factory=dict)

    def __repr__(self) -> str:
        """Leave the value out: results end up in logs, values may be private."""
        return f"AnalysisResult({self.identifier_type}, {self.validation.status})"
