"""Query page layout (columns, sheet, options, navigation) and the hits behind it."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui.testing import user_simulation

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.index import create_in
from whoosh_ng_studio import LocalBackend, build_root, theme
from whoosh_ng_studio.components import preset
from whoosh_ng_studio.query import QueryHit, QueryRequest, facet_fields, id_field
from whoosh_ng_studio.query_page import default_fields

DOCS = 30


@pytest.fixture
def catalog(tmp_path: Path) -> LocalBackend:
    """Index ``shop``: 30 chairs keyed on ``product_id``, a shared ``ID`` class."""
    schema = Schema(
        product_id=ID(stored=True, unique=True),
        product_name=TEXT(stored=True),
        product_class=ID(stored=True),
        sku=ID(stored=True),
        color=KEYWORD(stored=True),
        description=TEXT(stored=True),
    )
    (tmp_path / "shop").mkdir()
    ix = create_in(tmp_path / "shop", schema)
    with ix.writer() as writer:
        for i in range(DOCS):
            doc = {
                "product_id": f"P{i}",
                "product_name": f"chair {i}",
                "product_class": "Office Chairs" if i % 2 else "Dining Chairs",
                "sku": f"SKU-{i}",
                "description": "a long text about a chair " * 5,
            }
            if i % 3:
                doc["color"] = "red"
            writer.add_document(**doc)
    ix.close()
    return LocalBackend.from_paths([tmp_path])


# -- hits -------------------------------------------------------------------------------


def test_a_page_keeps_its_size_when_the_index_has_facets(catalog: LocalBackend) -> None:
    first = catalog.query("shop", QueryRequest("chair"))
    assert first.facets
    assert (len(first.hits), first.total) == (10, DOCS)
    last = catalog.query("shop", QueryRequest("chair", offset=25))
    assert [h.rank for h in last.hits] == [25, 26, 27, 28, 29]
    catalog.close()


def test_hits_are_named_after_the_unique_field(catalog: LocalBackend) -> None:
    index = catalog.hub.get("shop")
    assert id_field(index) == "product_id"
    hit = catalog.query("shop", QueryRequest("chair")).hits[0]
    assert hit.doc_id == hit.fields["product_id"]
    assert catalog.missing_doc_ids("shop", ["P1", "nope"]) == ["nope"]
    catalog.close()


def test_shared_id_fields_are_facets_and_missing_values_are_not(catalog: LocalBackend) -> None:
    # sku is an ID field too, but every document has its own value.
    assert sorted(facet_fields(catalog.hub.get("shop"))) == ["color", "product_class"]
    facets = catalog.query("shop", QueryRequest("chair")).facets
    assert dict(facets["product_class"]) == {"Dining Chairs": 15, "Office Chairs": 15}
    assert facets["color"] == [("red", 20)]
    picked = QueryRequest("chair", filters=(("product_class", "Office Chairs"),))
    assert catalog.query("shop", picked).total == 15
    catalog.close()


def _hit(doc_id: str, **fields: object) -> QueryHit:
    return QueryHit(0, doc_id, {}, fields)


def test_default_fields_put_the_title_first_and_leave_noise_out() -> None:
    hits = [
        _hit("1", sku="1", brand="Hilti", product_name="drill", lang="fr", body="x" * 200),
        _hit("2", sku="2", brand="Facom", product_name="saw", lang="fr", body="y" * 200),
    ]
    assert default_fields(hits) == ["product_name", "brand"]
    assert default_fields([_hit("1", name="a", title="b")]) == ["title", "name"]
    assert default_fields([]) == []


# -- page ---------------------------------------------------------------------------------


async def test_query_in_the_address_runs_at_once(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/query/shop?q=chair")
        await user.should_see("30 résultats")
        await user.should_see("1–10 sur 30")
        table = user.find(marker="hits").elements.pop()
        assert len(table.rows) == 10
        assert table.props["visible-columns"] == [
            "rank",
            "doc_id",
            "f_product_name",
            "f_color",
            "f_product_class",
            "lexical",
            "matched",
        ]
    catalog.close()


async def test_picked_columns_hold_across_pages(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/query/shop?q=chair")
        user.find(marker="columns").click()
        user.find(marker="column-f_color").click()
        user.find(marker="column-f_description").click()
        user.find(marker="next").click()
        await user.should_see("11–20 sur 30")
        visible = user.find(marker="hits").elements.pop().props["visible-columns"]
        assert "f_description" in visible
        assert "f_color" not in visible
    catalog.close()


async def test_sheet_moves_between_results_and_closes(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/query/shop?q=chair")
        await user.should_not_see(marker="detail")
        user.find(marker="next").click()
        user.find(marker="hits").trigger("open", {"rank": 11})
        await user.should_see("Résultat 11")
        user.find(marker="detail-down").click()
        await user.should_see("Résultat 12")
        user.find(marker="detail-close").click()
        await user.should_not_see(marker="detail")
    catalog.close()


async def test_options_are_folded_and_counted(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/query/shop")
        await user.should_not_see(marker="options-panel")
        user.find(marker="options").click()
        await user.should_see(marker="options-panel")
        user.find(marker="group").elements.pop().set_value("or")
        await user.should_see("Options (1)")
    catalog.close()


async def test_clear_filters(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/query/shop?q=chair")
        user.find("Office Chairs").click()
        await user.should_see("15 résultats")
        user.find(marker="clear-filters").click()
        await user.should_see("30 résultats")
    catalog.close()


async def test_menu_marks_the_page_and_keeps_the_index(catalog: LocalBackend) -> None:
    async with user_simulation(build_root(catalog)) as user:
        await user.open("/index/shop")
        current = user.find(marker="nav-indexes").elements.pop()
        assert current.props["aria-current"] == "page"
        assert user.find(marker="nav-compare").elements.pop().props["href"] == "/compare/shop"
        user.find(marker="nav-query").click()
        await user.should_see(marker="query-input")
        assert user.find(marker="nav-query").elements.pop().props["aria-current"] == "page"
        assert "aria-current" not in user.find(marker="nav-indexes").elements.pop().props
    catalog.close()


def test_fr_datetime() -> None:
    assert theme.fr_datetime("2026-12-15T10:05:00+01:00") == "15/12/2026 09:05 UTC"
    assert theme.fr_datetime("2026-12-15T09:05:00") == "15/12/2026 09:05"
    assert theme.fr_datetime("hier") == "hier"
    assert theme.fr_datetime(None) == ""


def test_oversized_settings_in_the_address_are_ignored() -> None:
    assert preset("[" * 200_000) == {}
    assert preset('{"mode": "hybrid"}') == {"mode": "hybrid", "alpha": 0.5}


def test_a_log_shows_its_message_first() -> None:
    logs = [
        QueryHit(i, str(i), {}, {"component": f"c{i}", "message": f"error {i} " * 20})
        for i in range(3)
    ]
    assert default_fields(logs) == ["message", "component"]


async def test_a_facet_without_value_is_left_out(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    schema = Schema(id=ID(unique=True, stored=True), text=TEXT, level=KEYWORD, service=KEYWORD)
    index = create_in(tmp_path / "logs", schema)
    with index.writer() as writer:
        writer.add_document(id="1", text="ready", level="info")
        writer.add_document(id="2", text="stop", service="cart")
    index.close()
    backend = LocalBackend.from_paths([tmp_path])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/query/logs?q=ready")
        await user.should_see(marker="facet-level")
        await user.should_not_see(marker="facet-service")
    backend.close()
