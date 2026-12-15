"""Tests for the contractual schema: overrides, coercion, fingerprint, drift."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import DATETIME, ID, NUMERIC, TEXT, Schema
from whoosh.query import NumericRange
from whoosh_modern import SearchApplication
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.exceptions import SchemaMismatchError
from whoosh_modern.middleware.storage import FileStorageProvider
from whoosh_modern.schema_discovery import (
    SchemaDiscovery,
    coerce_for_field,
    compare_schemas,
    schema_fingerprint,
)
from whoosh_modern.validation import ValidationError

ROWS = [
    {"id": "a", "title": "Song A", "genre": "Rock Pop", "year": "1999"},
    {"id": "b", "title": "Song B", "genre": "Jazz", "year": "2005"},
]


class _Source:
    def __init__(self, schema: Schema, docs: list[dict[str, Any]]) -> None:
        self._schema = schema
        self._docs = docs

    @property
    def name(self) -> str:
        return "fake"

    def discover_schema(self) -> Schema:
        return self._schema

    def iter_documents(self) -> Any:
        return iter(self._docs)

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield self._docs

    def health_check(self) -> bool:
        return True


def _build(path: Path, schema: Schema, docs: list[dict[str, Any]], **kw: Any) -> Any:
    return SearchApplication(
        source=_Source(schema, docs), storage=FileStorageProvider(str(path)), **kw
    ).build()


class TestOverrides:
    def test_overrides_win(self) -> None:
        schema = SchemaDiscovery.from_sample(
            ROWS, overrides={"genre": "text", "year": "numeric", "id": ID(stored=True)}
        )
        assert isinstance(schema["genre"], TEXT)
        assert isinstance(schema["year"], NUMERIC)
        assert isinstance(schema["id"], ID)

    def test_exclude(self) -> None:
        schema = SchemaDiscovery.from_sample(ROWS, exclude=["genre"])
        assert "genre" not in schema.names()
        assert "year" in schema.names()

    def test_unknown_override_lists_columns(self) -> None:
        with pytest.raises(ValueError, match="nope") as exc:
            SchemaDiscovery.from_sample(ROWS, overrides={"nope": "text"})
        assert "genre" in str(exc.value)

    def test_unknown_alias(self) -> None:
        with pytest.raises(ValueError, match="alias"):
            SchemaDiscovery.from_sample(ROWS, overrides={"genre": "bogus"})

    def test_from_result_set(self) -> None:
        schema = SchemaDiscovery.from_result_set(
            [("year", "VARCHAR"), ("g", "TEXT")], overrides={"year": "numeric"}, exclude=["g"]
        )
        assert isinstance(schema["year"], NUMERIC)
        assert "g" not in schema.names()

    def test_json_source_accepts_overrides(self, tmp_path: Path) -> None:
        path = tmp_path / "d.json"
        path.write_text(json.dumps(ROWS), encoding="utf-8")
        source = JSONSource(str(path), overrides={"year": "numeric"}, exclude=["genre"])
        schema = source.discover_schema()
        assert isinstance(schema["year"], NUMERIC)
        assert "genre" not in schema.names()


class TestCoercion:
    def test_numeric_and_datetime(self) -> None:
        assert coerce_for_field("1999", NUMERIC(stored=True)) == 1999
        assert coerce_for_field("2020-01-02T03:04:05", DATETIME()).year == 2020

    def test_dirty_value_raises(self) -> None:
        with pytest.raises(ValidationError):
            coerce_for_field("invalid-year", NUMERIC(stored=True), "year")

    def test_indexed_and_range_searchable(self, tmp_path: Path) -> None:
        schema = Schema(id=ID(stored=True), year=NUMERIC(stored=True))
        app = _build(tmp_path, schema, ROWS)
        with app.index.searcher() as searcher:
            hits = searcher.search(NumericRange("year", 2000, 2010))
            assert [h["id"] for h in hits] == ["b"]
            assert hits[0]["year"] == 2005

    def test_application_fields_alias_override(self, tmp_path: Path) -> None:
        schema = Schema(id=ID(stored=True), year=TEXT(stored=True))
        app = _build(tmp_path, schema, ROWS, fields={"year": "numeric"})
        with app.index.searcher() as searcher:
            assert len(searcher.search(NumericRange("year", 1990, 2000))) == 1


_SCHEMA_CODE = (
    "from whoosh.fields import Schema, TEXT, NUMERIC, ID;"
    "from whoosh_modern.schema_discovery import schema_fingerprint;"
    "print(schema_fingerprint(Schema(a=TEXT(stored=True), b=NUMERIC(stored=True),"
    " c=ID(unique=True))))"
)


class TestFingerprint:
    def test_order_independent(self) -> None:
        a = Schema(x=TEXT(stored=True), y=NUMERIC(stored=True))
        b = Schema(y=NUMERIC(stored=True), x=TEXT(stored=True))
        assert schema_fingerprint(a) == schema_fingerprint(b)

    def test_option_sensitive(self) -> None:
        assert schema_fingerprint(Schema(x=TEXT(stored=True))) != schema_fingerprint(
            Schema(x=TEXT(stored=False))
        )

    def test_stable_across_processes(self) -> None:
        results = set()
        for seed in ("1", "12345"):
            env = {**os.environ, "PYTHONHASHSEED": seed}
            out = subprocess.run(
                [sys.executable, "-c", _SCHEMA_CODE],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            results.add(out.stdout.strip())
        local = schema_fingerprint(
            Schema(a=TEXT(stored=True), b=NUMERIC(stored=True), c=ID(unique=True))
        )
        assert results == {local}

    def test_compare_schemas(self) -> None:
        old = Schema(a=TEXT(stored=True), b=NUMERIC(stored=True), gone=ID())
        new = Schema(a=TEXT(stored=True), b=TEXT(stored=True), fresh=ID())
        diff = compare_schemas(old, new)
        assert diff.added == ("fresh",)
        assert diff.removed == ("gone",)
        assert list(diff.changed) == ["b"]
        assert "b" in diff.summary()
        assert not compare_schemas(old, old)


class TestSchemaMismatch:
    def test_same_schema_reuses(self, tmp_path: Path) -> None:
        schema = Schema(id=ID(stored=True), year=NUMERIC(stored=True))
        _build(tmp_path, schema, ROWS).index.close()
        app = _build(tmp_path, schema, ROWS)
        # The index is reopened and its content replaced: no duplicate.
        assert app.index.doc_count() == len(ROWS)

    def test_mismatch_errors_by_default(self, tmp_path: Path) -> None:
        _build(tmp_path, Schema(id=ID(stored=True), year=TEXT(stored=True)), ROWS).index.close()
        with pytest.raises(SchemaMismatchError) as exc:
            _build(tmp_path, Schema(id=ID(stored=True), year=NUMERIC(stored=True)), ROWS)
        assert "year" in exc.value.diff.changed

    def test_rebuild(self, tmp_path: Path) -> None:
        _build(tmp_path, Schema(id=ID(stored=True), year=TEXT(stored=True)), ROWS).index.close()
        app = _build(
            tmp_path,
            Schema(id=ID(stored=True), year=NUMERIC(stored=True)),
            ROWS[:1],
            on_schema_change="rebuild",
        )
        assert app.index.doc_count() == 1
        assert isinstance(app.index.schema["year"], NUMERIC)

    def test_ignore_and_warn_keep_old_schema(self, tmp_path: Path, caplog: Any) -> None:
        _build(tmp_path, Schema(id=ID(stored=True), year=TEXT(stored=True)), ROWS).index.close()
        new = Schema(id=ID(stored=True), year=NUMERIC(stored=True))
        app = _build(tmp_path, new, [], on_schema_change="ignore")
        assert isinstance(app.index.schema["year"], TEXT)
        app.index.close()
        with caplog.at_level("WARNING"):
            app = _build(tmp_path, new, [], on_schema_change="warn")
        assert "differs" in caplog.text
        assert isinstance(app.index.schema["year"], TEXT)

    def test_invalid_mode(self) -> None:
        app = SearchApplication(source=_Source(Schema(), []), on_schema_change="bogus")
        with pytest.raises(ValueError, match="on_schema_change"):
            app.build()
