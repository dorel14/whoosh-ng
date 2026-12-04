"""Tests for :class:`whoosh_modern.indexing.compiler.BatchAnalyzer`."""

from __future__ import annotations

from typing import Any

from whoosh_modern.indexing.compiler import BatchAnalyzer


class _RecordingWriter:
    """Writer stub that records every added document."""

    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    def add_document(self, **fields: Any) -> None:
        self.docs.append(fields)


def test_documents_with_colliding_string_values_stay_distinct() -> None:
    """Two documents whose joined values match must both be indexed as-is."""
    writer = _RecordingWriter()
    analyzer = BatchAnalyzer(writer, schema_fields={"a", "b"})
    docs = [{"a": "x|y", "b": "z"}, {"a": "x", "b": "y|z"}]

    analyzer.process_batch(docs)

    assert writer.docs == docs


def test_int_and_str_values_stay_distinct() -> None:
    """``1`` and ``"1"`` must not be merged into the same document."""
    writer = _RecordingWriter()
    analyzer = BatchAnalyzer(writer, schema_fields={"id"})

    analyzer.process_batch([{"id": 1}, {"id": "1"}])

    assert writer.docs == [{"id": 1}, {"id": "1"}]


def test_filters_to_schema_fields() -> None:
    """Fields outside the schema are dropped."""
    writer = _RecordingWriter()
    analyzer = BatchAnalyzer(writer, schema_fields={"title"})

    analyzer.process_batch([{"title": "t", "extra": "e"}])

    assert writer.docs == [{"title": "t"}]


def test_keeps_all_fields_without_schema() -> None:
    """With no schema fields every field is kept."""
    writer = _RecordingWriter()
    analyzer = BatchAnalyzer(writer)

    analyzer.process_batch([{"title": "t", "extra": "e"}])

    assert writer.docs == [{"title": "t", "extra": "e"}]


def test_counts_processed_documents() -> None:
    """``processed`` and ``flush`` report the total, ``cache_hits`` stays 0."""
    analyzer = BatchAnalyzer(_RecordingWriter(), cache_size=5)

    assert analyzer.process_batch([]) == 0
    assert analyzer.process_batch([{"a": 1}, {"a": 1}]) == 2
    assert analyzer.processed == 2
    assert analyzer.flush() == 2
    assert analyzer.cache_hits == 0
