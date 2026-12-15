"""Tests for SchemaDiscovery."""

import pytest

from whoosh.analysis import CharsetFilter, StandardAnalyzer
from whoosh.fields import BOOLEAN, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser
from whoosh.query import Term
from whoosh.support.charset import accent_map
from whoosh_modern.exceptions import SchemaDiscoveryError
from whoosh_modern.schema_discovery import SchemaDiscovery


class TestSchemaDiscoveryFromResultSet:
    def test_basic_column_mapping(self):
        columns = [
            ("id", "INTEGER"),
            ("title", "VARCHAR"),
            ("score", "FLOAT"),
        ]
        schema = SchemaDiscovery.from_result_set(columns)
        assert "id" in schema
        assert "title" in schema
        assert "score" in schema

    def test_text_types_map_to_text(self):
        for sql_type in ("VARCHAR", "TEXT", "CHAR"):
            columns = [("col", sql_type)]
            schema = SchemaDiscovery.from_result_set(columns)
            assert isinstance(schema["col"], TEXT)

    def test_numeric_types_map_to_numeric(self):
        for sql_type in ("INTEGER", "BIGINT", "SMALLINT", "FLOAT", "DOUBLE"):
            columns = [("col", sql_type)]
            schema = SchemaDiscovery.from_result_set(columns)
            assert isinstance(schema["col"], NUMERIC)

    def test_boolean_maps_to_boolean(self):
        columns = [("flag", "BOOLEAN")]
        schema = SchemaDiscovery.from_result_set(columns)
        assert isinstance(schema["flag"], BOOLEAN)

    def test_uuid_maps_to_id(self):
        columns = [("uuid", "UUID")]
        schema = SchemaDiscovery.from_result_set(columns)
        assert isinstance(schema["uuid"], ID)

    def test_json_maps_to_keyword(self):
        columns = [("data", "JSON")]
        schema = SchemaDiscovery.from_result_set(columns)
        assert isinstance(schema["data"], KEYWORD)

    def test_aggregate_types_map_to_numeric(self):
        for sql_type in ("COUNT", "SUM", "AVG", "MIN", "MAX"):
            columns = [("col", sql_type)]
            schema = SchemaDiscovery.from_result_set(columns)
            assert isinstance(schema["col"], NUMERIC)

    def test_string_agg_maps_to_text(self):
        columns = [["name", "STRING_AGG"]]
        schema = SchemaDiscovery.from_result_set(columns)
        assert isinstance(schema["name"], TEXT)

    def test_unknown_type_defaults_to_text(self):
        columns = [["col", "UNKNOWN_TYPE"]]
        schema = SchemaDiscovery.from_result_set(columns)
        assert isinstance(schema["col"], TEXT)

    def test_duplicate_column_raises(self):
        columns = [
            ("id", "INTEGER"),
            ("id", "TEXT"),
        ]
        with pytest.raises(SchemaDiscoveryError) as exc_info:
            SchemaDiscovery.from_result_set(columns)
        assert "Duplicate column name" in str(exc_info.value)
        assert exc_info.value.field == "id"

    def test_empty_columns_returns_empty_schema(self):
        schema = SchemaDiscovery.from_result_set([])
        assert len(schema) == 0


class TestSchemaDiscoveryFromSample:
    def test_infer_string_field(self):
        docs = [{"title": "Hello World"}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["title"], TEXT)

    def test_infer_int_field(self):
        docs = [{"count": 42}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["count"], NUMERIC)

    def test_infer_float_field(self):
        docs = [{"score": 3.14}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["score"], NUMERIC)

    def test_infer_bool_field(self):
        docs = [{"active": True}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["active"], BOOLEAN)

    def test_infer_dict_field(self):
        docs = [{"meta": {"key": "value"}}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["meta"], KEYWORD)

    def test_infer_list_field(self):
        docs = [{"tags": ["a", "b"]}]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["tags"], KEYWORD)

    def test_multiple_documents_majority_type(self):
        docs = [
            {"value": 1},
            {"value": 2},
            {"value": "string"},
            {"value": "also string"},
            {"value": "string again"},
        ]
        schema = SchemaDiscovery.from_sample(docs)
        assert isinstance(schema["value"], TEXT)

    def test_empty_documents_returns_empty_schema(self):
        schema = SchemaDiscovery.from_sample([])
        assert len(schema) == 0

    def test_null_values(self):
        docs = [{"name": None}]
        schema = SchemaDiscovery.from_sample(docs)
        assert "name" in schema


class TestSchemaDiscoveryDetectIdField:
    def test_detects_id_field(self):
        schema = Schema(id=ID(stored=True), title=TEXT())
        result = SchemaDiscovery.detect_id_field(schema)  # type: ignore[arg-type]
        assert result == "id"

    def test_no_id_field_returns_none(self):
        schema = Schema(title=TEXT(), count=NUMERIC())
        result = SchemaDiscovery.detect_id_field(schema)  # type: ignore[arg-type]
        assert result is None


class TestSchemaDiscoveryFieldOptions:
    DOCS = [
        {
            "title": "Été à la plage",
            "count": 3,
            "score": 2.5,
            "active": True,
            "tags": ["Mer", "Sable"],
        },
        {"title": "Hiver", "count": 4, "score": 1.0, "active": False, "tags": ["Neige"]},
    ]

    def test_defaults_unchanged(self):
        schema = SchemaDiscovery.from_sample(self.DOCS)
        assert not any(schema[name].stored for name in schema.names())
        # A fractional value gives a float field, so 2.5 is not truncated.
        assert schema["score"].numtype is float
        assert schema["count"].numtype is int

    def test_stored_applies_to_every_field(self):
        schema = SchemaDiscovery.from_sample(self.DOCS, stored=True)
        assert all(schema[name].stored for name in schema.names())
        assert isinstance(schema["title"], TEXT)
        assert isinstance(schema["tags"], KEYWORD)
        assert isinstance(schema["active"], BOOLEAN)

    def test_numeric_keeps_numtype_when_configured(self):
        schema = SchemaDiscovery.from_sample(self.DOCS, stored=True)
        assert schema["score"].numtype is float
        assert schema["count"].numtype is int

    def test_numeric_mixed_int_float_gives_float(self):
        schema = SchemaDiscovery.from_sample([{"x": 1}, {"x": 2.5}, {"x": 3}], stored=True)
        assert schema["x"].numtype is float

    def test_text_analyzer(self):
        analyzer = StandardAnalyzer() | CharsetFilter(accent_map)
        schema = SchemaDiscovery.from_sample(self.DOCS, text_analyzer=analyzer)
        tokens = [t.text for t in schema["title"].analyzer("Été")]
        assert tokens == ["ete"]
        assert not schema["title"].stored

    def test_keyword_options(self):
        schema = SchemaDiscovery.from_sample(
            self.DOCS, keyword_options={"commas": True, "lowercase": True}
        )
        tokens = [t.text for t in schema["tags"].analyzer("Mer,Sable")]
        assert tokens == ["mer", "sable"]

    def test_invalid_keyword_option_raises(self):
        with pytest.raises(TypeError):
            SchemaDiscovery.from_sample(self.DOCS, keyword_options={"nope": True})

    def test_overrides_still_win(self):
        schema = SchemaDiscovery.from_sample(self.DOCS, overrides={"title": "id"}, stored=True)
        assert isinstance(schema["title"], ID)

    def test_null_value_with_options(self):
        schema = SchemaDiscovery.from_sample([{"name": None}], stored=True)
        assert isinstance(schema["name"], TEXT)
        assert schema["name"].stored

    def test_stored_values_roundtrip(self):
        schema = SchemaDiscovery.from_sample(
            self.DOCS,
            stored=True,
            text_analyzer=StandardAnalyzer() | CharsetFilter(accent_map),
            keyword_options={"commas": True, "lowercase": True},
        )
        ix = RamStorage().create_index(schema)
        with ix.writer() as w:
            for doc in self.DOCS:
                w.add_document(**{**doc, "tags": ",".join(doc["tags"])})
        with ix.searcher() as s:
            hits = s.search(QueryParser("title", ix.schema).parse("ete"))
            assert len(hits) == 1
            assert hits[0]["title"] == "Été à la plage"
            assert hits[0]["score"] == 2.5
            assert s.search(Term("tags", "sable"))[0]["count"] == 3

    def test_optimized_passes_options(self):
        docs = [{"user_id": "u1", "body": "Bonjour", "flag": "yes", "n": 1}]
        schema = SchemaDiscovery.from_sample_optimized(
            docs, searchable_text=["body", "user_id", "flag"], stored=True
        )
        assert schema["body"].stored
        assert schema["n"].stored
        assert isinstance(schema["user_id"], ID)
        assert isinstance(schema["flag"], BOOLEAN)


@pytest.mark.parametrize("name", [None, ""])
def test_from_result_set_rejects_unnamed_column(name):
    """A column without a name raises instead of becoming field ``"None"``."""
    with pytest.raises(SchemaDiscoveryError, match="without a name"):
        SchemaDiscovery.from_result_set([("id", "INTEGER"), (name, "TEXT")])


def test_from_result_set_accepts_missing_sql_type():
    """A ``None`` SQL type (driver did not report it) maps to TEXT."""
    schema = SchemaDiscovery.from_result_set([("title", None)])
    assert isinstance(schema["title"], TEXT)
