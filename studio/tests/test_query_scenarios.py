"""Query page: one language at a time, and ready-made searches."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import user_simulation

from whoosh.index import create_in
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider
from whoosh_ng_studio import LocalBackend, Scenario, build_root
from whoosh_ng_studio.query import QueryRequest, explain_hit, run_query

PRODUCTS = [
    {"product_id": "1", "product_name_fr": "savon doux", "languages": "fr", "brands": "Alma"},
    {"product_id": "2", "product_name_en": "savon bar", "languages": "en", "brands": "Alma"},
    {"product_id": "3", "product_name_fr": "savon noir", "languages": "fr,en", "brands": "Brio"},
]


class _Embedder:
    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0]


@pytest.fixture
def shop(tmp_path: Path) -> Iterator[EcommerceSearchApplication]:
    provider = NumpyProvider()
    provider.add([(doc["product_id"], [1.0, i / 10]) for i, doc in enumerate(PRODUCTS)])
    app = EcommerceSearchApplication(
        source=IterableSource(lambda: PRODUCTS, id_field="product_id"),
        storage=FileStorage(str(tmp_path / "shop")),
        languages=["fr", "en"],
        vector_provider=provider,
        embedding_provider=_Embedder(),
    )
    app.build()
    yield app
    app.close()


def _backend(app: Any) -> LocalBackend:
    hub = SearchHub()
    hub.register("shop", app)
    return LocalBackend(hub)


def _ids(page: Any) -> set[str]:
    return {hit.doc_id for hit in page.hits}


def test_language_limits_every_mode_that_reads_words(shop: EcommerceSearchApplication) -> None:
    assert _ids(run_query(shop, QueryRequest("savon"))) == {"1", "2", "3"}
    french = QueryRequest("savon", language="fr")
    page = run_query(shop, french)
    assert _ids(page) == {"1", "3"}
    assert set(page.hits[0].matched) == {"product_name_fr"}
    assert dict(page.facets["brands"]) == {"Alma": 1, "Brio": 1}
    assert explain_hit(shop, french, page.hits[0]) is not None
    # The vector side of a hybrid search obeys too.
    assert _ids(run_query(shop, QueryRequest("savon", mode="hybrid", language="fr"))) == {"1", "3"}


def test_language_combines_with_facets_and_fields(shop: EcommerceSearchApplication) -> None:
    brand = (("brands", "Alma"),)
    page = run_query(shop, QueryRequest("savon", language="fr", filters=brand))
    assert _ids(page) == {"1"}
    # Disjunctive counts keep the language, not the brand.
    assert dict(page.facets["brands"]) == {"Alma": 1, "Brio": 1}
    picked = QueryRequest("savon", language="en", fields=("product_name_en",))
    assert _ids(run_query(shop, picked)) == {"2"}


def test_language_errors(shop: EcommerceSearchApplication, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="'de'"):
        run_query(shop, QueryRequest("savon", language="de"))
    with pytest.raises(ValueError, match="every language"):
        QueryRequest("savon", mode="vector", language="fr")
    (tmp_path / "plain").mkdir()
    index = create_in(tmp_path / "plain", shop.index.schema)
    with pytest.raises(ValueError, match="'fr'"):
        run_query(index, QueryRequest("savon", language="fr"))
    index.close()


def test_a_scenario_is_checked_at_once() -> None:
    with pytest.raises(ValueError, match="no query"):
        Scenario("Vide", " ")
    with pytest.raises(ValueError, match="must be text"):
        Scenario("Code-barres", 3564700701058)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unknown mode"):
        Scenario("Mode", "savon", mode="fuzzy")  # type: ignore[arg-type]


async def test_pick_a_language_on_the_page(shop: EcommerceSearchApplication) -> None:
    async with user_simulation(build_root(_backend(shop))) as user:
        await user.open("/query/shop?q=savon")
        await user.should_see("3 résultats")
        await user.should_not_see(marker="examples")
        select = user.find(marker="language").elements.pop()
        assert select.options == {"": "Toutes les langues", "fr": "Français", "en": "Anglais"}
        select.value = "fr"
        user.find(marker="run").click()
        await user.should_see("2 résultats")
        user.find(marker="mode").elements.pop().value = "vector"
        await user.should_not_see(marker="language")
        user.find(marker="run").click()  # the hidden choice does not apply
        await user.should_see("Meilleurs résultats")


async def test_no_language_picker_on_a_plain_index(tmp_path: Path, indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open(f"/query/{backend.indexes()[0].name}")
        await user.should_see(marker="start")
        await user.should_not_see(marker="language")
    backend.close()


async def test_play_a_scenario(shop: EcommerceSearchApplication) -> None:
    scenarios = {
        "shop": [
            Scenario("En français", "savon", language="fr", hint="Noms français"),
            Scenario("Par le sens", "laver", mode="vector"),
            Scenario("En allemand", "seife", language="de"),  # not a language of this index
        ],
        "other": [Scenario("Ailleurs", "x")],
    }
    async with user_simulation(build_root(_backend(shop), scenarios=scenarios)) as user:
        await user.open("/query/shop")
        await user.should_see("Lexicale, français. Noms français")
        await user.should_not_see("En allemand")
        await user.should_not_see("Ailleurs")
        await user.should_not_see(marker="examples")  # the list is on the page
        # Settings left from before must not change what the scenario shows.
        user.find(marker="options").click()
        user.find(marker="group").elements.pop().value = "or"
        user.find(marker="scenario-0").click()
        await user.should_see("2 résultats")
        assert user.find(marker="query-input").elements.pop().value == "savon"
        assert user.find(marker="group").elements.pop().value == "and"
        await user.should_not_see(marker="start")
        user.find(marker="examples").click()
        user.find(marker="example-1").click()
        await user.should_see("Meilleurs résultats")


async def test_scenarios_that_need_vectors_are_left_out(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    name = backend.indexes()[0].name
    scenarios = {name: [Scenario("Par le sens", "laver", mode="vector")]}
    async with user_simulation(build_root(backend, scenarios=scenarios)) as user:
        await user.open(f"/query/{name}")
        await user.should_see("Saisissez une requête, puis Entrée.")
        await user.should_not_see("Par le sens")
    backend.close()


async def test_accept_typos(shop: EcommerceSearchApplication) -> None:
    assert run_query(shop, QueryRequest("savno")).total == 0
    found = QueryRequest("savno", fuzzy=True)
    page = run_query(shop, found)
    assert _ids(page) == {"1", "2", "3"}
    assert "savon" in {term for terms in page.hits[0].matched.values() for term in terms}
    assert explain_hit(shop, found, page.hits[0]) is not None
    hybrid = QueryRequest("savno", mode="hybrid", fuzzy=True, language="fr")
    hits = run_query(shop, hybrid).hits
    assert all("lexical" in hit.scores for hit in hits)
    assert explain_hit(shop, hybrid, hits[0]) is not None

    scenarios = {"shop": [Scenario("Avec une faute", "savno", fuzzy=True)]}
    async with user_simulation(build_root(_backend(shop), scenarios=scenarios)) as user:
        await user.open("/query/shop?q=savno")
        await user.should_see("Accepter les fautes")  # said where there is no result
        user.find(marker="options").click()
        user.find(marker="fuzzy").click()
        user.find(marker="run").click()
        await user.should_see("3 résultats")
        await user.should_see("Options (1)")
        await user.open("/query/shop")
        user.find(marker="scenario-0").click()
        await user.should_see("3 résultats")
