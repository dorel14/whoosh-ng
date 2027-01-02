"""Search modes, presets."""

from __future__ import annotations

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.analysis.structured import (
    PRESETS,
    StructuredAnalyzerRegistry,
    StructuredQuery,
    detect_identifier,
    get_registry,
)
from whoosh_modern.analysis.structured.registry import AnalyzerConfigError

ROWS = {
    "1": {"mail": "jean@acme.fr", "sku": "VIS-M6-20", "iban": "DE89370400440532013000"},
    "2": {"mail": "Ana@Acme.fr", "sku": "VIS-M8-20"},
    "3": {"mail": "jean@nordik.com", "sku": "ECR-M6"},
    "4": {"mail": "acme.fr"},  # a wrong value
}


@pytest.fixture(scope="module")
def index():
    create = get_registry().create
    schema = Schema(
        key=ID(stored=True),
        mail=TEXT(analyzer=create("email"), phrase=False),
        sku=TEXT(analyzer=create("sku"), phrase=False),
        iban=TEXT(analyzer=create("iban"), phrase=False),
    )
    made = RamStorage().create_index(schema)
    writer = made.writer()
    for key, row in ROWS.items():
        writer.add_document(key=key, **row)
    writer.commit()
    return made


def _search(index, *args, **kwargs) -> list[tuple[str, float]]:
    query = StructuredQuery(*args, **kwargs).build(index.schema)
    with index.searcher() as searcher:
        return [(hit["key"], hit.score) for hit in searcher.search(query, limit=None)]


@pytest.mark.parametrize(
    ("field", "value", "options", "keys"),
    [
        ("mail", "ana@acme.fr", {}, {"2"}),
        ("mail", "Ana@ACME.fr", {"mode": "NORMALIZED"}, {"2"}),
        ("mail", "acme.fr", {}, set()),  # not an address
        ("mail", "acme.fr", {"mode": "exact"}, set()),
        ("mail", "acme.fr", {"mode": "component"}, {"1", "2", "4"}),
        ("sku", "VISM620", {"mode": "exact"}, {"1"}),
        ("iban", "DE89 3704 0044 0532 0130 00", {"mode": "exact"}, set()),  # not rewritten
        ("sku", "vis m6 20", {}, {"1"}),
        ("sku", "M6", {"mode": "component"}, {"1", "3"}),
        ("sku", "VIS-M", {"mode": "partial"}, {"1", "2"}),
        ("sku", "M820", {"mode": "partial", "match": "suffix"}, {"2"}),
        ("sku", "sm6", {"mode": "partial", "match": "contains"}, {"1"}),
        ("iban", "DE89 3704 0044 0532 0130 00", {}, {"1"}),
        ("iban", "  ", {}, set()),
        ("iban", "D" * 5000, {}, set()),
    ],
)
def test_modes(index, field: str, value: str, options: dict, keys: set[str]) -> None:
    assert {key for key, _ in _search(index, field, value, **options)} == keys


def test_scores(index) -> None:
    modes = ["exact", "normalized", "component", "partial"]
    found = _search(index, "sku", "vism620", mode=modes)
    assert found == [("1", 4.0)]  # once, with the best score
    assert _search(index, "sku", "vis m6 20", mode=modes) == [("1", 3.0)]
    found = _search(index, "sku", "vis", mode=modes[2:], weights={"component": 2})
    assert sorted(found) == [("1", 2.0), ("2", 2.0)]
    assert _search(index, "sku", "ecr-m6", mode=("partial",)) == [("3", 0.5)]


@pytest.mark.parametrize(
    ("field", "value", "options", "message"),
    [
        ("key", "1", {}, "no structured identifier"),
        ("none", "1", {}, "no structured identifier"),
        ("sku", "VIS", {"mode": "fuzzy"}, "fuzzy"),
        ("sku", "VIS", {"mode": []}, "a mode"),
        ("sku", "VIS", {"weights": {"best": 1}}, "best"),
        ("sku", "V-I", {"mode": "partial"}, "3 characters"),
        ("sku", "VIS", {"mode": "partial", "match": "any"}, "any"),
        ("sku", "V*S", {"mode": "partial", "match": "contains"}, "wildcard"),
        ("iban", "DE89", {"mode": "partial"}, "sensitive"),
    ],
)
def test_refusals(index, field: str, value: str, options: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message) as error:
        StructuredQuery(field, value, **options).build(index.schema)
    assert "DE89" not in str(error.value)


def test_repr_hides_the_value() -> None:
    assert "DE89" not in repr(StructuredQuery("iban", "DE89"))


def test_presets() -> None:
    known = set(get_registry().list())
    for name, types in PRESETS.items():
        assert set(types) <= known, name
        assert StructuredAnalyzerRegistry.preset(name).list() == tuple(sorted(types))
    books = ["9780306406157", "9782070360024", "9791032305690"] * 2
    trade = StructuredAnalyzerRegistry.preset("trade")
    assert detect_identifier(books, "ean", registry=trade).type == "gtin"
    with pytest.raises(AnalyzerConfigError, match="unknown preset"):
        StructuredAnalyzerRegistry.preset("x")
