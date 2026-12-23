"""Query Studio: QueryRequest, run_query, LocalBackend.query and the query page."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")

from nicegui.testing import user_simulation

from whoosh.fields import ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.index import create_in
from whoosh_modern import SearchApplication
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.searching.parsing import QueryTooCostlyError
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider
from whoosh_ng_studio import LocalBackend, UnknownIndexError, build_root
from whoosh_ng_studio.query import (
    MAX_LIMIT,
    Capabilities,
    QueryRequest,
    capabilities,
    run_query,
)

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
def application(tmp_path: Path) -> Iterator[SearchApplication]:
    provider = NumpyProvider()
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path / "app")),
        vector_provider=provider,
        embedding_provider=_Embedder(),
    )
    app.build()
    provider.add(list(VECTORS.items()))
    yield app
    app.close()


@pytest.fixture
def semantic_backend(application: SearchApplication) -> LocalBackend:
    hub = SearchHub()
    hub.register("sem", application)
    return LocalBackend(hub)


@pytest.fixture
def sortable_dir(tmp_path: Path) -> Path:
    path = tmp_path / "years"
    path.mkdir()
    ix = create_in(
        path,
        Schema(
            id=ID(stored=True),
            title=TEXT(stored=True),
            year=NUMERIC(stored=True, sortable=True),
        ),
    )
    with ix.writer() as writer:
        for i, year in enumerate([2003, 2001, 2002]):
            writer.add_document(id=str(i), title="python book", year=year)
    ix.close()
    return tmp_path


# -- QueryRequest -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"mode": "fuzzy"}, "unknown mode"),
        ({"limit": 0}, "limit"),
        ({"limit": MAX_LIMIT + 1}, "limit"),
        ({"offset": -1}, "offset"),
        ({"alpha": 1.5}, "alpha"),
        ({"alpha": -0.1}, "alpha"),
    ],
)
def test_request_rejects_out_of_range_values(kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        QueryRequest("x", **kwargs)


def test_request_accepts_the_bounds() -> None:
    QueryRequest("x", limit=1, alpha=0.0)
    QueryRequest("x", limit=MAX_LIMIT, alpha=1.0, offset=0)


# -- capabilities -----------------------------------------------------------------


def test_plain_index_has_no_capabilities(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    caps = backend.capabilities("books")
    assert caps == Capabilities()
    assert not caps.semantic
    backend.close()


def test_application_capabilities(application: SearchApplication) -> None:
    caps = capabilities(application)
    assert (caps.vector, caps.embed, caps.rerank) == (True, True, False)
    assert caps.semantic


def test_semantic_needs_both_vector_and_embed() -> None:
    assert not Capabilities(vector=True).semantic
    assert not Capabilities(embed=True).semantic


def test_backend_unknown_index_raises(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    with pytest.raises(UnknownIndexError):
        backend.capabilities("nope")
    with pytest.raises(UnknownIndexError):
        backend.query("nope", QueryRequest("document"))
    backend.close()


# -- lexical ----------------------------------------------------------------------


def test_lexical_query_returns_ranked_hits_with_total(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    results = backend.query("news", QueryRequest("document", limit=5))
    assert results.total == 1200
    assert [h.rank for h in results.hits] == [0, 1, 2, 3, 4]
    assert all(set(h.scores) == {"lexical"} for h in results.hits)
    assert all(h.doc_id == h.fields["id"] for h in results.hits)
    assert "document" in results.parsed
    backend.close()


def test_lexical_paging_keeps_global_ranks(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    first = backend.query("news", QueryRequest("document", limit=4))
    page = backend.query("news", QueryRequest("document", limit=2, offset=2))
    assert [h.rank for h in page.hits] == [2, 3]
    assert [h.doc_id for h in page.hits] == [h.doc_id for h in first.hits[2:4]]
    backend.close()


def test_lexical_no_match_is_empty(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    results = backend.query("books", QueryRequest("zzzzzz"))
    assert (results.hits, results.total) == ([], 0)
    backend.close()


def test_group_and_requires_every_term_or_any(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    both = backend.query("books", QueryRequest("document zzzzzz", group="and"))
    any_ = backend.query("books", QueryRequest("document zzzzzz", group="or"))
    assert both.total == 0
    assert any_.total == 3
    backend.close()


def test_fields_restrict_unprefixed_terms(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    results = backend.query("books", QueryRequest("document", fields=("title",)))
    assert results.total == 3
    assert "title:document" in results.parsed
    backend.close()


def test_sort_by_sortable_field(sortable_dir: Path) -> None:
    backend = LocalBackend.from_paths([sortable_dir])
    asc = backend.query("years", QueryRequest("python", sort_field="year"))
    desc = backend.query("years", QueryRequest("python", sort_field="year", sort_reverse=True))
    assert [h.fields["year"] for h in asc.hits] == [2001, 2002, 2003]
    assert [h.fields["year"] for h in desc.hits] == [2003, 2002, 2001]
    backend.close()


@pytest.mark.parametrize("field", ["title", "nope"])
def test_sort_by_unsortable_field_is_refused(sortable_dir: Path, field: str) -> None:
    backend = LocalBackend.from_paths([sortable_dir])
    with pytest.raises(ValueError, match="not a sortable field"):
        backend.query("years", QueryRequest("python", sort_field=field))
    backend.close()


def test_costly_query_is_refused(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    with pytest.raises(QueryTooCostlyError, match="leading wildcard"):
        backend.query("books", QueryRequest("*ment"))
    assert backend.query("books", QueryRequest("docu*")).total == 3  # a prefix is fine
    backend.close()


@pytest.mark.parametrize("mode", ["vector", "hybrid"])
def test_semantic_modes_refused_on_a_plain_index(indexes_dir: Path, mode: str) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    with pytest.raises(ValueError, match="needs a SearchApplication"):
        backend.query("books", QueryRequest("document", mode=mode))  # type: ignore[arg-type]
    backend.close()


def test_run_query_on_a_bare_index(indexes_dir: Path) -> None:
    from whoosh.index import open_dir

    ix = open_dir(indexes_dir / "books")
    assert run_query(ix, QueryRequest("document")).total == 3
    ix.close()


# -- application: lexical, vector, hybrid -----------------------------------------


def test_application_lexical(semantic_backend: LocalBackend) -> None:
    results = semantic_backend.query("sem", QueryRequest("python", fields=("title",)))
    assert results.total == 2
    assert {h.doc_id for h in results.hits} == {"doc1", "doc3"}
    assert all(set(h.scores) == {"lexical"} for h in results.hits)


def test_vector_mode_ranks_by_similarity(semantic_backend: LocalBackend) -> None:
    results = semantic_backend.query("sem", QueryRequest("anything", mode="vector", limit=3))
    assert results.total is None
    assert [h.doc_id for h in results.hits] == ["doc1", "doc3", "doc4"]
    assert [h.rank for h in results.hits] == [0, 1, 2]
    assert all(set(h.scores) == {"vector"} for h in results.hits)
    assert results.hits[0].scores["vector"] == pytest.approx(1.0)
    assert results.hits[0].fields["title"] == "python search"


def test_vector_mode_pages(semantic_backend: LocalBackend) -> None:
    results = semantic_backend.query(
        "sem", QueryRequest("anything", mode="vector", limit=2, offset=1)
    )
    assert [(h.doc_id, h.rank) for h in results.hits] == [("doc3", 1), ("doc4", 2)]


@pytest.mark.parametrize("method", ["rrf", "weighted"])
def test_hybrid_mode_gives_the_stage_scores(semantic_backend: LocalBackend, method: str) -> None:
    request = QueryRequest("search", mode="hybrid", method=method, limit=4)  # type: ignore[arg-type]
    results = semantic_backend.query("sem", request)
    assert results.total is None
    assert results.hits
    assert [h.rank for h in results.hits] == list(range(len(results.hits)))
    assert all("fusion" in h.scores for h in results.hits)
    assert all(set(h.scores) <= {"fusion", "lexical", "vector"} for h in results.hits)
    assert all(set(h.ranks) == set(h.scores) for h in results.hits)
    assert {h.doc_id for h in results.hits} <= {"doc1", "doc2", "doc3", "doc4"}


def test_hybrid_offset_gives_global_ranks(semantic_backend: LocalBackend) -> None:
    full = semantic_backend.query("sem", QueryRequest("search", mode="hybrid", limit=4))
    page = semantic_backend.query("sem", QueryRequest("search", mode="hybrid", limit=2, offset=2))
    assert [h.rank for h in page.hits] == [2, 3]
    assert [h.doc_id for h in page.hits] == [h.doc_id for h in full.hits[2:4]]


def test_hybrid_costly_query_is_refused(semantic_backend: LocalBackend) -> None:
    with pytest.raises(QueryTooCostlyError):
        semantic_backend.query("sem", QueryRequest("*arch", mode="hybrid"))


# -- page -------------------------------------------------------------------------


async def test_nav_and_index_page_link_to_query(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/index/books")
        await user.should_see(marker="nav-query")
        await user.should_see(marker="query-link")
        user.find(marker="query-link").click()
        await user.should_see(marker="query-input")
    backend.close()


async def test_query_page_runs_a_lexical_search(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/news")
        await user.should_not_see(marker="hits")
        user.find(marker="query-input").type("document")
        user.find(marker="run").click()
        await user.should_see(marker="hits")
        rows = user.find(marker="hits").elements.pop().rows
        assert [r["rank"] for r in rows] == list(range(1, 11))
        assert all(r["lexical"] for r in rows)
        assert all(r["f_id"] == r["doc_id"] for r in rows)
        await user.should_see("1\u202f200 résultats")
        await user.should_see("1–10")
    backend.close()


async def test_query_page_pages_forward_and_back(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/news")
        user.find(marker="query-input").type("document")
        user.find(marker="run").click()
        await user.should_see(marker="hits")
        user.find(marker="next").click()
        await user.should_see("11–20")
        rows = user.find(marker="hits").elements.pop().rows
        assert rows[0]["rank"] == 11
        user.find(marker="previous").click()
        await user.should_see("1–10")
    backend.close()


async def test_query_page_defaults_to_the_first_index(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query")
        user.find(marker="query-input").type("document")
        user.find(marker="run").click()
        await user.should_see("3 résultats")
    backend.close()


async def test_query_page_without_text_asks_for_a_query(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/books")
        user.find(marker="run").click()
        await user.should_see(marker="no-query")
    backend.close()


async def test_query_page_without_match(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/books")
        user.find(marker="query-input").type("zzzzzz")
        user.find(marker="run").click()
        await user.should_see(marker="no-hits")
        await user.should_not_see(marker="hits")
    backend.close()


async def test_query_page_shows_too_costly_query(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/books")
        user.find(marker="query-input").type("*ment")
        user.find(marker="run").click()
        await user.should_see(marker="too-costly")
        await user.should_see("Requête trop coûteuse")
    backend.close()


async def test_query_page_unknown_index(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/nope")
        await user.should_see(marker="not-found")
        await user.should_not_see(marker="query-input")
    backend.close()


async def test_query_page_without_index(tmp_path: Path) -> None:
    backend = LocalBackend(SearchHub())
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query")
        await user.should_see(marker="empty")
    backend.close()


async def test_query_page_disables_semantic_modes_on_a_plain_index(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/books")
        await user.should_see("n'a pas de vecteurs ni d'embedder")
        assert user.find(marker="mode").elements.pop().props.get("disable")
    backend.close()


async def test_query_page_runs_a_vector_search(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/query/sem")
        assert not user.find(marker="mode").elements.pop().props.get("disable")
        user.find(marker="mode").elements.pop().set_value("vector")
        user.find(marker="query-input").type("anything")
        user.find(marker="run").click()
        await user.should_see(marker="hits")
        rows = user.find(marker="hits").elements.pop().rows
        assert [r["doc_id"] for r in rows] == ["doc1", "doc3", "doc4", "doc2"]
        assert rows[0]["vector"] == "1,0000"
        assert "lexical" not in rows[0]


def test_default_fields_include_keyword_fields(tmp_path: Path) -> None:
    ix = create_in(tmp_path, Schema(id=ID(stored=True), auteur=KEYWORD(stored=True), titre=TEXT))
    with ix.writer() as writer:
        writer.add_document(id="0", auteur="Stendhal", titre="Le Rouge et le Noir")
    backend = LocalBackend.from_paths([tmp_path])
    results = backend.query(tmp_path.name, QueryRequest("Stendhal"))
    assert [h.doc_id for h in results.hits] == ["0"]
    assert "auteur:Stendhal" in results.parsed
