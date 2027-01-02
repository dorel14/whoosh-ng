"""Query page: matched fields, facet filters, filter chips and the hit summary."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import user_simulation

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.index import create_in
from whoosh_ng_studio import LocalBackend, build_root

COLORS = ["red", "red", "red", "blue", "blue", "green", "pink", "gold", "teal", "grey"]


@pytest.fixture
def facet_dir(tmp_path: Path) -> Path:
    """Index ``shop``: 10 'python' docs, 7 colors; ``bare``: nothing stored."""
    schema = Schema(id=ID(stored=True), title=TEXT(stored=True), color=KEYWORD(stored=True))
    (tmp_path / "shop").mkdir()
    ix = create_in(tmp_path / "shop", schema)
    with ix.writer() as writer:
        for i, color in enumerate(COLORS):
            writer.add_document(id=str(i), title="python book", color=color)
    ix.close()
    (tmp_path / "bare").mkdir()
    ix = create_in(tmp_path / "bare", Schema(title=TEXT))
    with ix.writer() as writer:
        writer.add_document(title="python book")
    ix.close()
    return tmp_path


async def _search(user, text: str = "python") -> None:
    user.find(marker="query-input").type(text)
    user.find(marker="run").click()
    await user.should_see(marker="hits")


def _rows(user) -> list[dict]:
    return user.find(marker="hits").elements.pop().rows


def _values(user) -> list[str]:
    return [e.text for e in user.find(marker="facet-value").elements]


async def test_matched_column_and_facet_panel(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/shop")
        await _search(user)
        await user.should_see(marker="facets")
        await user.should_see(marker="facet-color")
        assert all(r["matched"] == "title : python" for r in _rows(user))
        assert len(_rows(user)) == 10
        await user.should_not_see(marker="no-stored")
        await user.should_not_see(marker="active-filters")
    backend.close()


async def test_facet_click_filters_and_chip_removes_it(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/shop")
        await _search(user)
        user.find(marker="facet-value").click()  # most frequent: red (3)
        await user.should_see(marker="active-filters")
        await user.should_see("3 résultats")
        assert {r["f_color"] for r in _rows(user)} == {"red"}
        user.find(marker="filter-chip").elements.pop().set_value(False)
        await user.should_not_see(marker="active-filters")
        await user.should_see("10 résultats")
    backend.close()


async def test_show_more_reveals_every_value(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/shop")
        await _search(user)
        assert len(user.find(marker="facet-value").elements) == 5
        user.find(marker="facet-more").click()
        await user.should_see("Afficher moins")
        assert len(user.find(marker="facet-value").elements) == 7
        user.find(marker="facet-more").click()
        await user.should_see("Afficher plus")
        assert len(user.find(marker="facet-value").elements) == 5
    backend.close()


async def test_index_without_stored_field_says_so(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/bare")
        await _search(user)
        await user.should_see(marker="no-stored")
        assert _rows(user)[0]["matched"] == "title : python"
    backend.close()


async def test_hit_detail_opens_with_a_summary(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/shop")
        await _search(user)
        user.find(marker="hits").trigger("open", {"rank": 1})
        await user.should_see(marker="summary-lines")
        await user.should_see("Trouvé dans « title » : python")
        await user.should_see("Rang 1 de la recherche lexicale.")
        with user.scope(marker="stored-fields"):
            await user.should_see("python book")
        await user.should_see(marker="explanation")
        tree = user.find(marker="score-tree").elements.pop()
        assert "bm25 term title:'python'" in str(tree.props["nodes"])
    backend.close()


async def test_facets_live_in_the_side_panel(facet_dir: Path) -> None:
    backend = LocalBackend.from_paths([facet_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/shop?q=python")
        panel = user.find(marker="facets").elements.pop()
        ancestors = list(panel.ancestors())
        assert any(isinstance(element, ui.left_drawer) for element in ancestors)
        user.find(marker="hits").trigger("open", {"rank": 1})
        await user.should_see(marker="detail")
        await user.should_see(marker="facets")  # still there beside the sheet
        user.find(marker="nav-compare").click()
        await user.should_see("Comparer deux stratégies")
        await user.should_not_see(marker="facets")
    backend.close()
