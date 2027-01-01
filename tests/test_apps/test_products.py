"""Tests for the canonical product schema and the Open Facts adapter (synthetic rows)."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.appdata.open_facts import (
    COLUMNS,
    deduplicate,
    normalize_product,
    read_jsonl,
    read_parquet,
    stratified_sample,
)
from whoosh_modern.application import SearchApplication
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.apps.products import (
    COMMERCE_FIELDS,
    PRODUCT_FACETS,
    embedding_text,
    gtin14,
    keywords,
    product_analyzer,
    product_fields,
    search_fields,
)
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.storage import FileStorage


def _names(**texts: str) -> list[dict[str, str]]:
    return [{"lang": lang, "text": text} for lang, text in texts.items()]


CREAM = {
    "code": "3017620422003",
    "lang": "fr",
    "product_name": _names(
        main="Crème d'amande", fr="Crème d'amande", en="Almond cream", nl="Crème"
    ),
    "generic_name": _names(main="Crème pour les mains"),
    "brands": "L'Oréal, Garnier,L'Oréal",
    "categories": "Crèmes, Hygiène",
    "categories_tags": ["en:hygiene", "en:hand-creams", "en:open-beauty-facts", "fr:divers"],
    "countries_tags": ["en:united-states", "en:france"],
    "ingredients_text": _names(main="Aqua, parfum"),
    "labels_tags": ["en:organic"],
    "allergens_tags": [],
    "packaging": "Tube",
    "quantity": "50 ml",
    "completeness": 0.512345,
    "last_modified_t": 1514764800,
    "obsolete": False,
    "images": [
        {"key": "1", "rev": None, "uploader": "someone"},
        {"key": "front_en", "rev": 3, "uploader": "someone"},
        {"key": "front_fr", "rev": 7, "uploader": "someone"},
    ],
    "creator": "someone",
}


# -- schema ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("3017620422003", "03017620422003"),  # EAN-13
        ("3 017620-422003", "03017620422003"),
        ("96385074", "00000096385074"),  # EAN-8
        ("036000291452", "00036000291452"),  # UPC-A
        ("0036000291452", "00036000291452"),  # the same product as an EAN-13
        ("3017620422004", None),  # wrong check digit
        ("301762042200", None),  # cut
        ("12345", None),
        ("٣٠١٧٦٢٠٤٢٢٠٠٣", None),  # digits, but not ASCII
        ("samsung s20", None),
    ],
)
def test_gtin14(code: str, expected: str | None) -> None:
    assert gtin14(code) == expected


def test_analyzers_fold_stem_and_drop_the_same_stop_words() -> None:
    def words(language: str | None, text: str) -> list[str]:
        return [t.text for t in product_analyzer(language)(text)]

    assert words("fr", "Crème d'amande") == words("fr", "creme amande")
    assert words("fr", "shampooings") == words("fr", "shampooing")
    assert words(None, "Sam's L'Oréal") == ["sam", "s", "oreal"]
    assert words(None, "Vitamine C") == ["vitamine", "c"]
    for language in (None, "fr", "en", "de"):
        assert len(words(language, "crème pour the Haare und cheveux")) == 3


def test_keywords_and_fields() -> None:
    assert keywords(["Salt, sea", " Salt  sea", "", "Sugar"]) == "Salt sea,Sugar"
    fields = product_fields(["fr", "ja"])
    assert {"product_name_fr", "product_name_ja", "product_name_other"} <= set(fields)
    assert set(PRODUCT_FACETS) <= set(fields)
    assert not set(COMMERCE_FIELDS) & set(fields)
    with pytest.raises(ValueError, match="invalid language code"):
        product_fields(["french"])


def test_embedding_text_uses_one_name() -> None:
    doc = {"product_name": "Crème", "product_name_en": "Cream", "brands": "A,B"}
    assert embedding_text(doc) == "Crème. A, B"
    assert embedding_text(doc, "en") == "Cream. A, B"
    assert embedding_text(doc, "de") == "Crème. A, B"


# -- adapter -----------------------------------------------------------------------------


def test_normalize_parquet_row() -> None:
    doc = normalize_product(CREAM, "beauty")
    assert doc is not None
    assert doc["product_id"] == "beauty-3017620422003"
    assert (doc["barcode"], doc["gtin"]) == ("3017620422003", "03017620422003")
    assert doc["product_name"] == doc["product_name_fr"] == "Crème d'amande"
    assert (doc["product_name_en"], doc["product_name_other"]) == ("Almond cream", "Crème")
    assert json.loads(doc["names_by_language"])["nl"] == "Crème"
    assert (doc["languages"], doc["main_language"]) == ("en,fr,nl", "fr")
    assert doc["brands"] == "L'Oréal,Garnier"
    assert doc["categories"] == "Hygiene,Hand creams"
    assert "Crèmes" in doc["categories_text"]  # the original text stays searchable
    assert doc["countries"] == "United States,France"
    assert doc["last_modified"] == datetime(2018, 1, 1)
    assert doc["completeness"] == 0.512
    assert doc["product_url"] == "https://world.openbeautyfacts.org/product/3017620422003"
    assert doc["image_url"] == (
        "https://images.openbeautyfacts.org/images/products/301/762/042/2003/front_fr.7.400.jpg"
    )
    assert "allergens" not in doc
    assert "someone" not in json.dumps(doc, default=str)  # no contributor
    assert not {"creator", "last_editor", "editors", "photographers"} & set(COLUMNS)


def test_normalize_jsonl_row_gives_the_same_names() -> None:
    row = {
        **{k: v for k, v in CREAM.items() if not isinstance(v, list)},
        "product_name": "Crème d'amande",
        "product_name_fr": "Crème d'amande",
        "product_name_en": "Almond cream",
        "product_name_fr_imported": "ignored",
        "images": {"front_fr": {"rev": "7"}, "selected": {}},
    }
    doc = normalize_product(row, "products")
    assert doc is not None
    assert (doc["product_name_fr"], doc["languages"]) == ("Crème d'amande", "en,fr")
    assert doc["image_url"].startswith("https://images.openproductsfacts.org/")


@pytest.mark.parametrize(
    "change",
    [{"code": ""}, {"product_name": []}, {"product_name": _names(main=" ")}, {"obsolete": True}],
)
def test_unusable_rows_are_skipped(change: dict[str, Any]) -> None:
    assert normalize_product({**CREAM, **change}, "beauty") is None


def test_sparse_row_and_unknown_source() -> None:
    row = {"code": "x1", "lang": "de", "product_name": _names(main="Seife"), "images": None}
    doc = normalize_product(row, "beauty")
    assert doc is not None
    assert (doc["product_name_de"], doc["languages"]) == ("Seife", "de")
    assert not {"gtin", "image_url", "brands", "completeness", "last_modified"} & set(doc)
    with pytest.raises(ValueError, match="unknown source"):
        normalize_product(row, "toys")


def test_read_files(tmp_path: Path) -> None:
    dump = tmp_path / "products.jsonl.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as out:
        out.write(json.dumps({"code": "1"}) + "\n\n" + json.dumps({"code": "2"}) + "\n")
    assert [row["code"] for row in read_jsonl(dump)] == ["1", "2"]

    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    table = pa.Table.from_pylist([{**CREAM, "code": str(i)} for i in range(4)])
    pq.write_table(table.drop_columns(["allergens_tags"]), tmp_path / "p.parquet", row_group_size=2)
    rows = list(read_parquet(tmp_path / "p.parquet", row_groups=[1]))
    assert [row["code"] for row in rows] == ["2", "3"]
    assert "creator" not in rows[0]


def test_deduplicate_keeps_the_fullest_document() -> None:
    thin = {"product_id": "food-1", "gtin": "g"}
    full = {"product_id": "beauty-1", "gtin": "g", "brands": "A"}
    loose = [{"product_id": "food-2"}, {"product_id": "food-3"}]
    assert deduplicate([thin, full, *loose]) == [full, *loose]
    assert deduplicate([*loose[::-1], full, thin]) == [full, *loose]


def _doc(number: int, source: str, language: str, category: str) -> dict[str, Any]:
    name = f"{source}-{number}"
    return {
        "product_id": name,
        "source": source,
        "main_language": language,
        "categories": category,
    }


def test_stratified_sample_is_stable_and_keeps_small_groups() -> None:
    docs = [_doc(i, "food", "fr", "Snacks") for i in range(900)]
    docs += [_doc(i, "food", "en", "Drinks") for i in range(900, 990)]
    docs += [_doc(i, "beauty", "de", "Hair") for i in range(10)]
    picked = stratified_sample(docs, 100, seed=42)
    assert len(picked) == len({d["product_id"] for d in picked}) == 100
    assert picked == stratified_sample([*reversed(docs), docs[0]], 100, seed=42)
    assert picked != stratified_sample(docs, 100, seed=7)
    counts = Counter(d["source"] + d["main_language"] for d in picked)
    assert counts["beautyde"] >= 7  # 1 % of the products
    assert counts["foodfr"] > counts["fooden"] > counts["beautyde"]
    assert len(stratified_sample(docs, 5000, seed=1)) == 1000
    assert len(stratified_sample(docs, 1, seed=1)) == 1


# -- application ---------------------------------------------------------------------------

SOAP = {
    "code": "96385074",
    "lang": "de",
    "product_name": _names(main="Seife für trockene Haut", de="Seife für trockene Haut"),
    "brands": "Balea",
    "categories_tags": ["en:hygiene"],
}


@pytest.fixture
def shop(tmp_path: Path):
    docs = [normalize_product(row, "beauty") for row in (CREAM, SOAP)]
    app = EcommerceSearchApplication(
        source=IterableSource(lambda: iter(docs), id_field="product_id"),  # type: ignore[arg-type]
        storage=FileStorage(str(tmp_path / "ix")),
        languages=["fr", "en", "de"],
        fields={"price": COMMERCE_FIELDS["price"]},
    ).build()
    yield app
    app.close()


def _codes(hits: Any) -> list[str]:
    return [hit["barcode"] for hit in hits]


@pytest.mark.parametrize(
    ("query", "codes"),
    [
        ("creme amandes", ["3017620422003"]),  # no accent, plural
        ("almond creams", ["3017620422003"]),
        ("crème pour mains", ["3017620422003"]),  # a stop word is not required
        ("loreal", []),
        ("l'oreal", ["3017620422003"]),
        ("trockene haut", ["96385074"]),
        ("3017620422003", ["3017620422003"]),
        ("03017620422003", ["3017620422003"]),
        ("3017620422004", []),
        ("30176204", []),  # a cut barcode matches nothing
    ],
)
def test_search(shop: Any, query: str, codes: list[str]) -> None:
    assert _codes(shop.search(query)) == codes


def test_search_in_one_language(shop: Any) -> None:
    assert _codes(shop.search("amande", language="fr")) == ["3017620422003"]
    assert _codes(shop.search("amande", language="en")) == []
    assert _codes(shop.search("hygiene", language="de")) == ["96385074"]
    with pytest.raises(ValueError, match="no field for language 'es'"):
        shop.search("jabon", language="es")
    with pytest.raises(ValueError, match="cannot be combined"):
        shop.search("amande", language="fr", fields=["brands_text"])
    assert "product_name_en" in search_fields(shop.index.schema)


def test_an_application_declares_its_languages(shop: Any, tmp_path: Path) -> None:
    assert "fr" in shop.languages
    fields, only = shop.language_scope("fr")
    assert fields[0] == "product_name_fr"
    assert _codes(shop.search("amande", fields=fields, filter=only)) == ["3017620422003"]
    source = IterableSource(
        lambda: [{"product_id": "1", "product_name": "sofa"}], id_field="product_id"
    )
    with EcommerceSearchApplication(source=source, storage=FileStorage(str(tmp_path / "d"))) as app:
        assert app.languages == ()
        with pytest.raises(ValueError, match="no field for language"):
            app.language_scope("fr")
    plain = SearchApplication(source=source, storage=FileStorage(str(tmp_path / "p")))
    assert plain.languages == ()
    with pytest.raises(ValueError, match="does not search by language"):
        plain.language_scope("fr")
    plain.close()


def test_facets_and_price_field(shop: Any) -> None:
    facets = shop.faceted_search("hygiene", facets=PRODUCT_FACETS).facets
    assert set(facets["brands"]) == {"L'Oréal", "Garnier", "Balea"}
    assert "price" in shop.index.schema
    assert shop.suggest("cr") == ["Crème d'amande"]


def test_default_schema_is_unchanged(tmp_path: Path) -> None:
    source = IterableSource(lambda: [{"product_id": "1", "product_name": "sofa"}])
    app = EcommerceSearchApplication(source=source, storage=FileStorage(str(tmp_path))).build()
    assert "product_class" in app.index.schema
    assert "gtin" not in app.index.schema
    app.close()


def test_hybrid_reads_the_query_like_search(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    class Model:
        """Embedder and reranker that note the text they are given."""

        seen: list[str] = []

        def embed(self, text: str) -> list[float]:
            self.seen.append(text)
            return [1.0, 0.0]

        def rerank(self, query: str, texts: list[str]) -> list[tuple[int, float]]:
            self.seen.append(query)
            return [(i, 1.0 - i) for i in range(len(texts))]

    docs = [normalize_product(row, "beauty") for row in (CREAM, SOAP)]
    model = Model()
    app = EcommerceSearchApplication(
        source=IterableSource(lambda: iter(docs), id_field="product_id"),  # type: ignore[arg-type]
        storage=FileStorage(str(tmp_path / "ix")),
        languages=["fr", "en", "de"],
        synonyms={"savon": ["seife"]},
    ).build()
    app._vector_provider = NumpyProvider()
    app._vector_provider.add([("beauty-3017620422003", [1.0, 0.0])])
    app._embedding_provider, app._reranker = model, model  # type: ignore[assignment]
    app._rerank_field = "product_name"
    try:
        for query in ("savon", "96385074"):  # a synonym, then a barcode
            found = {hit.doc_id: hit.channels for hit in app.hybrid_search(query, limit=5)}
            assert "lexical" in found["beauty-96385074"]
        assert model.seen == ["savon", "savon", "96385074", "96385074"]
    finally:
        app.close()
