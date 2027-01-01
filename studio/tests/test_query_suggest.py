"""Query page: proposals while typing, recent searches and the corrected query."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import user_simulation

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.index import create_in
from whoosh_ng_studio import LocalBackend, build_root
from whoosh_ng_studio.query import QueryRequest, Suggestions, naming_fields
from whoosh_ng_studio.summary import label_order, matched_label

DOCS = [
    ("1", "nivea cream", "Body", "a soft cream with chamomile"),
    ("2", "nivea soap", "Body", "for the hands"),
    ("3", "dark chocolate", "Food", "seventy percent"),
]


@pytest.fixture
def shop(tmp_path: Path) -> Iterator[LocalBackend]:
    schema = Schema(
        id=ID(stored=True, unique=True),
        title=TEXT(stored=True),
        category=KEYWORD(stored=True),
        body=TEXT,
    )
    (tmp_path / "shop").mkdir()
    index = create_in(tmp_path / "shop", schema)
    with index.writer() as writer:
        for key, title, category, body in DOCS:
            writer.add_document(id=key, title=title, category=category, body=body)
    index.close()
    backend = LocalBackend.from_paths([tmp_path])
    yield backend
    backend.close()


def _ids(hits: Any) -> list[str]:
    return [hit.doc_id for hit in hits]


def test_proposals(shop: LocalBackend) -> None:
    found = shop.suggest("shop", QueryRequest("niv"))
    assert found.queries == ["nivea"]
    assert (found.text, sorted(_ids(found.hits))) == ("nivea", ["1", "2"])
    # Completions come from the title, not from every text of the document...
    found = shop.suggest("shop", QueryRequest("cham"))
    assert found.queries == []
    # ... but the documents are still found, with the last word open.
    assert (found.text, _ids(found.hits)) == ("cham*", ["1"])
    assert _ids(shop.suggest("shop", QueryRequest("nivea soap ")).hits) == ["2"]
    assert shop.suggest("shop", QueryRequest("zzz")).hits == []


def test_proposals_follow_the_page(shop: LocalBackend) -> None:
    food = QueryRequest("ni", filters=(("category", "Food"),), offset=20, fuzzy=True)
    assert shop.suggest("shop", food) == Suggestions()
    vector = shop.suggest("shop", QueryRequest("nivea cr", mode="vector"))
    assert (vector.queries, vector.hits) == (["nivea cream"], [])


@pytest.mark.parametrize("text", ["*", "a(", '"', "title:", "", "x " * 300])
def test_a_half_typed_query_never_fails(shop: LocalBackend, text: str) -> None:
    assert shop.suggest("shop", QueryRequest(text)).queries == []


def test_correction_only_when_it_finds_something(shop: LocalBackend) -> None:
    def correction(text: str, **settings: Any) -> str | None:
        return shop.query("shop", QueryRequest(text, **settings)).correction

    assert correction("nivae soap") == "nivea soap"
    assert correction("nivea") is None
    assert correction("nivae chocolate") is None  # each word exists, but not together
    assert correction("nivae", filters=(("category", "Food"),)) is None
    assert correction("zzzz") is None


def test_naming_fields() -> None:
    names = ["body", "product_name", "generic_name", "title", "name"]
    assert naming_fields(names) == ["title", "name", "product_name"]


async def test_type_choose_and_open(shop: LocalBackend) -> None:
    async with user_simulation(build_root(shop)) as user:
        await user.open("/query/shop")
        box = user.find(marker="query-input")
        next(iter(box.elements)).value = "niv"
        box.trigger("update:model-value", "niv")
        await user.should_see("Suggestions")
        box.trigger("keydown.down.prevent")
        box.trigger("keydown.enter")
        await user.should_see("2 résultats")
        assert user.find(marker="query-input").elements.pop().value == "nivea"
        await user.should_not_see("Suggestions")

        next(iter(box.elements)).value = "choc"
        box.trigger("update:model-value", "choc")
        await user.should_see("Résultats")
        box.trigger("keydown.up.prevent")  # the last proposal: the document
        box.trigger("keydown.enter")
        await user.should_see(marker="detail")
        assert user.find(marker="query-input").elements.pop().value == "chocolate"


async def test_recent_searches(shop: LocalBackend) -> None:
    async with user_simulation(build_root(shop)) as user:
        await user.open("/query/shop?q=nivea")
        box = user.find(marker="query-input")
        next(iter(box.elements)).value = "chocolate"
        box.trigger("keydown.enter")
        await user.should_see("1 résultat")
        next(iter(box.elements)).value = ""
        box.trigger("update:model-value", "")
        await user.should_see("Recherches récentes")
        box.trigger("keydown.up.prevent")  # the oldest
        box.trigger("keydown.enter")
        await user.should_see("2 résultats")


async def test_use_the_correction(shop: LocalBackend) -> None:
    async with user_simulation(build_root(shop)) as user:
        await user.open("/query/shop?q=nivae")
        await user.should_see("Aucun résultat. Essayez avec")
        user.find(marker="use-correction").click()
        await user.should_see("2 résultats")
        assert user.find(marker="query-input").elements.pop().value == "nivea"


def test_labels_order_and_merge_fields() -> None:
    labels = {"title": "Nom", "brand": "Marque", "brand_text": "Marque"}
    assert label_order(["body", "brand", "title"], labels) == ["title", "brand", "body"]
    matched = {"body": ["x"], "brand_text": ["nivea"], "brand": ["nivea"], "title": ["cream"]}
    assert matched_label(matched, labels) == "Nom : cream · Marque : nivea · body : x"


async def test_labels_replace_the_field_names(shop: LocalBackend) -> None:
    labels = {"shop": {"title": "Nom", "category": "Rayon"}}
    async with user_simulation(build_root(shop, labels=labels)) as user:
        await user.open("/query/shop?q=nivea")
        table = user.find(marker="hits").elements.pop()
        shown = [column["label"] for column in table.columns]
        assert shown[:3] == ["Rang", "Id", "Nom"]
        assert "title" not in shown
        assert "Nom : nivea" in {row["matched"] for row in table.rows}
        user.find(marker="options").click()
        fields = next(iter(user.find(marker="fields").elements))
        assert list(fields.options) == ["title", "category", "body", "id"]
        assert fields.options["title"] == "Nom"
        user.find(marker="hits").trigger("open", {"rank": 1})
        await user.should_see("Trouvé dans « Nom »")
        user.find(marker="facet-value").click()
        await user.should_see("Rayon : Body")  # the active filter
