"""Bridge between data-source events and the indexing layer (DSM-7).

A source ``Change`` (``upsert``/``delete``, any id type) becomes an indexing
``Change`` (``update``/``delete``, string id) after the dataset mapping has
renamed and coerced the fields. The coercions are the ones of
``schema_contract.FieldSpec``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from whoosh_modern.analysis.structured.registry import get_registry
from whoosh_modern.data_sources.changes import Change as SourceChange
from whoosh_modern.datasets.mapping import FieldMapping, MappingSpec, compose_id
from whoosh_modern.indexing.changes import Change as IndexChange
from whoosh_modern.schema_contract import FieldSpec
from whoosh_modern.sync.jobs import MAX_ERROR_SAMPLES

__all__ = ["DocumentMapper", "RowRejectedError", "to_index_change"]

_NO_INDEX_ROLES = ("exclude", "vector")


class RowRejectedError(ValueError):
    """A row cannot be indexed (bad value under a ``raise``/``skip_document`` policy)."""


class DocumentMapper:
    """Apply a :class:`MappingSpec` to source rows.

    Args:
        mapping: The dataset mapping.
        id_field: Target field that identifies a document.

    Attributes:
        unreadable: Values left out so far (``on_error="null"``).
        samples: The first of them, as messages.
    """

    def __init__(self, mapping: MappingSpec, id_field: str) -> None:
        self._id_field = id_field
        self.unreadable = 0
        self.samples: list[str] = []
        self._items: list[tuple[FieldMapping, FieldSpec]] = []
        for fm in mapping.fields:
            if fm.role in _NO_INDEX_ROLES:
                continue
            spec = fm.field_spec()
            if spec is not None:
                self._items.append((fm, spec))
        self._extractors = {
            fm.target: get_registry().create(fm.analyzer, fm.analyzer_options)
            for fm, _ in self._items
            if fm.component and fm.analyzer
        }
        self._id_items = [(fm, spec) for fm, spec in self._items if fm.target == id_field]

    def _convert(self, fm: FieldMapping, spec: FieldSpec, value: Any) -> tuple[bool, Any]:
        """Return ``(keep, value)`` applying the field policy; raise on reject."""
        try:
            return True, spec.convert(value)
        except (ValueError, TypeError) as exc:
            if fm.on_error == "default":
                return True, fm.default
            if fm.on_error == "null":
                self.unreadable += 1
                if len(self.samples) < MAX_ERROR_SAMPLES:
                    self.samples.append(f"field {fm.source!r}: value left out ({exc})")
                return False, None
            raise RowRejectedError(f"field {fm.source!r}: cannot convert value ({exc})") from None

    def map_document(self, row: Mapping[str, Any]) -> dict[str, Any]:
        """Return the index document for ``row``.

        Raises:
            RowRejectedError: If a required field is missing or a value is rejected
                by a ``raise`` / ``skip_document`` policy.
        """
        doc: dict[str, Any] = {}
        for fm, spec in self._items:
            value = self._composed(fm, row) if fm.parts else row.get(fm.source)
            if value is None:
                if fm.required:
                    raise RowRejectedError(f"missing required field {fm.source!r}")
                continue
            if fm.role == "id" and fm.convert is None:
                value = str(value)  # an ID field indexes text, never an int
            if fm.component:
                value = self._extractors[fm.target].extract(str(value)).get(fm.component)
                if value is None:  # not a valid identifier: it has no such part
                    continue
                if isinstance(value, list | tuple):
                    value = ",".join(map(str, value))
                value = str(value)
            keep, converted = self._convert(fm, spec, value)
            if keep and converted is not None:
                doc[fm.target] = converted
        if self._id_field not in doc:
            raise RowRejectedError(f"document has no value for id field {self._id_field!r}")
        return doc

    @staticmethod
    def _composed(fm: FieldMapping, row: Mapping[str, Any]) -> str:
        """Return the identifier made of the parts of ``fm``."""
        values = [row.get(part) for part in fm.parts]
        for part, value in zip(fm.parts, values, strict=True):
            if value is None or value == "":
                raise RowRejectedError(f"field {part!r} is empty: it is part of the identifier")
        return compose_id(values)

    def map_id(self, doc_id: Any) -> str:
        """Return the index id for a source identifier (converted, as a string).

        A tuple or a list holds the parts of a composed identifier, in order.
        """
        if isinstance(doc_id, tuple | list):
            return compose_id(doc_id)
        value = doc_id
        for _fm, spec in self._id_items:
            try:
                value = spec.convert(doc_id)
            except (ValueError, TypeError):
                value = doc_id
            break
        return str(value)


def to_index_change(change: SourceChange, mapper: DocumentMapper) -> IndexChange:
    """Convert a source change into an indexing change.

    Args:
        change: The source event.
        mapper: Applies the dataset mapping.

    Returns:
        ``update`` with the mapped document, or ``delete`` with a string id.

    Raises:
        RowRejectedError: If an upsert document cannot be mapped.
    """
    if change.kind == "delete":
        return IndexChange(op="delete", doc_id=mapper.map_id(change.doc_id))
    assert change.document is not None  # guaranteed by SourceChange
    return IndexChange(op="update", doc=mapper.map_document(change.document))
