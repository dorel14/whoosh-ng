"""Tests for aggregate: metrics, buckets and nested aggregations."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh_modern.searching.aggregations import (
    DateHistogram,
    Histogram,
    Metric,
    Range,
    Terms,
    aggregate,
)

DOCS: list[dict[str, Any]] = [
    {
        "sku": "p1",
        "name": "laptop pro",
        "brand": "acme",
        "tags": "new sale",
        "price": 900,
        "rating": 4.5,
        "added": dt.datetime(2024, 1, 5),
    },
    {
        "sku": "p2",
        "name": "laptop air",
        "brand": "acme",
        "tags": "sale",
        "price": 450,
        "rating": 4.0,
        "added": dt.datetime(2024, 1, 20),
    },
    {
        "sku": "p3",
        "name": "laptop gamer",
        "brand": "zeta",
        "tags": "new",
        "price": 1500,
        "added": dt.datetime(2024, 3, 1),
    },
    {
        "sku": "p4",
        "name": "laptop bag",
        "brand": "zeta",
        "price": 40,
        "rating": 3.0,
        "added": dt.datetime(2025, 6, 1),
    },
    {
        "sku": "p5",
        "name": "phone case",
        "brand": "acme",
        "price": 15,
        "rating": 5.0,
        "added": dt.datetime(2025, 7, 1),
    },
]


def _schema() -> Schema:
    return Schema(
        sku=ID(stored=True, unique=True),
        name=TEXT(stored=True),
        brand=KEYWORD(stored=True),
        tags=KEYWORD,
        price=NUMERIC(int, sortable=True),
        rating=NUMERIC(float, sortable=True),
        added=DATETIME(sortable=True),
    )


@pytest.fixture(params=["one_segment", "many_segments"])
def ix(request: pytest.FixtureRequest) -> Index:
    index = RamStorage().create_index(_schema())
    if request.param == "one_segment":
        with index.writer() as writer:
            for doc in DOCS:
                writer.add_document(**doc)
    else:
        for doc in DOCS:
            writer = index.writer()
            writer.add_document(**doc)
            writer.commit(merge=False)
    return index


def test_metrics(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s,
            "laptop",
            {op: Metric("price", op) for op in ("min", "max", "avg", "sum", "count")}
            | {"distinct": Metric("brand", "cardinality")},
        )
    assert out["min"] == {"value": 40}
    assert out["max"] == {"value": 1500}
    assert out["sum"] == {"value": 2890}
    assert out["avg"] == {"value": 722.5}
    assert out["count"] == {"value": 4}
    assert out["distinct"] == {"value": 2}


def test_missing_values_are_skipped(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(s, "laptop", {"r": Metric("rating", "stats")})
    # p3 has no rating: it is neither counted nor averaged as 0.
    assert out["r"] == {
        "count": 3,
        "min": 3.0,
        "max": 4.5,
        "avg": pytest.approx(11.5 / 3),
        "sum": 11.5,
    }


def test_empty_match(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s,
            "nothing",
            {"a": Metric("price", "avg"), "s": Metric("price", "stats"), "t": Terms("brand")},
        )
    assert out["a"] == {"value": None}
    assert out["s"]["count"] == 0
    assert out["t"] == {"buckets": []}


def test_terms_with_sub_metric(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s, "laptop", {"brands": Terms("brand", aggs={"avg": Metric("price", "avg")})}
        )
    assert out["brands"]["buckets"] == [
        {"key": "acme", "doc_count": 2, "avg": {"value": 675.0}},
        {"key": "zeta", "doc_count": 2, "avg": {"value": 770.0}},
    ]


def test_terms_multi_valued_keyword_and_size(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(s, "laptop", {"tags": Terms("tags"), "top": Terms("tags", size=1)})
    assert [(b["key"], b["doc_count"]) for b in out["tags"]["buckets"]] == [("new", 2), ("sale", 2)]
    assert len(out["top"]["buckets"]) == 1


def test_terms_on_numeric_field(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(s, "laptop", {"r": Terms("rating", size=None)})
    assert {b["key"]: b["doc_count"] for b in out["r"]["buckets"]} == {4.5: 1, 4.0: 1, 3.0: 1}


def test_range(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s,
            "laptop",
            {
                "p": Range(
                    "price",
                    ((None, 100), (100, 1000), (1000, None)),
                    aggs={"n": Metric("sku", "count")},
                )
            },
        )
    buckets = out["p"]["buckets"]
    assert [(b["key"], b["doc_count"]) for b in buckets] == [
        ("*..100", 1),
        ("100..1000", 2),
        ("1000..*", 1),
    ]
    assert buckets[0]["from"] is None
    assert buckets[1]["to"] == 1000


def test_histogram(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(s, "laptop", {"h": Histogram("price", 500)})
    assert [(b["key"], b["doc_count"]) for b in out["h"]["buckets"]] == [
        (0, 2),
        (500, 1),
        (1500, 1),
    ]


@pytest.mark.parametrize(
    ("interval", "expected"),
    [
        (
            "month",
            [
                (dt.datetime(2024, 1, 1), 2),
                (dt.datetime(2024, 3, 1), 1),
                (dt.datetime(2025, 6, 1), 1),
                (dt.datetime(2025, 7, 1), 1),
            ],
        ),
        (
            "quarter",
            [
                (dt.datetime(2024, 1, 1), 3),
                (dt.datetime(2025, 4, 1), 1),
                (dt.datetime(2025, 7, 1), 1),
            ],
        ),
        ("year", [(dt.datetime(2024, 1, 1), 3), (dt.datetime(2025, 1, 1), 2)]),
        (
            "week",
            [
                (dt.datetime(2024, 1, 1), 1),
                (dt.datetime(2024, 1, 15), 1),
                (dt.datetime(2024, 2, 26), 1),
                (dt.datetime(2025, 5, 26), 1),
                (dt.datetime(2025, 6, 30), 1),
            ],
        ),
        (
            "day",
            [
                (dt.datetime(2024, 1, 5), 1),
                (dt.datetime(2024, 1, 20), 1),
                (dt.datetime(2024, 3, 1), 1),
                (dt.datetime(2025, 6, 1), 1),
                (dt.datetime(2025, 7, 1), 1),
            ],
        ),
    ],
)
def test_date_histogram(ix: Index, interval: str, expected: list[Any]) -> None:
    from whoosh.query import Every

    with ix.searcher() as s:
        out = aggregate(s, Every(), {"d": DateHistogram("added", interval)})
    assert [(b["key"], b["doc_count"]) for b in out["d"]["buckets"]] == expected


def test_date_histogram_fixed_interval_and_date_metrics(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s,
            "laptop",
            {
                "d": DateHistogram("added", dt.timedelta(days=365)),
                "first": Metric("added", "min"),
                "last": Metric("added", "max"),
            },
        )
        assert sum(b["doc_count"] for b in out["d"]["buckets"]) == 4
        assert out["first"] == {"value": dt.datetime(2024, 1, 5)}
        assert out["last"] == {"value": dt.datetime(2025, 6, 1)}
        with pytest.raises(ValueError, match="numbers"):
            aggregate(s, "laptop", {"x": Metric("added", "avg")})


def test_nested_buckets(ix: Index) -> None:
    with ix.searcher() as s:
        out = aggregate(
            s,
            "laptop",
            {"brands": Terms("brand", aggs={"years": DateHistogram("added", "year")})},
        )
    acme = out["brands"]["buckets"][0]
    assert acme["key"] == "acme"
    assert [(b["key"].year, b["doc_count"]) for b in acme["years"]["buckets"]] == [(2024, 2)]


def test_stored_field_fallback() -> None:
    schema = Schema(name=TEXT, size=NUMERIC(int, stored=True))
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        writer.add_document(name="box", size=3)
        writer.add_document(name="box", size=5)
        writer.add_document(name="box")
    with index.searcher() as s:
        assert aggregate(s, "box", {"s": Metric("size", "avg")})["s"] == {"value": 4.0}


@pytest.mark.parametrize(
    ("aggs", "error"),
    [
        ({"x": Metric("nope", "min")}, ValueError),
        ({"x": Metric("tags", "min")}, ValueError),
        ({"x": "min"}, TypeError),
    ],
)
def test_errors(ix: Index, aggs: dict[str, Any], error: type[Exception]) -> None:
    with ix.searcher() as s, pytest.raises(error):
        aggregate(s, "laptop", aggs)


def test_spec_validation() -> None:
    with pytest.raises(ValueError, match="op"):
        Metric("price", "median")
    with pytest.raises(ValueError, match="interval"):
        Histogram("price", 0)
    with pytest.raises(ValueError, match="interval"):
        DateHistogram("added", "decade")
    with pytest.raises(ValueError, match="interval"):
        DateHistogram("added", dt.timedelta(0))
