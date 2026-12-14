"""Contract fields for :class:`~whoosh_modern.views.search.SearchView`.

A :class:`FieldSpec` declares the type a field must have in the index and how
to treat source values that do not fit it. A music catalogue, for example,
stores ``year`` as text with dirty values such as ``"invalid-year"``; with
``FieldSpec(NUMERIC(int), coerce="int", on_error="null", keep_raw="year_raw")``
the clean years become numbers (so range filters and sorting work), the
dirty ones are left out of ``year`` but kept in ``year_raw``, and the
:class:`QualityReport` counts and samples them.
"""

from __future__ import annotations

import datetime as _dt
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

__all__ = ["COERCIONS", "FieldSpec", "QualityReport"]

OnError = Literal["null", "default", "skip_document", "raise"]
_ON_ERROR = ("null", "default", "skip_document", "raise")
_TRUE = frozenset({"true", "1", "yes", "y", "on", "t"})
_FALSE = frozenset({"false", "0", "no", "n", "off", "f"})


def _text(value: Any) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError("empty value")
    return text


def _to_int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{value!r} is a boolean, not an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError(f"{value!r} is not a whole number")
    text = _text(value)
    try:
        return int(text)
    except ValueError:
        number = float(text)  # "2019.0" is accepted, "2019-05" raises
        if number.is_integer():
            return int(number)
        raise ValueError(f"{value!r} is not a whole number") from None


def _to_float(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{value!r} is a boolean, not a number")
    if isinstance(value, int | float):
        return float(value)
    return float(_text(value))


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    text = _text(value).lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise ValueError(f"{value!r} is not a boolean")


def _to_datetime(value: Any) -> _dt.datetime:
    if isinstance(value, _dt.datetime):
        result = value
    elif isinstance(value, _dt.date):
        return _dt.datetime(value.year, value.month, value.day)
    else:
        result = _dt.datetime.fromisoformat(_text(value).replace("Z", "+00:00"))
    # Whoosh DATETIME fields hold naive datetimes: convert to UTC first.
    if result.tzinfo is not None:
        result = result.astimezone(_dt.UTC).replace(tzinfo=None)
    return result


def _to_date(value: Any) -> _dt.date:
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    return _dt.date.fromisoformat(_text(value))


def _to_str(value: Any) -> str:
    return value if isinstance(value, str) else str(value)


#: Named coercions usable as ``FieldSpec(coerce=...)``. Each raises
#: ``ValueError`` (or ``TypeError``) for a value it cannot convert.
COERCIONS: dict[str, Callable[[Any], Any]] = {
    "int": _to_int,
    "float": _to_float,
    "bool": _to_bool,
    "date": _to_date,
    "datetime": _to_datetime,
    "str": _to_str,
}


@dataclass(frozen=True)
class FieldSpec:
    """Declared type of a field and policy for values that do not fit.

    Attributes:
        field: The Whoosh field: an instance, a ``FieldType`` subclass or an
            alias such as ``"keyword"`` (as accepted by ``SearchView(fields=)``).
        coerce: A name from :data:`COERCIONS` or a callable applied to the raw
            value before the field's own conversion. None keeps the default
            conversion for the field type.
        on_error: What to do when the value cannot be converted: ``"null"``
            leaves the field out of the document (default), ``"default"``
            uses :attr:`default`, ``"skip_document"`` drops the document,
            ``"raise"`` stops indexing with a ``ValidationError``.
        default: Value used when ``on_error="default"``.
        keep_raw: Name of a stored-only field that receives the raw source
            value; it is added to the schema.
        required: In ``schema_mode="contract"``, the source must provide the
            field (checked before writing).
    """

    field: Any
    coerce: str | Callable[[Any], Any] | None = None
    on_error: OnError = "null"
    default: Any = None
    keep_raw: str | None = None
    required: bool = True

    def __post_init__(self) -> None:
        """Validate the options.

        Raises:
            ValueError: If ``coerce`` names no known coercion or ``on_error``
                is not one of the allowed values.
        """
        if isinstance(self.coerce, str) and self.coerce not in COERCIONS:
            raise ValueError(f"unknown coercion {self.coerce!r}; use one of {sorted(COERCIONS)}")
        if (
            self.coerce is not None
            and not isinstance(self.coerce, str)
            and not callable(self.coerce)
        ):
            raise ValueError("coerce must be a coercion name or a callable")
        if self.on_error not in _ON_ERROR:
            raise ValueError(f"on_error must be one of {_ON_ERROR}, got {self.on_error!r}")

    def convert(self, value: Any) -> Any:
        """Apply :attr:`coerce` to ``value`` (unchanged when there is none).

        Args:
            value: The raw source value.

        Returns:
            The converted value.
        """
        if self.coerce is None:
            return value
        function = COERCIONS[self.coerce] if isinstance(self.coerce, str) else self.coerce
        return function(value)


@dataclass
class QualityReport:
    """Values that could not be converted during the last indexing run.

    Attributes:
        sample_limit: Maximum number of rejected values kept per field.
        rejected: Number of rejected values per field.
        samples: Up to ``sample_limit`` distinct rejected values per field.
        skipped_documents: Documents dropped by ``on_error="skip_document"``.

    The methods are thread-safe. While an async run is in progress, read the
    report through :meth:`to_dict`, which takes a consistent snapshot, rather
    than through the attributes.
    """

    sample_limit: int = 20
    rejected: dict[str, int] = field(default_factory=dict)
    samples: dict[str, list[Any]] = field(default_factory=dict)
    skipped_documents: int = 0
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def record(self, field_name: str, value: Any) -> None:
        """Count a rejected value and keep it as a sample if there is room.

        Args:
            field_name: The field the value was meant for.
            value: The raw value.
        """
        with self._lock:
            self.rejected[field_name] = self.rejected.get(field_name, 0) + 1
            sample = self.samples.setdefault(field_name, [])
            if len(sample) < self.sample_limit and value not in sample:
                sample.append(value)

    def record_skip(self) -> None:
        """Count a document dropped by ``on_error="skip_document"``."""
        with self._lock:
            self.skipped_documents += 1

    @property
    def total_rejected(self) -> int:
        """int: Rejected values over all fields."""
        with self._lock:
            return sum(self.rejected.values())

    def reset(self) -> None:
        """Forget every recorded value."""
        with self._lock:
            self.rejected.clear()
            self.samples.clear()
            self.skipped_documents = 0

    def to_dict(self) -> dict[str, Any]:
        """Return the report as plain data (for logs or an API response)."""
        with self._lock:
            rejected = dict(self.rejected)
            samples = {name: list(values) for name, values in self.samples.items()}
            skipped = self.skipped_documents
        return {
            "rejected": rejected,
            "samples": samples,
            "skipped_documents": skipped,
            "total_rejected": sum(rejected.values()),
        }
