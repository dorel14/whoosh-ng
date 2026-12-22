"""Tests for whoosh_modern.apps (EcommerceSearchApplication on a WANDS-like fixture)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml

from whoosh_modern.appdata import fetch_file, import_dataset, load_manifest
from whoosh_modern.apps import TEMPLATES, EcommerceSearchApplication
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.evaluation import evaluate
from whoosh_modern.storage import FileStorage

HEADER = "\t".join(
    [
        "product_id",
        "product_name",
        "product_class",
        "category_hierarchy",
        "product_description",
        "product_features",
        "rating_count",
        "average_rating",
        "review_count",
    ]
)
PRODUCTS = [
    ("0", "oak bed", "Beds", "Furniture / Beds", "a wooden frame", "solid", "5", "4.5", "3"),
    (
        "1",
        "grey sofa",
        "Sofas",
        "Furniture / Sofas",
        "a bed like couch for sitting",
        "soft",
        "",
        "",
        "",
    ),
    (
        "2",
        "leather couch",
        "Sofas",
        "Furniture / Sofas",
        "brown seating",
        "durable",
        "2",
        "3.0",
        "1",
    ),
    ("3", "desk lamp", "Lamps", "Lighting / Lamps", "bright light", "led", "1", "5.0", "1"),
]


@pytest.fixture
def manifest_path(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "product.tsv").write_text(
        "\n".join([HEADER, *("\t".join(p) for p in PRODUCTS)]) + "\n", encoding="utf-8"
    )
    (src / "query.tsv").write_text("query_id\tquery\tquery_class\n0\tbed\tBeds\n", encoding="utf-8")
    (src / "label.tsv").write_text(
        "id\tquery_id\tproduct_id\tlabel\n0\t0\t0\tExact\n1\t0\t1\tPartial\n2\t0\t3\tIrrelevant\n",
        encoding="utf-8",
    )
    files = [
        {
            "name": n,
            "url": (src / n).resolve().as_uri(),
            "sha256": hashlib.sha256((src / n).read_bytes()).hexdigest(),
            "format": "csv",
        }
        for n in ("product.tsv", "query.tsv", "label.tsv")
    ]
    data = {
        "name": "wands-like",
        "date": "2026-12-22",
        "source": {"url": "https://example.org", "commit": "abc"},
        "files": files,
        "license": {"name": "MIT"},
        "sampling": {"seed": 1, "tiers": {"all": 10}},
        "id_field": "product_id",
        "documents": "product.tsv",
    }
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.fixture
def app(manifest_path: Path, tmp_path: Path):
    manifest = load_manifest(manifest_path)
    jsonl = tmp_path / "docs.jsonl"
    # Same rows as the TSV, empty rating cells dropped (as run_wands.py does).
    import json

    rows = [
        {
            k: v
            for k, v in zip(
                HEADER.split("\t"),
                p,
                strict=True,
            )
            if v
        }
        for p in PRODUCTS
    ]
    jsonl.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    built = EcommerceSearchApplication(
        source=JSONSource(str(jsonl), id_field=manifest.id_field),
        storage=FileStorage(str(tmp_path / "ix")),
        synonyms={"sofa": ["couch"]},
    ).build()
    yield built
    built.close()


def test_registry() -> None:
    assert TEMPLATES["ecommerce"] is EcommerceSearchApplication


def test_schema_and_title_boost(app: EcommerceSearchApplication) -> None:
    schema = app.index.schema
    assert schema["product_name"].format.field_boost == 3.0
    assert schema["average_rating"].stored
    # "bed" is in the title of 0 and only in the description of 1.
    ids = [h["product_id"] for h in app.search("bed", group="or")]
    assert ids[0] == "0"
    assert set(ids) == {"0", "1"}


def test_synonyms(app: EcommerceSearchApplication) -> None:
    ids = {h["product_id"] for h in app.search("sofa")}
    assert "2" in ids  # "couch" matched through the synonym


def test_facets(app: EcommerceSearchApplication) -> None:
    res = app.faceted_search("furniture", facets=["product_class"], filters=None)
    assert res.facets["product_class"] == {} or isinstance(res.facets["product_class"], dict)
    res = app.faceted_search("couch OR bed OR sofa", facets=["product_class"])
    assert res.facets["product_class"].get("Sofas") == 2


def test_suggest(app: EcommerceSearchApplication) -> None:
    assert app.suggest("oak") == ["oak bed"]


def test_import_tsv_and_report(manifest_path: Path, tmp_path: Path) -> None:
    manifest = load_manifest(manifest_path)
    from whoosh.filedb.filestore import RamStorage

    ix = {}

    def create(schema):
        ix["i"] = RamStorage().create_index(schema)
        return ix["i"]

    assert import_dataset(manifest, "all", tmp_path / "cache", create) == 4
    assert "category_hierarchy" in ix["i"].schema

    # Labels Exact/Partial/Irrelevant -> 2/1/0, then a report.
    import csv

    cache = tmp_path / "cache"
    with fetch_file(manifest.file("label.tsv"), cache).open(encoding="utf-8") as fh:
        grades = {"Exact": 2.0, "Partial": 1.0, "Irrelevant": 0.0}
        qrels: dict[str, dict[str, float]] = {}
        for r in csv.DictReader(fh, delimiter="\t"):
            qrels.setdefault(r["query_id"], {})[r["product_id"]] = grades[r["label"]]
    with ix["i"].searcher() as s:
        from whoosh.qparser import QueryParser

        def search(text: str) -> list[str]:
            return [
                h["product_id"]
                for h in s.search(QueryParser("product_name", ix["i"].schema).parse(text))
            ]

        report = evaluate(search, {"0": "bed"}, qrels, k=10)
    assert report.means["ndcg"] > 0.0
