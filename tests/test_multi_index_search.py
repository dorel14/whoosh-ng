"""Tests for MultiIndexSearcher and the shared query parsing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh.query import Term
from whoosh_modern import SearchApplication
from whoosh_modern.searching.multi import MultiIndexSearcher
from whoosh_modern.searching.parsing import default_search_fields, parse_query
from whoosh_modern.storage import FileStorage


def _index(schema: Schema, docs: list[dict[str, Any]]) -> Index:
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for doc in docs:
            writer.add_document(**doc)
    return ix


@pytest.fixture
def products() -> Index:
    schema = Schema(sku=ID(stored=True), name=TEXT(stored=True), description=TEXT)
    return _index(
        schema,
        [
            {"sku": "p1", "name": "iphone case", "description": "red case for the iphone"},
            {"sku": "p2", "name": "iphone charger", "description": "fast charger"},
            {"sku": "p3", "name": "laptop bag", "description": "black bag"},
        ],
    )


@pytest.fixture
def docs() -> Index:
    schema = Schema(path=ID(stored=True), title=TEXT(stored=True), body=TEXT(stored=True))
    return _index(
        schema,
        [
            {"path": "d1", "title": "iphone setup", "body": "how to set up an iphone"},
            {"path": "d2", "title": "returns", "body": "return a product"},
        ],
    )


def _keys(results: Any) -> list[tuple[str, str]]:
    return [(hit.index, hit.fields.get("sku") or hit.fields.get("path")) for hit in results]


# -- parsing -------------------------------------------------------------------


def test_default_search_fields_prefers_text() -> None:
    schema = Schema(id=ID, author=TEXT, body=TEXT, tags=KEYWORD)
    assert default_search_fields(schema) == ["author", "body"]


def test_default_search_fields_without_text() -> None:
    schema = Schema(id=ID, tags=KEYWORD, n=NUMERIC(stored=True))
    assert default_search_fields(schema) == ["id", "n", "tags"]


def test_parse_query_searches_every_text_field(products: Index) -> None:
    q = parse_query("fast", products.schema)
    with products.searcher() as searcher:
        assert [hit["sku"] for hit in searcher.search(q)] == ["p2"]


def test_parse_query_keeps_query_objects(products: Index) -> None:
    q = Term("name", "iphone")
    assert parse_query(q, products.schema) is q


def test_parse_query_with_explicit_fields(products: Index) -> None:
    q = parse_query("red", products.schema, ["name"])
    with products.searcher() as searcher:
        assert len(searcher.search(q)) == 0


# -- fusion --------------------------------------------------------------------


def test_rrf_interleaves_by_rank(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search("iphone", limit=None)
    assert results.fusion == "rrf"
    assert results.counts == {"products": 2, "docs": 1}
    assert results.total == 3
    # Rank 1 of each index ties at 1/61: broken by index name.
    assert [hit.index for hit in results][:2] == ["docs", "products"]
    assert results[0].score == pytest.approx(1 / 61)
    assert results[2].score == pytest.approx(1 / 62)
    assert [hit.rank for hit in results] == [0, 1, 2]
    assert results[2].index_rank == 1


def test_rrf_weights(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search("iphone", limit=None, weights={"products": 2.0})
    assert [hit.index for hit in results] == ["products", "products", "docs"]
    assert results[0].score == pytest.approx(2 / 61)


def test_minmax_fusion(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search("iphone", limit=None, fusion="minmax")
    scores = {(hit.index, hit.index_rank): hit.score for hit in results}
    assert scores[("docs", 0)] == pytest.approx(1.0)
    assert scores[("products", 0)] == pytest.approx(1.0)
    assert 0.0 <= scores[("products", 1)] <= 1.0


def test_raw_fusion_uses_raw_scores(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search("iphone", limit=None, fusion="raw", weights={"docs": 0.5})
    for hit in results:
        weight = 0.5 if hit.index == "docs" else 1.0
        assert hit.score == pytest.approx(hit.raw_score * weight)
    assert [h.score for h in results] == sorted((h.score for h in results), reverse=True)


def test_limit_and_per_index_limit(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    assert len(multi.search("iphone", limit=2)) == 2
    results = multi.search("iphone", limit=None, per_index_limit=1)
    assert len(results) == 2
    assert results.counts == {"products": 2, "docs": 1}


def test_indexes_subset_and_fields(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search("iphone", indexes=["docs"], fields={"docs": ["body"]})
    assert _keys(results) == [("docs", "d1")]


def test_query_object_on_index_without_field(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    results = multi.search(Term("name", "iphone"), limit=None)
    assert {hit.index for hit in results} == {"products"}
    assert results.counts["docs"] == 0
    assert not results.errors


def test_empty_index(products: Index) -> None:
    empty = RamStorage().create_index(Schema(title=TEXT(stored=True)))
    multi = MultiIndexSearcher({"products": products, "empty": empty})
    results = multi.search("iphone")
    assert results.counts["empty"] == 0
    assert len(results) == 2


def test_parallel_matches_sequential(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    sequential = multi.search("iphone", limit=None)
    parallel = multi.search("iphone", limit=None, parallel=True)
    assert [h.to_dict() for h in parallel] == [h.to_dict() for h in sequential]


class _Broken:
    schema = Schema(title=TEXT)

    def searcher(self) -> Any:
        raise OSError("disk gone")


@pytest.mark.parametrize("parallel", [False, True])
def test_failing_index_is_collected(products: Index, parallel: bool) -> None:
    multi = MultiIndexSearcher({"products": products, "broken": _Broken()})
    results = multi.search("iphone", parallel=parallel)
    assert isinstance(results.errors["broken"], OSError)
    assert "broken" not in results.counts
    assert len(results) == 2
    assert "disk gone" in results.to_dict()["errors"]["broken"]


@pytest.mark.parametrize("parallel", [False, True])
def test_failing_index_raises_on_request(products: Index, parallel: bool) -> None:
    multi = MultiIndexSearcher({"products": products, "broken": _Broken()})
    with pytest.raises(OSError, match="disk gone"):
        multi.search("iphone", on_error="raise", parallel=parallel)


def test_unknown_target_type() -> None:
    multi = MultiIndexSearcher({"bad": object()})
    results = multi.search("x")
    assert isinstance(results.errors["bad"], TypeError)


def test_validation_errors(products: Index) -> None:
    with pytest.raises(ValueError, match="at least one"):
        MultiIndexSearcher({})
    with pytest.raises(ValueError, match="rrf_k"):
        MultiIndexSearcher({"p": products}, rrf_k=0)
    multi = MultiIndexSearcher({"p": products})
    with pytest.raises(ValueError, match="fusion"):
        multi.search("x", fusion="sum")
    with pytest.raises(ValueError, match="on_error"):
        multi.search("x", on_error="ignore")
    with pytest.raises(ValueError, match="negative"):
        multi.search("x", weights={"p": -1})
    with pytest.raises(KeyError):
        multi.search("x", indexes=["nope"])
    with pytest.raises(KeyError):
        multi.search("x", weights={"nope": 1.0})


def test_to_dict_is_json(products: Index, docs: Index) -> None:
    multi = MultiIndexSearcher({"products": products, "docs": docs})
    data = multi.search("iphone").to_dict()
    json.dumps(data)
    assert data["total"] == 3
    assert data["hits"][0]["fields"]


# -- SearchApplication ---------------------------------------------------------


class _Source:
    def __init__(self, documents: list[dict[str, Any]]) -> None:
        self._documents = documents

    @property
    def name(self) -> str:
        return "tickets"

    def discover_schema(self) -> Schema:
        return Schema(author=TEXT(stored=True), body=TEXT(stored=True))

    def iter_documents(self) -> Any:
        return iter(self._documents)

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield self._documents

    def health_check(self) -> bool:
        return True


@pytest.fixture
def tickets(tmp_path: Path) -> SearchApplication:
    app = SearchApplication(
        source=_Source(
            [
                {"author": "ann", "body": "my iphone screen broke"},
                {"author": "bob", "body": "invoice question"},
            ]
        ),
        storage=FileStorage(str(tmp_path)),
    )
    app.build()
    return app


def test_application_target(products: Index, tickets: SearchApplication) -> None:
    multi = MultiIndexSearcher({"products": products, "tickets": tickets})
    results = multi.search("iphone", limit=None)
    assert results.counts == {"products": 2, "tickets": 1}
    ticket = next(hit for hit in results if hit.index == "tickets")
    assert ticket.fields["author"] == "ann"


def test_application_target_with_fields(tickets: SearchApplication) -> None:
    multi = MultiIndexSearcher({"tickets": tickets})
    assert len(multi.search("iphone", fields={"tickets": ["author"]})) == 0


def test_application_search_uses_every_text_field(tickets: SearchApplication) -> None:
    # Used to search only the alphabetically first field ("author").
    assert len(tickets.search("invoice")) == 1


def test_repeated_index_names_are_searched_once(docs: Index) -> None:
    results = MultiIndexSearcher({"docs": docs}).search("iphone", indexes=["docs", "docs"])
    assert _keys(results) == [("docs", "d1")]
    assert list(results.counts) == ["docs"]


# -- explain and facets --------------------------------------------------------


@pytest.fixture
def shops() -> dict[str, Index]:
    schema = Schema(sku=ID(stored=True), name=TEXT(stored=True), brand=KEYWORD)
    a = _index(
        schema,
        [
            {"sku": "a1", "name": "iphone case", "brand": "acme"},
            {"sku": "a2", "name": "iphone cable", "brand": "zeta"},
            {"sku": "a3", "name": "iphone stand", "brand": "acme"},
        ],
    )
    b = _index(
        schema,
        [
            {"sku": "b1", "name": "iphone case", "brand": "acme"},
            {"sku": "b2", "name": "laptop", "brand": "zeta"},
        ],
    )
    return {"a": a, "b": b}


def test_explain_matches_raw_scores(shops: dict[str, Index], docs: Index) -> None:
    results = MultiIndexSearcher({**shops, "docs": docs}).search("iphone", explain=True)
    assert len(results) == 5
    for hit in results:
        assert hit.explanation is not None
        assert hit.explanation.score == pytest.approx(hit.raw_score)
    data = json.loads(json.dumps(results.to_dict()))
    assert data["hits"][0]["explanation"]["score"] == pytest.approx(results[0].raw_score)


def test_no_explanation_by_default(shops: dict[str, Index]) -> None:
    results = MultiIndexSearcher(shops).search("iphone")
    assert all(hit.explanation is None for hit in results)
    assert "explanation" not in results.to_dict()["hits"][0]


def test_explain_application_target(tickets: SearchApplication) -> None:
    hit = MultiIndexSearcher({"tickets": tickets}).search("iphone", explain=True)[0]
    assert hit.explanation is not None
    assert hit.explanation.score == pytest.approx(hit.raw_score)


def test_facets_count_every_match(shops: dict[str, Index], docs: Index) -> None:
    multi = MultiIndexSearcher({**shops, "docs": docs})
    results = multi.search("iphone", limit=1, facets=["brand", "brand", "missing"])
    assert results.facets == {"brand": {"acme": 3, "zeta": 1}, "missing": {}}
    assert list(results.facets["brand"]) == ["acme", "zeta"]
    assert json.loads(json.dumps(results.to_dict()))["facets"]["brand"] == {"acme": 3, "zeta": 1}


def test_facets_on_application_target(tickets: SearchApplication) -> None:
    results = MultiIndexSearcher({"tickets": tickets}).search("iphone", facets=["author"])
    assert results.facets == {"author": {"ann": 1}}


def test_no_facets_by_default(shops: dict[str, Index]) -> None:
    assert MultiIndexSearcher(shops).search("iphone").facets == {}


def test_facets_keep_the_per_index_limit(shops: dict[str, Index]) -> None:
    results = MultiIndexSearcher(shops).search(
        "iphone", limit=None, per_index_limit=1, facets=["brand"]
    )
    assert results.counts == {"a": 3, "b": 1}
    assert [hit.index for hit in results] == ["a", "b"]
    assert results.facets["brand"] == {"acme": 3, "zeta": 1}


# -- filter and mask -------------------------------------------------------------


def test_per_index_filter(products: Index, docs: Index) -> None:
    searcher = MultiIndexSearcher({"products": products, "docs": docs})
    results = searcher.search("iphone", filter={"products": Term("sku", "p2")})
    # products is filtered to p2; docs has no filter.
    assert sorted(_keys(results)) == [("docs", "d1"), ("products", "p2")]


def test_one_filter_for_every_index(products: Index, docs: Index) -> None:
    searcher = MultiIndexSearcher({"products": products, "docs": docs})
    results = searcher.search("iphone", filter=Term("sku", "p1"))
    # docs has no sku field, so the shared filter leaves it empty.
    assert _keys(results) == [("products", "p1")]


def test_per_index_mask(products: Index, docs: Index) -> None:
    searcher = MultiIndexSearcher({"products": products, "docs": docs})
    results = searcher.search(
        "iphone", mask={"products": Term("sku", "p1"), "docs": Term("path", "d1")}
    )
    assert _keys(results) == [("products", "p2")]


def test_filter_unknown_index(products: Index) -> None:
    searcher = MultiIndexSearcher({"products": products})
    with pytest.raises(KeyError, match="nope"):
        searcher.search("iphone", filter={"nope": Term("sku", "p1")})


def test_per_index_mask_on_application(products: Index, tickets: SearchApplication) -> None:
    multi = MultiIndexSearcher({"products": products, "tickets": tickets})
    results = multi.search("iphone", limit=None, mask={"tickets": Term("author", "ann")})
    assert results.counts == {"products": 2, "tickets": 0}
