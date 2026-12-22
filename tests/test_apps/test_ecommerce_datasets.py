"""Tests for the Amazon Video Games and Shopify catalogue mapping scripts (no network)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2] / "examples" / "datasets"


def load(folder: str, script: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(script, ROOT / folder / f"{script}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[script] = module
    spec.loader.exec_module(module)
    return module


amazon = load("amazon_videogames", "run_amazon")
shopify = load("shopify_catalogue", "run_shopify")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (12.5, 12.5),
        ("19.99", 19.99),
        (0, 0.0),
        (None, None),
        ("from 29.99", None),
        ("", None),
        (-1, None),
        (float("nan"), None),
        (True, None),
    ],
)
def test_parse_price(raw, expected) -> None:
    assert amazon.parse_price(raw) == expected


def test_amazon_mapping() -> None:
    doc = amazon.map_product(
        {
            "parent_asin": "B000",
            "title": "Dash 8",
            "description": ["First.", "Second."],
            "features": ["Fast", "", "Light"],
            "store": "Aerosoft",
            "main_category": "Video Games",
            "categories": ["Video Games", "PC", "Games"],
            "price": None,
            "average_rating": 4.5,
            "rating_number": 12,
        }
    )
    assert doc == {
        "product_id": "B000",
        "product_name": "Dash 8",
        "product_description": "First. Second.",
        "product_features": "Fast Light",
        "product_class": "Video Games",
        "category_hierarchy": "Video Games / PC / Games",
        "brand": "Aerosoft",
        "average_rating": 4.5,
        "rating_count": 12,
    }
    assert amazon.map_product({"parent_asin": "B1", "title": "T", "price": "9.5"})["price"] == 9.5
    assert amazon.map_product({"title": "no id"}) is None
    assert amazon.map_product({"parent_asin": "B2"}) is None


def test_price_coverage() -> None:
    assert amazon.price_coverage([{"price": 1.0}, {}, {"price": 2.0}]) == (3, 2)


def test_category_prefixes() -> None:
    assert shopify.category_prefixes("Electronics > Computers > Laptops") == [
        "Electronics",
        "Electronics > Computers",
        "Electronics > Computers > Laptops",
    ]
    assert shopify.category_prefixes("Home, Garden > Tools") == [
        "Home  Garden",
        "Home  Garden > Tools",
    ]
    assert shopify.category_prefixes(None) == []


def test_shopify_mapping() -> None:
    doc = shopify.map_product(
        {
            "product_title": " Red shoes ",
            "product_description": None,
            "ground_truth_brand": "Acme",
            "ground_truth_is_secondhand": True,
            "ground_truth_category": "Apparel > Shoes",
        },
        "train-0-1",
    )
    assert doc == {
        "product_id": "train-0-1",
        "product_name": "Red shoes",
        "brand": "Acme",
        "product_class": "Apparel",
        "category_hierarchy": "Apparel > Shoes",
        "category_path": "Apparel,Apparel > Shoes",
        "secondhand": True,
    }
    assert shopify.map_product({"product_title": " "}, "x") is None
    assert "secondhand" not in shopify.map_product({"product_title": "t"}, "x")


def test_shopify_category_facet_filters_any_level(tmp_path: Path) -> None:
    import json

    from whoosh.sorting import FieldFacet
    from whoosh_modern.apps import EcommerceSearchApplication
    from whoosh_modern.data_sources.json import JSONSource
    from whoosh_modern.storage import FileStorage

    rows = [
        ("1", "laptop one", "Electronics > Computers > Laptops", False),
        ("2", "laptop two", "Electronics > Computers > Laptops", True),
        ("3", "laptop bag", "Apparel > Bags", False),
    ]
    docs = [
        shopify.map_product(
            {"product_title": t, "ground_truth_category": c, "ground_truth_is_secondhand": s}, i
        )
        for i, t, c, s in rows
    ]
    path = tmp_path / "d.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in docs), encoding="utf-8")
    app = EcommerceSearchApplication(
        source=JSONSource(str(path), id_field="product_id"),
        storage=FileStorage(str(tmp_path / "ix")),
        fields=shopify.FIELDS,
    ).build()
    facets = {
        "category_path": FieldFacet("category_path", allow_overlap=True),
        "secondhand": FieldFacet("secondhand"),
    }
    res = app.faceted_search("laptop", facets=facets)
    assert res.facets["category_path"]["Electronics"] == 2
    assert res.facets["category_path"]["Electronics > Computers"] == 2
    assert res.facets["category_path"]["Apparel"] == 1
    mid = app.faceted_search(
        "laptop", facets=facets, filters={"category_path": "Electronics > Computers"}
    )
    assert mid.total == 2
    used = app.faceted_search("laptop", facets=facets, filters={"secondhand": True})
    assert used.total == 1
    app.close()
