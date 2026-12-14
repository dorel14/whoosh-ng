"""Coverage tests for whoosh_modern.schema_optimization."""

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern.schema_optimization import SchemaOptimizationReport

SCHEMA = Schema(a=TEXT, b=TEXT, c=TEXT, d=TEXT, e=TEXT, keep=ID)
USAGE = {
    "a": {"unique_values": 100, "doc_count": 100},  # KEYWORD high
    "b": {"unique_values": 85, "doc_count": 100},  # KEYWORD medium
    "c": {"is_bool": True},
    "d": {"is_datetime": True},
    "e": {"is_id": True, "unique_values": 1, "doc_count": 100},
    "keep": {"unique_values": 100, "doc_count": 100},
}


def _by_field(report):
    return {s["field"]: s for s in report.analyze()}


def test_analyze_suggestions():
    s = _by_field(SchemaOptimizationReport(SCHEMA, USAGE))
    assert s["a"]["suggested"] == "KEYWORD"
    assert s["a"]["confidence"] == "high"
    assert s["b"]["confidence"] == "medium"
    assert s["c"]["suggested"] == "BOOLEAN"
    assert s["d"]["suggested"] == "DATETIME"
    assert s["e"]["suggested"] == "ID"
    assert "keep" not in s
    for v in s.values():
        assert v["current"] == "TEXT"
        assert v["reason"]


def test_reason_unknown_is_empty():
    r = SchemaOptimizationReport(SCHEMA)
    assert r._reason("x", None, {}, "OTHER") == ""


def test_text_and_dict():
    r = SchemaOptimizationReport(SCHEMA, USAGE)
    txt = r.text()
    assert "Schema Optimization Report" in txt
    assert "TEXT -> KEYWORD (high)" in txt
    assert len(r.to_dict()["suggestions"]) == 5


def test_empty_report():
    r = SchemaOptimizationReport(SCHEMA)
    assert "Aucune suggestion" in r.text()
    assert r.to_dict() == {"suggestions": []}
