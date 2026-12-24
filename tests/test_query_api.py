"""Query API for Search Studio (STD-3): query limits, vector-only search,
hybrid paging and sorting over HTTP."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

import pytest

pytest.importorskip("numpy")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from whoosh.fields import ID, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_fastapi import create_app
from whoosh_modern import SearchApplication
from whoosh_modern.searching.hybrid import VectorResult
from whoosh_modern.searching.parsing import (
    QueryLimits,
    QueryTooCostlyError,
    check_query,
    parse_query,
)
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    {"id": "doc1", "title": "python search", "content": "python is great"},
    {"id": "doc2", "title": "java search", "content": "java is verbose"},
    {"id": "doc3", "title": "python java", "content": "both languages"},
    {"id": "doc4", "title": "rust search", "content": "systems language"},
]
VECTORS = {"doc1": [1.0, 0.0], "doc2": [0.0, 1.0], "doc3": [0.707, 0.707], "doc4": [0.6, 0.8]}
SCHEMA = Schema(id=ID(stored=True), title=TEXT(stored=True), content=TEXT(stored=True))


class _Source:
    name = "fake"

    def discover_schema(self) -> Schema:
        return SCHEMA

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter(DOCS)

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        yield list(DOCS)

    def health_check(self) -> bool:
        return True


class _Embedder:
    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0]


@pytest.fixture
def application(tmp_path: Any) -> Iterator[SearchApplication]:
    provider = NumpyProvider()
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        vector_provider=provider,
        embedding_provider=_Embedder(),
    )
    app.build()
    provider.add([*VECTORS.items(), ("ghost", [1.0, 0.01])])  # ghost: not in the index
    yield app
    app.close()


# -- query limits ---------------------------------------------------------------


def test_limits_refuse_leading_wildcards_by_default() -> None:
    with pytest.raises(QueryTooCostlyError, match="leading wildcard"):
        parse_query("*ing", SCHEMA, limits=QueryLimits())
    assert parse_query("*ing", SCHEMA, limits=QueryLimits(leading_wildcard=True))
    assert parse_query("pyth*", SCHEMA, limits=QueryLimits())  # a prefix is fine


def test_limits_bound_clauses_and_depth() -> None:
    with pytest.raises(QueryTooCostlyError, match="clauses"):
        parse_query("aa bb cc", SCHEMA, fields=["title"], limits=QueryLimits(max_clauses=2))
    nested = "aa AND (bb OR (cc AND (dd OR ee)))"
    with pytest.raises(QueryTooCostlyError, match="depth"):
        parse_query(nested, SCHEMA, fields=["title"], limits=QueryLimits(max_depth=3))
    assert parse_query(nested, SCHEMA, fields=["title"], limits=QueryLimits())


def test_limits_apply_to_query_objects_and_none_checks_nothing() -> None:
    from whoosh.query import Wildcard

    with pytest.raises(QueryTooCostlyError):
        check_query(Wildcard("title", "?x"), QueryLimits())
    assert parse_query(Wildcard("title", "*x"), SCHEMA) is not None


def test_query_too_costly_is_a_value_error() -> None:
    assert issubclass(QueryTooCostlyError, ValueError)


# -- vector-only search -----------------------------------------------------------


def test_vector_search_embeds_the_query_and_skips_unknown_ids(
    application: SearchApplication,
) -> None:
    results = application.vector_search("anything", limit=3)
    assert all(isinstance(r, VectorResult) for r in results)
    # ghost ranks 2nd in the provider but is not in the index.
    assert [r.doc_id for r in results] == ["doc1", "doc3"]
    assert [r.rank for r in results] == [0, 2]
    assert results[0].score == pytest.approx(1.0)
    assert results[0].fields["title"] == "python search"


def test_vector_search_with_vector_and_offset(application: SearchApplication) -> None:
    results = application.vector_search(query_vector=[0.0, 1.0], limit=2, offset=1)
    assert [(r.doc_id, r.rank) for r in results] == [("doc4", 1), ("doc3", 2)]


def test_vector_search_errors(application: SearchApplication, tmp_path: Any) -> None:
    with pytest.raises(ValueError, match="limit"):
        application.vector_search("x", limit=0)
    no_vectors = SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path / "b")))
    no_vectors.build()
    try:
        with pytest.raises(RuntimeError, match="vector provider"):
            no_vectors.vector_search("x")
    finally:
        no_vectors.close()
    no_embedder = SearchApplication(
        source=_Source(), storage=FileStorage(str(tmp_path / "c")), vector_provider=NumpyProvider()
    )
    no_embedder.build()
    try:
        with pytest.raises(ValueError, match="query_vector"):
            no_embedder.vector_search("x")
    finally:
        no_embedder.close()


# -- hybrid paging ------------------------------------------------------------------


def test_hybrid_offset_pages_with_global_ranks(application: SearchApplication) -> None:
    full = application.hybrid_search("search", method="rrf", limit=4)
    page = application.hybrid_search("search", method="rrf", limit=2, offset=2)
    assert [r.doc_id for r in page] == [r.doc_id for r in full[2:4]]
    assert [r.rank for r in page] == [2, 3]
    explained = application.hybrid_search_explained("search", method="rrf", limit=2, offset=2)
    assert [r.doc_id for r, _ in explained] == [r.doc_id for r in page]
    with pytest.raises(ValueError, match="offset"):
        application.hybrid_search("search", offset=-1)


# -- HTTP ---------------------------------------------------------------------------


def _sortable_index() -> Any:
    ix = RamStorage().create_index(
        Schema(
            id=ID(stored=True), title=TEXT(stored=True), year=NUMERIC(stored=True, sortable=True)
        )
    )
    with ix.writer() as writer:
        for i, year in enumerate([2003, 2001, 2002]):
            writer.add_document(id=str(i), title="python book", year=year)
    return ix


def test_http_sort_by_sortable_field() -> None:
    client = TestClient(create_app(_sortable_index()))
    body = {"q": "python", "sort": [{"field": "year", "reverse": True}]}
    hits = client.post("/api/v1/search", json=body).json()["hits"]
    assert [h["fields"]["year"] for h in hits] == [2003, 2002, 2001]
    faceted = client.post("/api/v1/search", json={**body, "facets": ["id"]}).json()
    assert [h["fields"]["year"] for h in faceted["hits"]] == [2003, 2002, 2001]


@pytest.mark.parametrize("field", ["title", "nope"])
def test_http_sort_by_unsortable_field_is_422(field: str) -> None:
    client = TestClient(create_app(_sortable_index()))
    response = client.post("/api/v1/search", json={"q": "python", "sort": [{"field": field}]})
    assert response.status_code == 422


def test_http_query_limits_only_when_asked() -> None:
    open_client = TestClient(create_app(_sortable_index()))
    assert open_client.post("/api/v1/search", json={"q": "*thon"}).status_code == 200
    client = TestClient(create_app(_sortable_index(), query_limits=QueryLimits()))
    for body in ({"q": "*thon"}, {"q": "*thon", "facets": ["id"]}):
        response = client.post("/api/v1/search", json=body)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "query_too_costly"


def test_http_hybrid_offset_and_limits(application: SearchApplication) -> None:
    client = TestClient(
        create_app(application.index, application=application, query_limits=QueryLimits())
    )
    body = {"q": "search", "method": "rrf", "limit": 2, "offset": 2}
    data = client.post("/api/v1/hybrid-search", json=body).json()
    assert data["offset"] == 2
    assert [h["rank"] for h in data["hits"]] == [2, 3]
    costly = client.post("/api/v1/hybrid-search", json={"q": "*arch"})
    assert costly.status_code == 400
    assert costly.json()["error"]["code"] == "query_too_costly"
    assert client.post("/api/v1/hybrid-search", json={"q": "x", "offset": -1}).status_code == 422
