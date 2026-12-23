"""STD-4: hit explanation, hybrid ranks, hit detail panel and the comparison page."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")

from nicegui.testing import user_simulation

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern import SearchApplication
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.searching.parsing import QueryTooCostlyError
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider
from whoosh_ng_studio import LocalBackend, UnknownIndexError, build_root
from whoosh_ng_studio.query import QueryRequest, explain_hit, run_query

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


# -- explain_hit / backend.explain --------------------------------------------------


def test_lexical_hit_is_explained(semantic_backend: LocalBackend) -> None:
    request = QueryRequest("python")
    hit = semantic_backend.query("sem", request).hits[0]
    assert hit.docnum is not None
    explanation = semantic_backend.explain("sem", request, hit)
    assert explanation is not None
    assert explanation.doc_id == hit.doc_id
    assert explanation.lexical is not None


def test_hybrid_hit_is_explained_with_fusion(semantic_backend: LocalBackend) -> None:
    request = QueryRequest("search", mode="hybrid")
    hit = semantic_backend.query("sem", request).hits[0]
    explanation = semantic_backend.explain("sem", request, hit)
    assert explanation is not None
    assert explanation.doc_id == hit.doc_id
    assert explanation.fusion is not None


def test_vector_hit_has_no_explanation(semantic_backend: LocalBackend) -> None:
    request = QueryRequest("anything", mode="vector")
    hit = semantic_backend.query("sem", request).hits[0]
    assert semantic_backend.explain("sem", request, hit) is None


def test_lexical_hit_without_docnum_has_no_explanation(application: SearchApplication) -> None:
    request = QueryRequest("python")
    hit = run_query(application, request).hits[0]
    assert explain_hit(application, request, replace_docnum(hit)) is None


def replace_docnum(hit: Any) -> Any:
    from dataclasses import replace

    return replace(hit, docnum=None)


def test_explain_refuses_costly_query(semantic_backend: LocalBackend) -> None:
    hit = semantic_backend.query("sem", QueryRequest("python")).hits[0]
    for mode in ("lexical", "hybrid"):
        with pytest.raises(QueryTooCostlyError):
            semantic_backend.explain("sem", QueryRequest("*arch", mode=mode), hit)  # type: ignore[arg-type]


def test_explain_unknown_index(semantic_backend: LocalBackend) -> None:
    hit = semantic_backend.query("sem", QueryRequest("python")).hits[0]
    with pytest.raises(UnknownIndexError):
        semantic_backend.explain("nope", QueryRequest("python"), hit)


# -- hybrid ranks ---------------------------------------------------------------------


def test_hybrid_ranks_match_engine_channels(application: SearchApplication) -> None:
    request = QueryRequest("search", mode="hybrid", limit=4)
    hits = run_query(application, request).hits
    fused = application.hybrid_search(
        "search", limit=4, offset=0, method="rrf", alpha=0.5, fields=None, group="and"
    )
    assert [h.doc_id for h in hits] == [r.doc_id for r in fused]
    for hit, result in zip(hits, fused, strict=True):
        assert hit.ranks == {n: c.rank for n, c in result.channels.items()}
        assert hit.scores == {n: c.score for n, c in result.channels.items()}


def test_stage_absent_from_scores_is_absent_from_ranks(application: SearchApplication) -> None:
    hits = run_query(application, QueryRequest("python", mode="hybrid", limit=4)).hits
    missing = [h for h in hits if "lexical" not in h.scores]
    assert missing  # doc2 / doc4 do not contain "python"
    for hit in hits:
        assert set(hit.ranks) == set(hit.scores)
    assert all("lexical" not in h.ranks for h in missing)


# -- query page -----------------------------------------------------------------------


async def _search(user: Any, text: str) -> None:
    user.find(marker="query-input").type(text)
    user.find(marker="run").click()
    await user.should_see(marker="hits")


async def test_picking_a_lexical_hit_shows_detail_and_explanation(
    semantic_backend: LocalBackend,
) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/query/sem")
        await _search(user, "python")
        await user.should_not_see(marker="detail")
        user.find(marker="detail-select").elements.pop().value = 1
        await user.should_see(marker="detail")
        await user.should_see(marker="channels")
        await user.should_see(marker="explanation")


async def test_picking_a_vector_hit_shows_no_explanation(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/query/sem")
        user.find(marker="mode").elements.pop().set_value("vector")
        await _search(user, "anything")
        user.find(marker="detail-select").elements.pop().value = 1
        await user.should_see(marker="detail")
        await user.should_see(marker="no-explanation")
        await user.should_not_see(marker="explanation")


async def test_hybrid_detail_lists_missing_stage_as_not_found(
    semantic_backend: LocalBackend,
) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/query/sem")
        user.find(marker="mode").elements.pop().set_value("hybrid")
        await _search(user, "python")
        hits = user.find(marker="hits").elements.pop().rows
        by_rank = {r["doc_id"]: r["rank"] for r in hits}
        user.find(marker="detail-select").elements.pop().value = by_rank["doc2"]
        await user.should_see(marker="channels")
        rows = user.find(marker="channels").elements.pop().rows
        assert {r["stage"]: r["score"] for r in rows}["Score lexical"] == "non trouvé"


# -- compare page ---------------------------------------------------------------------


async def test_compare_page_shows_both_strategies(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/compare")
        await user.should_see(marker="nav-compare")
        await user.should_see(marker="left")
        await user.should_see(marker="right")
        assert user.find(marker="left-mode").elements.pop().value == "lexical"
        assert user.find(marker="right-mode").elements.pop().value == "hybrid"
        assert not user.find(marker="right-mode").elements.pop().props.get("disable")


async def test_compare_empty_query_asks_for_one(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/compare/sem")
        user.find(marker="run").click()
        await user.should_see(marker="no-query")


async def test_compare_runs_both_sides(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/compare/sem")
        user.find(marker="query-input").type("search")
        user.find(marker="run").click()
        await user.should_see(marker="left-hits")
        await user.should_see(marker="right-hits")


async def test_compare_plain_index_disables_modes(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare/books")
        for side in ("left", "right"):
            assert user.find(marker=f"{side}-mode").elements.pop().props.get("disable")
        assert user.find(marker="right-mode").elements.pop().value == "lexical"
        user.find(marker="query-input").type("document")
        user.find(marker="run").click()
        await user.should_see(marker="left-hits")
    backend.close()


async def test_compare_no_hits_on_either_side(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare/books")
        user.find(marker="query-input").type("zzzzzz")
        user.find(marker="run").click()
        await user.should_see(marker="left-empty")
        await user.should_see(marker="right-empty")
    backend.close()


async def test_compare_costly_query(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare/books")
        user.find(marker="query-input").type("*ment")
        user.find(marker="run").click()
        await user.should_see(marker="too-costly")
    backend.close()


async def test_compare_unknown_index(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare/nope")
        await user.should_see(marker="not-found")
        await user.should_not_see(marker="query-input")
    backend.close()


async def test_compare_without_index() -> None:
    backend = LocalBackend.from_paths([])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare")
        await user.should_see(marker="empty")
    backend.close()


async def test_compare_index_select_present(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/compare")
        await user.should_see(marker="index-select")
    backend.close()


async def test_compare_rank_on_the_other_side(semantic_backend: LocalBackend) -> None:
    async with user_simulation(build_root(semantic_backend)) as user:
        await user.open("/compare/sem")
        user.find(marker="right-mode").elements.pop().set_value("lexical")
        user.find(marker="right-group").elements.pop().set_value("or")
        user.find(marker="query-input").type("python java")
        user.find(marker="run").click()
        await user.should_see(marker="left-hits")
        left = {r["doc_id"]: r["other"] for r in user.find(marker="left-hits").elements.pop().rows}
        right = {
            r["doc_id"]: r["other"] for r in user.find(marker="right-hits").elements.pop().rows
        }
        assert set(left) < set(right)
        assert all(isinstance(v, int) for v in left.values())
        assert "absent" in right.values()
        assert all(right[d] != "absent" for d in left)
