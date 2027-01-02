"""Schema discovery report: per-field facts with their provenance.

A :class:`SchemaReport` describes what is known about a data set before it is
mapped to an index: normalized type, nullability, cardinality, examples,
identifier candidates and suggested roles. Every attribute that can come from
different places carries a :class:`Provenance`, so a caller can tell what the
source guarantees from what was only observed on a sample.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

__all__ = [
    "NORMALIZED_TYPES",
    "ROLES",
    "FieldReport",
    "Provenance",
    "SchemaReport",
]

NORMALIZED_TYPES: tuple[str, ...] = (
    "string",
    "int",
    "float",
    "bool",
    "date",
    "datetime",
    "json",
    "binary",
    "null",
    "mixed",
)
"""Closed vocabulary of normalized types."""

ROLES: tuple[str, ...] = ("id", "text", "numeric", "metadata", "date")
"""Closed vocabulary of candidate roles."""


class Provenance(StrEnum):
    """Where an attribute of a report comes from.

    Attributes:
        GUARANTEED: Declared by the source itself (for example SQL
            introspection: type, nullability, primary or unique key).
        ESTIMATED: Computed from the sampled rows; may change on the full data.
        INFERRED: Heuristic guess (for example a name ending with ``id``).
    """

    GUARANTEED = "guaranteed"
    ESTIMATED = "estimated"
    INFERRED = "inferred"


@dataclass(frozen=True)
class FieldReport:
    """Facts about one field.

    Attributes:
        name: Field name.
        source_type: Type declared by the source (``VARCHAR(50)``), or
            ``None`` when the source declares none.
        normalized_type: One of :data:`NORMALIZED_TYPES`.
        nullable: Whether the field accepts nulls.
        null_rate: Share of sampled rows where the field is null or missing.
        distinct_estimate: Number of distinct non-null values seen.
        distinct_bounded: ``True`` when tracking stopped at the cap, so
            ``distinct_estimate`` is a lower bound.
        examples: A few distinct non-null values as short strings (long
            values truncated, binary values redacted).
        roles: Candidate roles from :data:`ROLES`, most likely first.
        is_id_candidate: Whether the field can identify a row.
        suggested_type: Name of the suggested Whoosh field class.
        logical_type: Type of identifier the values are (``email``, ``gtin``,
            ``phone``...), a name of
            :mod:`whoosh_modern.analysis.structured`, or ``None``.
        logical_options: Options of this analyzer (``{"region": "FR"}``).
        logical_facet: Component of the identifier worth a facet, or ``None``.
        provenance: Attribute name -> :class:`Provenance` for
            ``source_type``, ``normalized_type``, ``nullable``, ``null_rate``,
            ``distinct_estimate``, ``examples``, ``roles``,
            ``is_id_candidate``, ``suggested_type`` and ``logical_type``.
    """

    name: str
    source_type: str | None
    normalized_type: str
    nullable: bool
    null_rate: float
    distinct_estimate: int
    distinct_bounded: bool = False
    examples: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    is_id_candidate: bool = False
    suggested_type: str = "STORED"
    provenance: dict[str, Provenance] = field(default_factory=dict)
    logical_type: str | None = None
    logical_options: dict[str, Any] = field(default_factory=dict)
    logical_facet: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the field."""
        return {
            "name": self.name,
            "source_type": self.source_type,
            "normalized_type": self.normalized_type,
            "nullable": self.nullable,
            "null_rate": self.null_rate,
            "distinct_estimate": self.distinct_estimate,
            "distinct_bounded": self.distinct_bounded,
            "examples": list(self.examples),
            "roles": list(self.roles),
            "is_id_candidate": self.is_id_candidate,
            "suggested_type": self.suggested_type,
            "provenance": {k: v.value for k, v in self.provenance.items()},
            "logical_type": self.logical_type,
            "logical_options": dict(self.logical_options),
            "logical_facet": self.logical_facet,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FieldReport:
        """Rebuild a field report from :meth:`to_dict` output.

        Args:
            data: Dictionary produced by :meth:`to_dict`.

        Returns:
            The field report.
        """
        return cls(
            name=data["name"],
            source_type=data.get("source_type"),
            normalized_type=data["normalized_type"],
            nullable=bool(data["nullable"]),
            null_rate=float(data["null_rate"]),
            distinct_estimate=int(data["distinct_estimate"]),
            distinct_bounded=bool(data.get("distinct_bounded", False)),
            examples=tuple(data.get("examples", ())),
            roles=tuple(data.get("roles", ())),
            is_id_candidate=bool(data.get("is_id_candidate", False)),
            suggested_type=data.get("suggested_type", "STORED"),
            provenance={k: Provenance(v) for k, v in data.get("provenance", {}).items()},
            logical_type=data.get("logical_type"),
            logical_options=dict(data.get("logical_options") or {}),
            logical_facet=data.get("logical_facet"),
        )


@dataclass(frozen=True)
class SchemaReport:
    """Discovery result for one source.

    Attributes:
        source: Source name (``"documents"`` for a plain iterable).
        fields: One report per field, in first-seen (or table) order.
        sample_size: Maximum number of rows the analysis was allowed to read.
        rows_seen: Rows actually read.
        fingerprint: Stable schema fingerprint of the suggested schema
            (see :func:`~whoosh_modern.schema_discovery.schema_fingerprint`).
        id_candidates: Identifier candidates, best first: guaranteed keys,
            then sampled-unique fields, then name-only guesses.
        key_candidates: Groups of fields that identify a row, best first: the
            keys the source declares, then the smallest groups found unique in
            the sample. A group of one field is an identifier on its own.
        declared_keys: How many of the first ``key_candidates`` are declared.
    """

    source: str
    fields: tuple[FieldReport, ...]
    sample_size: int
    rows_seen: int
    fingerprint: str
    id_candidates: tuple[str, ...] = ()
    key_candidates: tuple[tuple[str, ...], ...] = ()
    declared_keys: int = 0

    def is_declared_key(self, columns: Iterable[str]) -> bool:
        """Tell whether the source declares that ``columns`` identify a row."""
        wanted = set(columns)
        return any(set(key) == wanted for key in self.key_candidates[: self.declared_keys])

    def field(self, name: str) -> FieldReport:
        """Return the report of one field.

        Args:
            name: Field name.

        Returns:
            The field report.

        Raises:
            KeyError: If the field is unknown.
        """
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(name)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the report."""
        return {
            "source": self.source,
            "fields": [f.to_dict() for f in self.fields],
            "sample_size": self.sample_size,
            "rows_seen": self.rows_seen,
            "fingerprint": self.fingerprint,
            "id_candidates": list(self.id_candidates),
            "key_candidates": [list(key) for key in self.key_candidates],
            "declared_keys": self.declared_keys,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SchemaReport:
        """Rebuild a report from :meth:`to_dict` output.

        Args:
            data: Dictionary produced by :meth:`to_dict`.

        Returns:
            The report.
        """
        return cls(
            source=data["source"],
            fields=tuple(FieldReport.from_dict(f) for f in data["fields"]),
            sample_size=int(data["sample_size"]),
            rows_seen=int(data["rows_seen"]),
            fingerprint=data["fingerprint"],
            id_candidates=tuple(data.get("id_candidates", ())),
            key_candidates=tuple(tuple(key) for key in data.get("key_candidates", ())),
            declared_keys=int(data.get("declared_keys", 0)),
        )
