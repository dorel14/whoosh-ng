"""Fetch Amazon Reviews 2023 Video Games metadata, index a sample, run price/rating demo queries.

Usage: python examples/datasets/amazon_videogames/run_amazon.py --cache DIR --accept-amazon-terms
[--size 20000] [--out DIR]

The dataset states no license (only "Copyright (c) 2024, McAuley Lab"): the terms and the
citation are printed, and nothing is downloaded without the flag. There are no relevance
judgments, so the script prints facet counts and price/rating-filtered queries, not an nDCG.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import yaml

from whoosh.fields import ID, NUMERIC
from whoosh.sorting import FieldFacet, RangeFacet
from whoosh_modern.appdata import DatasetFile, fetch_file, sample_documents
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.data_sources.json import JSONSource

HERE = Path(__file__).parent
FIELDS = {"price": NUMERIC(float, stored=True, sortable=True)}  # type: ignore[arg-type]
# Buckets are the filter values: price (0, 25) is 0 to 25, rating (4, 5) is 4 and up.
PRICE_BUCKETS = RangeFacet("price", 0, 100, 25)
RATING_BUCKETS = RangeFacet("average_rating", 1, 5, 1)
#: (title, query, filters on the faceted search) -- our own, there are no judgments.
DEMO_QUERIES = [
    ("zelda", "zelda", {}),
    ("zelda, price 0 to 25", "zelda", {"price": (0, 25)}),
    ("wireless controller, rated 4 and up", "wireless controller", {"average_rating": (4, 5)}),
    (
        "headset, price 25 to 50, rated 4 and up",
        "headset",
        {"price": (25, 50), "average_rating": (4, 5)},
    ),
    ("racing wheel", "racing wheel", {}),
]


def parse_price(value: Any) -> float | None:
    """Return the price as a float, or None when missing or not a plain number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if price >= 0 and price == price and price != float("inf") else None


def _join(value: Any) -> str:
    items = value if isinstance(value, list) else [value]
    return " ".join(str(v).strip() for v in items if v not in (None, ""))


def map_product(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Amazon metadata row to an EcommerceSearchApplication document.

    Missing or invalid values are left out (a NUMERIC field rejects empty cells).
    Returns None when the row has no ``parent_asin`` or no title.
    """
    asin, title = raw.get("parent_asin"), raw.get("title")
    if not asin or not title:
        return None
    categories = [str(c) for c in raw.get("categories") or () if c]
    doc: dict[str, Any] = {
        "product_id": str(asin),
        "product_name": str(title),
        "product_description": _join(raw.get("description")),
        "product_features": _join(raw.get("features")),
        "product_class": str(raw.get("main_category") or ""),
        "category_hierarchy": " / ".join(categories),
        "brand": str(raw.get("store") or ""),
        "price": parse_price(raw.get("price")),
    }
    rating = raw.get("average_rating")
    if isinstance(rating, int | float) and not isinstance(rating, bool):
        doc["average_rating"] = float(rating)
    count = raw.get("rating_number")
    if isinstance(count, int | float) and not isinstance(count, bool):
        doc["rating_count"] = int(count)
    return {k: v for k, v in doc.items() if v not in ("", None)}


def read_products(path: Path) -> Iterator[dict[str, Any]]:
    """Yield the mapped products of the gzipped JSON-lines file."""
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if (doc := map_product(json.loads(line))) is not None:
                yield doc


def price_coverage(docs: Iterable[dict[str, Any]]) -> tuple[int, int]:
    """Return (products, products with a price)."""
    total = priced = 0
    for doc in docs:
        total += 1
        priced += "price" in doc
    return total, priced


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, help="download cache directory")
    parser.add_argument("--accept-amazon-terms", action="store_true", help="accept the terms")
    parser.add_argument("--size", type=int, default=20000, help="sample size (default 20000)")
    parser.add_argument("--out", help="index directory (default: temporary)")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]  # titles hold any character
    manifest = yaml.safe_load((HERE / "manifest.yaml").read_text(encoding="utf-8"))
    if not args.accept_amazon_terms:
        print(manifest["license"]["terms"])
        raise SystemExit(
            "This dataset states no license. Re-run with --accept-amazon-terms to accept "
            "these terms and download."
        )
    entry = manifest["files"][0]
    path = fetch_file(DatasetFile(entry["name"], entry["url"], entry["sha256"]), args.cache)
    start = time.perf_counter()
    docs = read_products(path)
    sample = sample_documents(docs, "product_id", args.size, manifest["sampling"]["seed"])
    total, priced = price_coverage(sample)
    print(f"sample={total} priced={priced} ({100 * priced / max(total, 1):.1f} %)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        from whoosh_modern.storage import FileStorage

        sample_file = Path(tmp) / "sample.jsonl"
        sample_file.write_text("\n".join(json.dumps(d) for d in sample), encoding="utf-8")
        app = EcommerceSearchApplication(
            source=JSONSource(str(sample_file), id_field="product_id"),
            storage=FileStorage(args.out or str(Path(tmp) / "index")),
            fields={**FIELDS, "brand": ID(stored=True)},
        ).build()
        print(f"indexed in {time.perf_counter() - start:.1f} s")
        facets = {
            "product_class": FieldFacet("product_class"),
            "brand": FieldFacet("brand"),
            "price": PRICE_BUCKETS,
            "average_rating": RATING_BUCKETS,
        }
        for title, query, filters in DEMO_QUERIES:
            began = time.perf_counter()
            res = app.faceted_search(query, facets=facets, filters=filters, limit=3)
            ms = (time.perf_counter() - began) * 1000
            print(f"\n{title}: {len(res.hits)} shown, {ms:.0f} ms")
            for hit in res.hits:
                fields = hit.fields()
                name = fields["product_name"][:70]
                print(f"  {fields.get('price')}  {fields.get('average_rating')}  {name}")
            print("  price:", res.facets["price"], "rating:", res.facets["average_rating"])
            print("  top brands:", list(res.facets["brand"].items())[:5])
        app.close()


if __name__ == "__main__":
    main()
