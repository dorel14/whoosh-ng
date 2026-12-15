"""Tests for aggregations from JSON, aggs in faceted_search and the FastAPI search body."""

from __future__ import annotations

import datetime as dt
import json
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
    aggregations_from_dict,
    to_json,
)
from whoosh_modern.searching.faceted import faceted_search

PRODUCTS = [
    ("p1", "laptop pro", "acme", 900, dt.datetime(2024, 1, 5)),
    ("p2", "laptop air", "acme", 450, dt.datetime(2024, 3, 1)),
    ("p3", "laptop gamer", "zeta", 1500, dt.datetime(2025, 2, 1)),
    ("p4", "laptop bag", "zeta", 40, dt.datetime(2025, 6, 1)),
    ("p5", "phone case", "acme", 15, dt.datetime(2025, 7, 1)),
]


@pytest.fixture
def ix() -> Index:
    schema = Schema(
        sku=ID(stored=True, unique=True),
        name=TEXT(stored=True),
        brand=KEYWORD(stored=True),
        price=NUMERIC(int, stored=True, sortable=True),
        added=DATETIME(stored=True, sortable=True),
    )
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        for sku, name, brand, price, added in PRODUCTS:
            writer.add_document(sku=sku, name=name, brand=brand, price=price, added=added)
    return index


# -- aggregations_from_dict ------------------------------------------------------


def test_from_dict_builds_every_type() -> None:
    aggs = aggregations_from_dict(
        {
            "avg": {"avg": {"field": "price"}},
            "brands": {
                "terms": {"field": "brand", "size": 5},
                "aggs": {"top": {"max": {"field": "price"}}},
            },
            "prices": {"range": {"field": "price", "ranges": [[None, 100], {"from": 100}]}},
            "steps": {"histogram": {"field": "price", "interval": 500}},
            "months": {"date_histogram": {"field": "added", "interval": "month"}},
            "hours": {"date_histogram": {"field": "added", "interval": 3600}},
            "since": {"range": {"field": "added", "ranges": [["2025-01-01", None]]}},
        }
    )
    assert aggs["avg"] == Metric("price", "avg")
    assert aggs["brands"] == Terms("brand", size=5, aggs={"top": Metric("price", "max")})
    assert aggs["prices"] == Range("price", ((None, 100), (100, None)))
    assert aggs["steps"] == Histogram("price", 500)
    assert aggs["months"] == DateHistogram("added", "month")
    assert aggs["hours"] == DateHistogram("added", dt.timedelta(hours=1))
    assert aggs["since"].ranges == ((dt.datetime(2025, 1, 1), None),)


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"x": 1}, "must be an object"),
        ({"x": {"avg": {"field": "p"}, "max": {"field": "p"}}}, "exactly one type"),
        ({"x": {"avg": {}}}, "needs a 'field'"),
        ({"x": {"avg": {"field": "p"}, "aggs": {"y": {"min": {"field": "p"}}}}}, "metric"),
        ({"x": {"terms": {"field": "p"}, "aggs": [1]}}, "'aggs' must be an object"),
        ({"x": {"terms": {"field": "p", "size": 0}}}, "size"),
        ({"x": {"range": {"field": "p", "ranges": []}}}, "non-empty"),
        ({"x": {"range": {"field": "p", "ranges": [[1, 2, 3]]}}}, "bad range"),
        ({"x": {"range": {"field": "p", "ranges": [["soon", None]]}}}, "bad range bound"),
        ({"x": {"histogram": {"field": "p", "interval": "big"}}}, "number"),
        ({"x": {"histogram": {"field": "p", "interval": -1}}}, "'x'"),
        ({"x": {"date_histogram": {"field": "p", "interval": "decade"}}}, "'x'"),
        ({"x": {"date_histogram": {"field": "p", "interval": [1]}}}, "calendar unit"),
        ({"x": {"median": {"field": "p"}}}, "unknown type 'median'"),
    ],
)
def test_from_dict_rejects(spec: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        aggregations_from_dict(spec)


def test_to_json() -> None:
    value = {"a": [dt.datetime(2024, 1, 1), (1, float("nan"))], 2: dt.date(2024, 2, 1)}
    assert to_json(value) == {"a": ["2024-01-01T00:00:00", [1, None]], "2": "2024-02-01"}


# -- faceted_search(aggs=) -------------------------------------------------------


def test_aggs_follow_the_filters(ix: Index) -> None:
    aggs = aggregations_from_dict(
        {
            "price": {"stats": {"field": "price"}},
            "months": {"date_histogram": {"field": "added", "interval": "year"}},
        }
    )
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand"], filters={"brand": "zeta"}, aggs=aggs)
        assert res.aggregations["price"]["count"] == 2
        assert res.aggregations["price"]["max"] == 1500
        assert res.facets["brand"] == {"acme": 2, "zeta": 2}
        payload = json.loads(json.dumps(res.to_dict()))
        assert payload["aggregations"]["months"]["buckets"][0]["key"] == "2025-01-01T00:00:00"
        plain = faceted_search(s, "laptop", facets=["brand"])
        assert plain.aggregations == {}
        assert plain.to_dict()["aggregations"] == {}


def test_range_filter_by_json_key(ix: Index) -> None:
    from whoosh import sorting

    price = sorting.RangeFacet("price", 0, 2000, 500)
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets={"price": price}, filters={"price": "0..500"})
        assert sorted(hit["sku"] for hit in res.hits) == ["p2", "p4"]
        with pytest.raises(ValueError, match="bucket"):
            faceted_search(s, "laptop", facets={"price": price}, filters={"price": "1..2"})


# -- FastAPI ---------------------------------------------------------------------


@pytest.fixture
def client(ix: Index) -> Any:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from whoosh_fastapi import create_app

    with TestClient(create_app(ix)) as test_client:
        yield test_client


def test_api_facets_filters_and_aggs(client: Any) -> None:
    body = {
        "q": "laptop",
        "limit": 1,
        "facets": ["brand"],
        "filters": {"brand": "acme"},
        "aggs": {
            "brands": {"terms": {"field": "brand"}, "aggs": {"avg": {"avg": {"field": "price"}}}}
        },
    }
    out = client.post("/api/v1/search", json=body).json()
    assert out["total"] == 2
    assert len(out["hits"]) == 1
    assert out["facets"] == {"brand": {"acme": 2, "zeta": 2}}
    assert out["aggregations"]["brands"]["buckets"] == [
        {"key": "acme", "doc_count": 2, "avg": {"value": 675.0}}
    ]


def test_api_offset_on_faceted_search(client: Any) -> None:
    full = client.post("/api/v1/search", json={"q": "laptop", "limit": 4, "facets": ["brand"]})
    page = client.post(
        "/api/v1/search", json={"q": "laptop", "limit": 2, "offset": 2, "facets": ["brand"]}
    )
    assert page.json()["hits"] == full.json()["hits"][2:4]
    assert page.json()["offset"] == 2


def test_api_plain_search_has_no_facets(client: Any) -> None:
    out = client.post("/api/v1/search", json={"q": "laptop"}).json()
    assert out["facets"] is None
    assert out["aggregations"] is None


@pytest.mark.parametrize(
    "extra",
    [
        {"facets": ["nope"]},
        {"filters": {"nope": "x"}},
        {"aggs": {"x": {"median": {"field": "price"}}}},
        {"aggs": {"x": {"avg": {"field": "nope"}}}},
    ],
)
def test_api_bad_facet_request_is_400(client: Any, extra: dict[str, Any]) -> None:
    response = client.post("/api/v1/search", json={"q": "laptop", **extra})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_facets"


def test_api_range_facet_ignores_values_outside_buckets(client: Any) -> None:
    # The auto-discovered price facet covers 0..1000; p3 costs 1500.
    out = client.post("/api/v1/search", json={"q": "laptop", "facets": ["price"]})
    assert out.status_code == 200
    assert sum(out.json()["facets"]["price"].values()) == 3


def test_aggs_respect_filter_and_mask(ix: Index) -> None:
    from whoosh.query import Term

    aggs = aggregations_from_dict({"n": {"count": {"field": "price"}}})
    with ix.searcher() as s:
        filtered = faceted_search(
            s, "laptop", facets=["brand"], aggs=aggs, filter=Term("brand", "acme")
        )
        assert filtered.total == 2
        assert filtered.aggregations["n"]["value"] == 2
        masked = faceted_search(
            s, "laptop", facets=["brand"], aggs=aggs, mask=Term("brand", "acme")
        )
        assert masked.aggregations["n"]["value"] == 2
        assert masked.facets["brand"] == {"zeta": 2}


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"x": {"terms": {"field": "p", "size": True}}}, "size"),
        ({"x": {"terms": {"field": "p"}, "aggs": []}}, "'aggs' must be an object"),
        ({"x": {"terms": {"field": "p"}, "aggs": 0}}, "'aggs' must be an object"),
        ({"x": {"histogram": {"field": "p", "interval": float("inf")}}}, "finite"),
        ({"x": {"date_histogram": {"field": "p", "interval": 1e20}}}, "'x'"),
    ],
)
def test_from_dict_rejects_bool_size_and_huge_interval(spec: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        aggregations_from_dict(spec)


def test_api_negative_offset_is_422(client: Any) -> None:
    response = client.post(
        "/api/v1/search", json={"q": "laptop", "facets": ["brand"], "offset": -1}
    )
    assert response.status_code == 422


def test_api_faceted_search_with_timeout(ix: Index) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from whoosh_fastapi import create_app

    body = {
        "q": "laptop",
        "facets": ["brand"],
        "filters": {"brand": "acme"},
        "aggs": {"n": {"count": {"field": "price"}}},
    }
    with TestClient(create_app(ix, search_timeout=5.0)) as client:
        out = client.post("/api/v1/search", json=body).json()
    assert out["total"] == 2
    assert out["facets"] == {"brand": {"acme": 2, "zeta": 2}}
    assert out["aggregations"]["n"]["value"] == 2


def test_deadline_searcher_raises_once_expired(ix: Index) -> None:
    pytest.importorskip("fastapi")
    from whoosh.searching import TimeLimit
    from whoosh_fastapi import _DeadlineSearcher  # pyright: ignore[reportPrivateUsage]

    with ix.searcher() as s:
        late = _DeadlineSearcher(s, 0.0, TimeLimit)
        with pytest.raises(TimeLimit):
            late.search(parse("laptop"))
        with pytest.raises(TimeLimit):
            late.docs_for_query(parse("laptop"))
        assert late.doc_count() == 5


def parse(text: str) -> Any:
    from whoosh.query import Term

    return Term("name", text)


def test_from_dict_null_aggs_means_none() -> None:
    assert aggregations_from_dict({"x": {"terms": {"field": "p"}, "aggs": None}}) == {
        "x": Terms("p")
    }
