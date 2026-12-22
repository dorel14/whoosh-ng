"""Read the text columns of Shopify/product-catalogue, index a sample, run category and facet demos.

Usage: python examples/datasets/shopify_catalogue/run_shopify.py --cache DIR [--size N] [--out DIR]

The parquet shards hold the product images too (about 9.5 GB): only the five text columns are
read, over HTTP range requests (pyarrow + huggingface_hub), at the revision pinned in
``manifest.yaml``, and kept in ``DIR`` as JSON lines. The data is Apache-2.0, never stored in
the repository. ``ground_truth_category`` ("Electronics > Computers > Laptops") is indexed as
every prefix in the ``category_path`` keyword field, so a facet can filter on any level.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from whoosh.fields import BOOLEAN, ID, KEYWORD
from whoosh.sorting import FieldFacet
from whoosh_modern.appdata import sample_documents
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.data_sources.json import JSONSource

HERE = Path(__file__).parent
SEPARATOR = ">"
FIELDS = {
    "brand": ID(stored=True),
    "secondhand": BOOLEAN(stored=True),
    # shortcut: names are cut at commas (the keyword separator); upgrade if a taxonomy needs them.
    "category_path": KEYWORD(stored=True, commas=True, lowercase=False),
}
#: (title, query, filters) -- our own, there are no judgments.
DEMO_QUERIES = [
    ("laptop", "laptop", {}),
    ("laptop, category Electronics", "laptop", {"category_path": "Electronics"}),
    ("shoes, second-hand only", "shoes", {"secondhand": True}),
    (
        "dress, category Apparel & Accessories > Clothing",
        "dress",
        {"category_path": "Apparel & Accessories > Clothing"},
    ),
]


def category_prefixes(path: str | None) -> list[str]:
    """Return every prefix of a "A > B > C" category path: ["A", "A > B", "A > B > C"]."""
    parts = [p.strip().replace(",", " ") for p in (path or "").split(SEPARATOR) if p.strip()]
    return [f" {SEPARATOR} ".join(parts[: i + 1]) for i in range(len(parts))]


def map_product(raw: dict[str, Any], product_id: str) -> dict[str, Any] | None:
    """Map one text row to an EcommerceSearchApplication document.

    Missing values are left out. Returns None when the row has no title.
    """
    title = (raw.get("product_title") or "").strip()
    if not title:
        return None
    prefixes = category_prefixes(raw.get("ground_truth_category"))
    doc: dict[str, Any] = {
        "product_id": product_id,
        "product_name": title,
        "product_description": (raw.get("product_description") or "").strip(),
        "brand": (raw.get("ground_truth_brand") or "").strip(),
        "product_class": prefixes[0] if prefixes else "",
        "category_hierarchy": prefixes[-1] if prefixes else "",
        "category_path": ",".join(prefixes),
    }
    second = raw.get("ground_truth_is_secondhand")
    if isinstance(second, bool):
        doc["secondhand"] = second
    return {k: v for k, v in doc.items() if v not in ("", None)}


def fetch_text_rows(manifest: dict[str, Any], cache: Path) -> Path:
    """Write the text columns of every shard to ``cache`` as JSON lines (once)."""
    dest = cache / f"text-{manifest['source']['commit'][:12]}.jsonl"
    if dest.exists():
        return dest
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem

    cache.mkdir(parents=True, exist_ok=True)
    fs, rev = HfFileSystem(), manifest["source"]["commit"]
    tmp = dest.with_suffix(f".{os.getpid()}.part")  # per process: concurrent runs never share it
    with tmp.open("w", encoding="utf-8", newline="\n") as out:
        for entry in manifest["files"]:
            shard = entry["name"].rsplit("/", 1)[-1].removesuffix(".parquet")
            with fs.open(f"datasets/Shopify/product-catalogue@{rev}/{entry['name']}", "rb") as f:
                pf = pq.ParquetFile(f)
                number = 0
                for group in range(pf.num_row_groups):
                    for row in pf.read_row_group(group, columns=manifest["columns"]).to_pylist():
                        row["_id"] = f"{shard}-{number}"
                        number += 1
                        out.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"read {shard}: {number} rows", flush=True)
    tmp.replace(dest)
    return dest


def read_products(path: Path) -> Iterator[dict[str, Any]]:
    """Yield the mapped products of the cached JSON-lines file."""
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            raw = json.loads(line)
            if (doc := map_product(raw, raw["_id"])) is not None:
                yield doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, help="cache directory for the text columns")
    parser.add_argument("--size", type=int, default=5000, help="sample size (default 5000)")
    parser.add_argument("--out", help="index directory (default: temporary)")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]  # titles hold any character
    manifest = yaml.safe_load((HERE / "manifest.yaml").read_text(encoding="utf-8"))
    start = time.perf_counter()
    path = fetch_text_rows(manifest, Path(args.cache))
    print(f"text columns ready in {time.perf_counter() - start:.1f} s")
    start = time.perf_counter()
    sample = sample_documents(
        read_products(path), "product_id", args.size, manifest["sampling"]["seed"]
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        from whoosh_modern.storage import FileStorage

        sample_file = Path(tmp) / "sample.jsonl"
        sample_file.write_text("\n".join(json.dumps(d) for d in sample), encoding="utf-8")
        app = EcommerceSearchApplication(
            source=JSONSource(str(sample_file), id_field="product_id"),
            storage=FileStorage(args.out or str(Path(tmp) / "index")),
            fields=FIELDS,
        ).build()
        print(f"sample={len(sample)} indexed in {time.perf_counter() - start:.1f} s")
        facets = {
            "category_path": FieldFacet("category_path", allow_overlap=True),
            "brand": FieldFacet("brand"),
            "secondhand": FieldFacet("secondhand"),
        }
        for title, query, filters in DEMO_QUERIES:
            began = time.perf_counter()
            res = app.faceted_search(query, facets=facets, filters=filters, limit=3)
            ms = (time.perf_counter() - began) * 1000
            print(f"\n{title}: {res.total} matches, {ms:.0f} ms")
            for hit in res.hits:
                print(f"  {hit.fields()['product_name'][:80]}")
            print("  categories:", list(res.facets["category_path"].items())[:6])
            print("  secondhand:", res.facets["secondhand"])
        app.close()


if __name__ == "__main__":
    main()
