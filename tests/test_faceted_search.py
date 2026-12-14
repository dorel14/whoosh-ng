"""Tests for faceted_search: facet counts over all matches and drill-down filters."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest

from whoosh import sorting
from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh.query import Term
from whoosh_modern.facets import FacetManager
from whoosh_modern.searching.faceted import FacetedResults, faceted_search, resolve_facets

PRODUCTS = [
    ("p1", "laptop pro", "acme", "pc", 900, dt.datetime(2024, 1, 5)),
    ("p2", "laptop air", "acme", "pc", 450, dt.datetime(2024, 3, 1)),
    ("p3", "laptop gamer", "zeta", "pc", 1500, dt.datetime(2025, 2, 1)),
    ("p4", "laptop bag", "zeta", "bag", 40, dt.datetime(2025, 6, 1)),
    ("p5", "phone case", "acme", "case", 15, dt.datetime(2025, 7, 1)),
]


@pytest.fixture
def ix() -> Index:
    schema = Schema(
        sku=ID(stored=True, unique=True),
        name=TEXT(stored=True),
        brand=KEYWORD(stored=True),
        kind=ID(stored=True),
        price=NUMERIC(int, stored=True),
        added=DATETIME(stored=True),
    )
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        for sku, name, brand, kind, price, added in PRODUCTS:
            writer.add_document(
                sku=sku, name=name, brand=brand, kind=kind, price=price, added=added
            )
    return index


def _skus(res: FacetedResults) -> list[str]:
    return sorted(hit["sku"] for hit in res.hits)


def test_counts_cover_every_match(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand", "kind"], limit=1)
        assert len(res.hits) == 1
        assert res.total == 4
        assert res.facets == {"brand": {"acme": 2, "zeta": 2}, "kind": {"pc": 3, "bag": 1}}
        assert list(res.facets["kind"]) == ["pc", "bag"]


def test_filter_narrows_hits_and_counts(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand", "kind"], filters={"kind": "pc"})
        assert _skus(res) == ["p1", "p2", "p3"]
        assert res.facets["brand"] == {"acme": 2, "zeta": 1}
        # Disjunctive: kind is counted without its own filter.
        assert res.facets["kind"] == {"pc": 3, "bag": 1}
        assert res.filters == {"kind": ["pc"]}


def test_non_disjunctive_counts(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(
            s, "laptop", facets=["kind"], filters={"kind": "pc"}, disjunctive=False
        )
        assert res.facets["kind"] == {"pc": 3}


def test_several_values_of_one_filter_are_ored(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand"], filters={"kind": ["pc", "bag"]})
        assert res.total == 4
        assert res.facets["brand"] == {"acme": 2, "zeta": 2}


def test_filter_on_field_not_counted(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["kind"], filters={"brand": "zeta"})
        assert _skus(res) == ["p3", "p4"]
        assert res.facets == {"kind": {"pc": 1, "bag": 1}}


def test_range_facet_buckets_and_filter(ix: Index) -> None:
    price = sorting.RangeFacet("price", 0, 2000, 500)
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets={"price": price})
        assert res.facets["price"] == {(0, 500): 2, (500, 1000): 1, (1500, 2000): 1}
        drilled = faceted_search(
            s,
            "laptop",
            facets={"price": price, "brand": sorting.FieldFacet("brand")},
            filters={"price": (0, 500)},
        )
        assert _skus(drilled) == ["p2", "p4"]
        assert drilled.facets["brand"] == {"acme": 1, "zeta": 1}
        with pytest.raises(ValueError, match="bucket"):
            faceted_search(s, "laptop", facets={"price": price}, filters={"price": (1, 2)})


def test_facet_manager_resolves_names(ix: Index) -> None:
    manager = FacetManager(
        ix.schema,
        config={
            "added": {
                "type": "date_range",
                "start": dt.datetime(2024, 1, 1),
                "end": dt.datetime(2026, 1, 1),
                "gap": dt.timedelta(days=366),
            }
        },
    )
    # The constructor config is applied (it used to be ignored).
    assert manager.get_facets()["added"].gap == dt.timedelta(days=366)
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["added", "brand"], facet_manager=manager)
        assert sum(res.facets["added"].values()) == 4
        assert len(res.facets["added"]) == 2
        data = json.loads(json.dumps(res.to_dict()))
        assert all(".." in key for key in data["facets"]["added"])
        assert data["total"] == 4


def test_query_object_and_extra_search_args(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(
            s, Term("name", "laptop"), facets=["kind"], sortedby="price", limit=None
        )
        assert [hit["sku"] for hit in res.hits] == ["p4", "p2", "p1", "p3"]


def test_to_dict_is_json(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand"], filters={"kind": "pc"})
        data = json.loads(json.dumps(res.to_dict()))
        assert data["facets"] == {"brand": {"acme": 2, "zeta": 1}}
        assert data["filters"] == {"kind": ["pc"]}
        assert {hit["fields"]["sku"] for hit in data["hits"]} == {"p1", "p2", "p3"}


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"facets": ["nope"]}, ValueError),
        ({"filters": {"nope": "x"}}, ValueError),
        ({"groupedby": "brand"}, TypeError),
    ],
)
def test_errors(ix: Index, kwargs: dict[str, Any], error: type[Exception]) -> None:
    with ix.searcher() as s, pytest.raises(error):
        faceted_search(s, "laptop", **kwargs)


def test_resolve_facets_keeps_mapping(ix: Index) -> None:
    facet = sorting.FieldFacet("brand")
    assert resolve_facets(ix.schema, {"b": facet}) == {"b": facet}
    assert isinstance(resolve_facets(ix.schema, ["brand", "brand"])["brand"], sorting.FieldFacet)


# -- SearchApplication -----------------------------------------------------------


class _Source:
    name = "products"

    def discover_schema(self) -> Schema:
        return Schema(
            sku=ID(stored=True, unique=True), name=TEXT(stored=True), brand=KEYWORD(stored=True)
        )

    def iter_documents(self) -> Any:
        return iter(self._docs())

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield self._docs()

    def health_check(self) -> bool:
        return True

    @staticmethod
    def _docs() -> list[dict[str, Any]]:
        return [{"sku": sku, "name": name, "brand": brand} for sku, name, brand, *_ in PRODUCTS]


def test_application_faceted_search(tmp_path: Any) -> None:
    from whoosh_modern import SearchApplication
    from whoosh_modern.storage import FileStorage

    app = SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path)))
    with pytest.raises(RuntimeError):
        app.faceted_search("laptop")
    with pytest.raises(RuntimeError):
        app.facet_manager  # noqa: B018
    app.build()
    try:
        res = app.faceted_search("laptop", facets=["brand"], filters={"brand": "zeta"})
        assert _skus(res) == ["p3", "p4"]
        assert res.facets == {"brand": {"acme": 2, "zeta": 2}}
        assert app.facet_manager is app.facet_manager
        assert "brand" in app.facet_manager.get_facets()
    finally:
        app.close()


def test_application_facet_manager_from_config(tmp_path: Any) -> None:
    from whoosh_modern import SearchApplication
    from whoosh_modern.config.models import WhooshNGConfig
    from whoosh_modern.storage import FileStorage

    config = WhooshNGConfig.model_validate(
        {"fields": {"brand": {"type": "keyword", "faceted": True}}}
    )
    app = SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path)), config=config)
    app.build()
    try:
        res = app.faceted_search("laptop", facets=["brand"])
        assert res.facets["brand"] == {"acme": 2, "zeta": 2}
        assert app.facet_manager.get_facet_config("brand") == {"type": "terms"}
    finally:
        app.close()


def test_filter_only_name_uses_the_managers_range_facet(ix: Index) -> None:
    manager = FacetManager(
        ix.schema, config={"price": {"type": "range", "start": 0, "end": 2000, "gap": 500}}
    )
    with ix.searcher() as s:
        res = faceted_search(
            s, "laptop", facets=["brand"], filters={"price": (0, 500)}, facet_manager=manager
        )
        assert _skus(res) == ["p2", "p4"]
        with pytest.raises(ValueError, match="unknown filter 'nope'"):
            faceted_search(s, "laptop", facets=["brand"], filters={"nope": "x"})


def test_disjunctive_counts_keep_caller_filter(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(
            s,
            "laptop",
            facets=["brand", "kind"],
            filters={"brand": "acme"},
            filter=Term("kind", "pc"),
        )
        # The brand recount runs without its own filter but within filter=.
        assert res.facets["brand"] == {"acme": 2, "zeta": 1}
        masked = faceted_search(
            s, "laptop", facets=["brand"], filters={"brand": "zeta"}, mask=Term("kind", "bag")
        )
        assert masked.facets["brand"] == {"acme": 2, "zeta": 1}


def test_application_facets_use_overridden_fields(tmp_path: Any) -> None:
    from whoosh_modern import SearchApplication
    from whoosh_modern.storage import FileStorage

    class PricedSource(_Source):
        @staticmethod
        def _docs() -> list[dict[str, Any]]:
            return [
                {"sku": sku, "name": name, "brand": brand, "kind": kind}
                for sku, name, brand, kind, *_ in PRODUCTS
            ]

    app = SearchApplication(
        source=PricedSource(),
        storage=FileStorage(str(tmp_path)),
        fields={"kind": ID(stored=True)},
    )
    app.build()
    try:
        # "kind" exists only through the override, not in the discovered schema.
        res = app.faceted_search("laptop", facets=["kind"])
        assert res.facets["kind"] == {"pc": 3, "bag": 1}
        first = app.facet_manager
        assert app.facet_manager is first
        app.build()
        assert app.facet_manager is not first
    finally:
        app.close()


def test_to_dict_with_date_sort_key_is_json(ix: Index) -> None:
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets=["brand"], sortedby=sorting.FieldFacet("added"))
        json.dumps(res.to_dict())


def test_query_facet_bad_bucket_raises_value_error(ix: Index) -> None:
    cheap = sorting.QueryFacet({"cheap": Term("kind", "bag")})
    with ix.searcher() as s, pytest.raises(ValueError, match="'deals'"):
        faceted_search(s, "laptop", facets={"deals": cheap}, filters={"deals": "nope"})


def test_facet_maptype_does_not_break_counts(ix: Index) -> None:
    listed = sorting.FieldFacet("brand", maptype=sorting.OrderedList)
    with ix.searcher() as s:
        res = faceted_search(s, "laptop", facets={"brand": listed})
        assert res.facets["brand"] == {"acme": 2, "zeta": 2}
        assert listed.maptype is sorting.OrderedList
