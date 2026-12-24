"""Query Studio engine side: facets, filters, matched terms, filtered explanations."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")

from whoosh.fields import BOOLEAN, ID, KEYWORD, NUMERIC, STORED, TEXT, Schema
from whoosh.index import Index, create_in
from whoosh_modern import SearchApplication
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider
from whoosh_ng_studio.query import (
    FACET_VALUES,
    QueryRequest,
    explain_hit,
    facet_fields,
    run_query,
)

SCHEMA = Schema(
    id=ID(stored=True, unique=True),
    title=TEXT(stored=True),
    color=KEYWORD(stored=True),
    shape=KEYWORD(stored=True),
    active=BOOLEAN(stored=True),
    year=NUMERIC(stored=True),
)
DOCS = [
    {"id": "a", "title": "python book", "color": "red", "shape": "round", "active": True},
    {"id": "b", "title": "python guide", "color": "red", "shape": "square", "active": True},
    {"id": "c", "title": "python tips", "color": "blue", "shape": "round", "active": False},
    {"id": "d", "title": "java book", "color": "green", "shape": "round", "active": True},
    {"id": "e", "title": "python more", "color": "red", "shape": "round", "active": True},
]


def _build(path: Path, schema: Schema, docs: list[dict[str, Any]]) -> Index:
    path.mkdir(parents=True)
    ix = create_in(path, schema)
    with ix.writer() as writer:
        for doc in docs:
            writer.add_document(**doc)
    return ix


@pytest.fixture
def ix(tmp_path: Path) -> Iterator[Index]:
    index = _build(tmp_path / "ix", SCHEMA, DOCS)
    yield index
    index.close()


def _ids(results: Any) -> set[str]:
    return {h.doc_id for h in results.hits}


# -- facet_fields -----------------------------------------------------------------


def test_facet_fields_keeps_indexed_keyword_and_boolean_only(tmp_path: Path) -> None:
    schema = Schema(
        id=ID(stored=True, unique=True),
        tag=KEYWORD(stored=True),
        sku=KEYWORD(unique=True),
        hidden=STORED,
        flag=BOOLEAN,
        title=TEXT,
    )
    index = _build(tmp_path / "f", schema, [{"id": "1", "tag": "a"}])
    assert sorted(facet_fields(index)) == ["flag", "tag"]
    index.close()


# -- filters ----------------------------------------------------------------------


def test_filter_values_of_one_field_are_alternatives(ix: Index) -> None:
    request = QueryRequest("python", filters=(("color", "red"), ("color", "blue")))
    assert _ids(run_query(ix, request)) == {"a", "b", "c", "e"}


def test_filter_fields_are_all_required(ix: Index) -> None:
    request = QueryRequest("python", filters=(("color", "red"), ("shape", "round")))
    assert _ids(run_query(ix, request)) == {"a", "e"}


def test_filter_on_boolean_and_total(ix: Index) -> None:
    results = run_query(ix, QueryRequest("python", filters=(("active", "f"),)))
    assert _ids(results) == {"c"}
    assert results.total == 1


def test_filter_on_a_non_facet_field_is_refused(ix: Index) -> None:
    for name in ("title", "id", "nope"):
        with pytest.raises(ValueError, match="not a facet field"):
            run_query(ix, QueryRequest("python", filters=((name, "x"),)))


def test_vector_mode_refuses_filters() -> None:
    with pytest.raises(ValueError, match="facet filters"):
        QueryRequest("x", mode="vector", filters=(("color", "red"),))


# -- facets -----------------------------------------------------------------------


def test_facets_count_every_match_most_frequent_first(ix: Index) -> None:
    results = run_query(ix, QueryRequest("python", limit=1))  # counts ignore paging
    assert results.facets["color"] == [("red", 3), ("blue", 1)]
    assert results.facets["shape"] == [("round", 3), ("square", 1)]
    assert set(results.facets) == {"color", "shape", "active"}


def test_facets_follow_the_filters(ix: Index) -> None:
    results = run_query(ix, QueryRequest("python", filters=(("shape", "square"),)))
    assert results.facets["color"] == [("red", 1)]
    # Disjunctive: the filtered field keeps its other values.
    assert results.facets["shape"] == [("round", 3), ("square", 1)]


def test_each_field_counts_with_the_other_fields_filters(ix: Index) -> None:
    request = QueryRequest("python", filters=(("color", "red"), ("shape", "round")))
    results = run_query(ix, request)
    assert {h.doc_id for h in results.hits} == {"a", "e"}
    assert results.facets["color"] == [("red", 2), ("blue", 1)]
    assert results.facets["shape"] == [("round", 2), ("square", 1)]


def test_facets_are_empty_without_facet_field(tmp_path: Path) -> None:
    index = _build(
        tmp_path / "n", Schema(id=ID(stored=True), t=TEXT(stored=True)), [{"id": "1", "t": "a"}]
    )
    assert run_query(index, QueryRequest("a")).facets == {}
    index.close()


def test_facet_values_are_capped_and_ties_sorted(tmp_path: Path) -> None:
    schema = Schema(id=ID(stored=True), tag=KEYWORD(stored=True), t=TEXT(stored=True))
    docs = [{"id": str(i), "tag": f"v{i:02d}", "t": "item"} for i in range(FACET_VALUES + 5)]
    docs += [{"id": "extra", "tag": "v24", "t": "item"}]
    index = _build(tmp_path / "c", schema, docs)
    values = run_query(index, QueryRequest("item", limit=1)).facets["tag"]
    assert len(values) == FACET_VALUES
    assert values[0] == ("v24", 2)
    assert [v for v, _ in values[1:]] == [f"v{i:02d}" for i in range(FACET_VALUES - 1)]
    index.close()


# -- matched terms ----------------------------------------------------------------


def test_hits_say_which_field_matched_which_term(ix: Index) -> None:
    results = run_query(ix, QueryRequest("python red", group="or", fields=("title", "color")))
    by_id = {h.doc_id: h.matched for h in results.hits}
    assert by_id["a"] == {"title": ["python"], "color": ["red"]}
    assert by_id["c"] == {"title": ["python"]}
    assert "d" not in by_id


# -- explain with filters ---------------------------------------------------------


def test_explain_rank_matches_the_filtered_results(ix: Index) -> None:
    request = QueryRequest("python", filters=(("color", "blue"),))
    results = run_query(ix, request)
    assert [h.doc_id for h in results.hits] == ["c"]
    explanation = explain_hit(ix, request, results.hits[0])
    assert explanation is not None
    assert explanation.rank == 0  # unfiltered, "c" would not be first
    assert explanation.lexical_tree is not None


# -- hybrid -----------------------------------------------------------------------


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
def application(tmp_path: Path) -> Iterator[SearchApplication]:
    provider = NumpyProvider()
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path / "app")),
        vector_provider=provider,
        embedding_provider=_Embedder(),
    )
    app.build()
    provider.add([(d["id"], [1.0, i / 10]) for i, d in enumerate(DOCS)])
    yield app
    app.close()


def test_hybrid_applies_the_filter_and_counts_facets(application: SearchApplication) -> None:
    request = QueryRequest("python", mode="hybrid", limit=10, filters=(("color", "red"),))
    results = run_query(application, request)
    assert results.hits
    assert _ids(results) <= {"a", "b", "e"}
    assert results.facets["color"] == [("red", 3), ("blue", 1)]
    assert results.facets["shape"] == [("round", 2), ("square", 1)]
    assert results.total is None
    # "Trouvé dans" for fused hits: the lexical terms each hit matched.
    for hit in results.hits:
        assert hit.docnum is not None
        assert hit.matched == {"title": ["python"]}
