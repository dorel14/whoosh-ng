"""Sortable NUMERIC columns: float fields and explicit defaults."""

from __future__ import annotations

import math

from whoosh.fields import ID, NUMERIC, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Every


def _sorted_ids(schema: Schema, docs: list[dict[str, object]], field: str) -> list[str]:
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for doc in docs:
            writer.add_document(**doc)
    with ix.searcher() as searcher:
        return [hit["id"] for hit in searcher.search(Every(), sortedby=field, limit=None)]


def test_sortable_float_field_indexes_and_sorts() -> None:
    schema = Schema(id=ID(stored=True), rating=NUMERIC(float, sortable=True))
    docs = [{"id": "a", "rating": 4.5}, {"id": "b", "rating": -1.25}, {"id": "c"}]
    # Used to raise struct.error: the NaN default was packed as an unsigned int.
    assert _sorted_ids(schema, docs, "rating") == ["c", "b", "a"]


def test_missing_float_reads_back_as_nan() -> None:
    field = NUMERIC(float, sortable=True)
    assert math.isnan(field.from_column_value(field.column_type.default_value()))


def test_explicit_int_default_is_converted() -> None:
    schema = Schema(id=ID(stored=True), rank=NUMERIC(int, signed=True, sortable=True, default=-1))
    docs = [{"id": "a", "rank": 3}, {"id": "b", "rank": -5}, {"id": "c"}]
    # The document without a value sorts as -1, between -5 and 3.
    assert _sorted_ids(schema, docs, "rank") == ["b", "c", "a"]
    field = schema["rank"]
    assert field.from_column_value(field.column_type.default_value()) == -1


def test_int_without_default_keeps_the_max_marker() -> None:
    schema = Schema(id=ID(stored=True), n=NUMERIC(int, sortable=True))
    docs = [{"id": "a", "n": 3}, {"id": "b"}, {"id": "c", "n": 1}]
    assert _sorted_ids(schema, docs, "n") == ["c", "a", "b"]
