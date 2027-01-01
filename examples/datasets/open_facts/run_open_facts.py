"""Build the Open Facts catalog with EcommerceSearchApplication, and open it in Search Studio.

Usage: python examples/datasets/open_facts/run_open_facts.py --cache DIR [--tier tiny|small]
       [--no-vectors] [--vectors FILE.npz] [--studio] [--port 8080] [--no-browser]

The first run downloads the products, keeps a stratified sample, computes its vectors with a
multilingual model (about 290 products per second on 2 CPU cores) and builds the index;
later runs reuse them. Without ``--studio``, it prints the result of each demo scenario.

Needs whoosh-ng, pyarrow and huggingface_hub; numpy and libembedding-ng for the vectors;
whoosh-ng-studio for ``--studio``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from whoosh_modern.appdata import fetch_file, load_manifest
from whoosh_modern.appdata.open_facts import (
    ATTRIBUTION,
    deduplicate,
    normalize_product,
    read_parquet,
    stratified_sample,
)
from whoosh_modern.appdata.vectors import cached_vectors
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.apps.products import PRODUCT_LANGUAGES, embedding_text
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.storage import FileStorage

HERE = Path(__file__).parent
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MAX_TOKENS = 64


def food_rows(manifest: Any) -> Iterator[dict[str, Any]]:
    """Read some row groups of the remote food file, drawn with the sampling seed."""
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem

    source, food = manifest.source, manifest.source["food"]
    address = f"datasets/{source['repository']}@{source['commit']}/{food['file']}"
    with HfFileSystem().open(address, "rb", block_size=1 << 20) as remote:
        total = pq.ParquetFile(remote).metadata.num_row_groups
        wanted = min(food["row_groups"], total)
        groups = sorted(random.Random(manifest.sampling.seed).sample(range(total), wanted))
        yield from read_parquet(remote, row_groups=groups)


def products(manifest: Any, cache: Path) -> Iterator[dict[str, Any]]:
    """Yield the canonical products worth a place in a demo: named, with a brand or category."""
    for entry in manifest.files:
        name = entry.name.removesuffix(".parquet")
        for row in read_parquet(fetch_file(entry, cache)):
            yield from _useful(row, name)
    for row in food_rows(manifest):
        yield from _useful(row, "food")


def _useful(row: dict[str, Any], source: str) -> Iterator[dict[str, Any]]:
    doc = normalize_product(row, source)
    if doc is not None and ("brands" in doc or "categories" in doc):
        yield doc


def sample(cache: Path, tier: str) -> Path:
    """Write the products of ``tier`` to ``cache`` as JSON lines (once) and return the file."""
    manifest = load_manifest(HERE / "manifest.yaml")
    size, seed = manifest.sampling.tiers[tier], manifest.sampling.seed
    target = cache / f"products-{tier}-{manifest.source['commit'][:8]}-{seed}.jsonl"
    if not target.exists():
        cache.mkdir(parents=True, exist_ok=True)
        picked = stratified_sample(deduplicate(products(manifest, cache)), size, seed)
        part = target.with_suffix(".part")
        with part.open("w", encoding="utf-8", newline="\n") as out:
            out.writelines(json.dumps(d, ensure_ascii=False, default=str) + "\n" for d in picked)
        part.replace(target)
    return target


def read_sample(path: Path) -> Iterator[dict[str, Any]]:
    """Yield the sampled products, with their dates."""
    from datetime import datetime

    with path.open(encoding="utf-8") as lines:
        for line in lines:
            doc = json.loads(line)
            if "last_modified" in doc:
                doc["last_modified"] = datetime.fromisoformat(doc["last_modified"])
            yield doc


def build_application(
    cache: Path, tier: str, *, vectors: bool = True, vectors_file: Path | None = None
) -> EcommerceSearchApplication:
    """Build the catalog, or open the index of an earlier run."""
    path = sample(cache, tier)
    options: dict[str, Any] = {}
    if vectors:
        from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider
        from whoosh_modern.vector.numpy_provider import NumpyProvider

        embedder = LibEmbeddingProvider(MODEL, max_length=MAX_TOKENS)
        provider = NumpyProvider()
        provider.add(
            cached_vectors(
                list(read_sample(path)),
                "product_id",
                embedding_text,
                embedder,
                vectors_file or cache / "open-facts-multilingual-minilm.npz",
                progress=lambda done, total: print(f"embedded {done} / {total}", flush=True),
            )
        )
        options = {"vector_provider": provider, "embedding_provider": embedder}
    index = cache / f"index-{tier}"
    app = EcommerceSearchApplication(
        source=IterableSource(lambda: read_sample(path), id_field="product_id", sample_size=1),
        storage=FileStorage(str(index)),
        languages=PRODUCT_LANGUAGES,
        **options,
    )
    return app.open() if any(index.glob("*.toc")) else app.build()


def scenarios() -> list[dict[str, Any]]:
    """Read the demo scenarios."""
    return yaml.safe_load((HERE / "scenarios.yaml").read_text(encoding="utf-8"))


def show_scenarios(app: EcommerceSearchApplication) -> None:
    """Run the demo scenarios of ``scenarios.yaml`` and print their first results."""
    for scenario in scenarios():
        mode, query = scenario["mode"], scenario["query"]
        print(f"\n{scenario['name']}: {query!r} ({mode})  [{scenario['shows']}]")
        if mode == "lexical":
            hits = app.search(
                query,
                language=scenario.get("language"),
                fuzzy=scenario.get("fuzzy", False),
                limit=5,
            )
            found = [hit.fields() for hit in hits]
            print(f"  {len(hits)} products")
        elif not app.can_embed:
            print("  skipped: needs the vectors")
            continue
        elif mode == "vector":
            found = [hit.fields for hit in app.vector_search(query, limit=5)]
        else:
            found = [
                hit.fields
                for hit in app.hybrid_search(query, limit=5, group=scenario.get("group", "and"))
            ]
        for doc in found:
            brand = f" ({doc['brands']})" if doc.get("brands") else ""
            print(f"  {doc['product_id']:<22} {doc['product_name']}{brand}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path, help="download and index directory")
    parser.add_argument("--tier", default="small", help="manifest tier (tiny, small)")
    parser.add_argument("--no-vectors", action="store_true", help="lexical search only")
    parser.add_argument("--vectors", type=Path, help="product vectors (.npz) to reuse")
    parser.add_argument("--studio", action="store_true", help="open Search Studio")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args()
    app = build_application(
        args.cache, args.tier, vectors=not args.no_vectors, vectors_file=args.vectors
    )
    print(f"{app.index.doc_count():,} products. Data: {ATTRIBUTION}")
    if not args.studio:
        show_scenarios(app)
        app.close()
        return
    from whoosh_modern.searching.hub import SearchHub
    from whoosh_ng_studio import LocalBackend, Scenario, run

    examples = [
        Scenario(
            query=item["query"],
            mode=item["mode"],
            language=item.get("language"),
            group=item.get("group", "and"),
            fuzzy=item.get("fuzzy", False),
            **item["studio"],
        )
        for item in scenarios()
    ]
    hub = SearchHub()
    hub.register("open-facts", app)
    run(
        LocalBackend(hub),
        port=args.port,
        show=not args.no_browser,
        data_dir=args.cache / "studio-data",
        images=True,
        scenarios={"open-facts": examples},
        labels={"open-facts": yaml.safe_load((HERE / "labels.yaml").read_text(encoding="utf-8"))},
    )


if __name__ == "__main__":
    main()
