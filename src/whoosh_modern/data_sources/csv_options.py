"""Options of the CSV data source.

:class:`CSVOptions` groups the parsing and quality options of
:class:`~whoosh_modern.data_sources.fast_csv.FastCSVSource`: header, quoting,
null markers, date format and what to do with invalid lines. The defaults
reproduce the historical behaviour of the source.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from typing import Any, Literal

from whoosh_modern.data_sources.errors import ConnectorConfigError

__all__ = ["CSVOptions", "OnBadLine"]

OnBadLine = Literal["lenient", "error", "skip", "report"]
_BAD_LINE_MODES = ("lenient", "error", "skip", "report")


@dataclass(frozen=True)
class CSVOptions:
    """Parsing and quality options of a CSV source.

    Attributes:
        has_header: Whether the first row holds column names. When false,
            columns are named ``column_1``, ``column_2``...
        quotechar: Quote character (one character).
        escapechar: Escape character, or ``None`` for none.
        null_values: Strings read as ``None`` (for example ``("", "NULL")``).
            Empty by default: an empty cell stays an empty string.
        date_format: ``strptime`` format of date and datetime cells, or
            ``None`` for ISO 8601. Used when ``infer_types`` is true and by
            incremental comparisons.
        on_bad_line: What to do with a row whose number of fields differs
            from the header, that cannot be parsed, or whose value does not
            match its column type. ``"lenient"`` (default, the historical
            behaviour) keeps rows with the wrong width: missing cells are
            absent and extra cells become ``extra_1``, ``extra_2``... fields.
            It counts them in the bad-line report; ``"error"`` raises; ``"skip"`` drops the row;
            ``"report"`` drops it and records it. Prefer ``"report"`` or
            ``"error"`` for new pipelines.
        on_bad_value: What to do with a value that does not match the type of
            its column (``infer_types``). ``"reject"`` (default) treats the
            row as a bad line, never kept; ``"keep"`` leaves the value as
            text and keeps the row: the reader of the documents decides.
        decimal_separator: Decimal mark of numbers: ``"."`` (default),
            ``","`` (``"3,14"`` is 3.14) or ``"auto"``, which reads ``","``
            when the delimiter is ``";"`` and ``"."`` otherwise. With ``","``
            a cell containing a dot is not a number.
        infer_types: Detect bool, int, float, date and datetime columns and
            convert their values. Off by default: every value stays a string.
        type_tolerance: Share of the sampled values of a column that may not
            match its type, from 0 (default: one odd value makes the column
            text) to below 1. Meant for ``on_bad_value="keep"``.
        discovery_sample_size: Rows sampled to discover the schema and the
            column types; ``None`` uses the source's ``sample_size``.
    """

    has_header: bool = True
    quotechar: str = '"'
    escapechar: str | None = None
    null_values: tuple[str, ...] = ()
    date_format: str | None = None
    on_bad_line: OnBadLine = "lenient"
    on_bad_value: Literal["reject", "keep"] = "reject"
    decimal_separator: str = "."
    infer_types: bool = False
    type_tolerance: float = 0.0
    discovery_sample_size: int | None = None

    def __post_init__(self) -> None:
        if len(self.quotechar) != 1:
            raise ConnectorConfigError(
                "quotechar must be a single character", source="csv", field="quotechar"
            )
        if self.escapechar is not None and len(self.escapechar) != 1:
            raise ConnectorConfigError(
                "escapechar must be a single character", source="csv", field="escapechar"
            )
        if self.on_bad_line not in _BAD_LINE_MODES:
            raise ConnectorConfigError(
                f"on_bad_line must be one of {_BAD_LINE_MODES}, got {self.on_bad_line!r}",
                source="csv",
                field="on_bad_line",
            )
        if not 0.0 <= self.type_tolerance < 1.0:
            raise ConnectorConfigError(
                f"type_tolerance must be from 0 to below 1, got {self.type_tolerance!r}",
                source="csv",
                field="type_tolerance",
            )
        if self.on_bad_value not in ("reject", "keep"):
            raise ConnectorConfigError(
                f"on_bad_value must be 'reject' or 'keep', got {self.on_bad_value!r}",
                source="csv",
                field="on_bad_value",
            )
        if self.decimal_separator not in (".", ",", "auto"):
            raise ConnectorConfigError(
                f"decimal_separator must be '.', ',' or 'auto', got {self.decimal_separator!r}",
                source="csv",
                field="decimal_separator",
            )
        if self.discovery_sample_size is not None and self.discovery_sample_size < 1:
            raise ConnectorConfigError(
                "discovery_sample_size must be at least 1",
                source="csv",
                field="discovery_sample_size",
            )
        # A bare string would be iterated character by character.
        if isinstance(self.null_values, str):
            object.__setattr__(self, "null_values", (self.null_values,))
        else:
            object.__setattr__(self, "null_values", tuple(self.null_values))

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | Iterable[tuple[str, Any]]) -> CSVOptions:
        """Build options from a mapping, ignoring keys that are not options.

        Args:
            data: For example ``DataSourceConfig.options``.

        Returns:
            The options; missing keys keep their defaults.

        Raises:
            ConnectorConfigError: If a value is invalid.
        """
        values = dict(data)
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in values.items() if k in known and v is not None})
