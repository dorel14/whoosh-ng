"""Open Search Studio on WANDS with real embeddings (MiniLM through libembedding-ng).

Usage: python examples/datasets/wands/studio_wands.py --cache DIR [--tier small|full]
       [--vectors FILE.npz] [--port 8080] [--no-browser]

The first run downloads WANDS, computes the product vectors (about 130 products per
second on 2 CPU cores) and builds the index; later runs reuse both. ``--vectors`` takes
vectors computed elsewhere. Needs whoosh-ng, whoosh-ng-studio, numpy and libembedding-ng.

Queries and judgments are ready for the evaluation page: ``queries.tsv``, ``qrels.txt``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from run_wands import GRADES, HERE, read_tsv

from whoosh_modern.appdata import fetch_file, load_manifest, sample_documents
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MAX_TOKENS = 128
BATCH = 1024


def embedding_text(doc: dict[str, Any]) -> str:
    """Return the text embedded for a product: name, class, start of the description."""
    name, kind = doc.get("product_name") or "", doc.get("product_class") or ""
    return f"{name}. {kind}. {str(doc.get('product_description') or '')[:400]}"


def product_vectors(docs: list[dict[str, Any]], embedder: Any, path: Path) -> dict[str, Any]:
    """Return product id -> vector, computing and saving the ones missing from ``path``."""
    vectors: dict[str, Any] = {}
    if path.exists():
        with np.load(path) as saved:
            vectors = dict(zip(saved["ids"].tolist(), saved["vectors"], strict=True))
    missing = [d for d in docs if str(d["product_id"]) not in vectors]
    for start in range(0, len(missing), BATCH):
        batch = missing[start : start + BATCH]
        found = embedder.embed_batch([embedding_text(d) for d in batch])
        for doc, vector in zip(batch, found, strict=True):
            vectors[str(doc["product_id"])] = np.asarray(vector, dtype=np.float16)
        print(f"embedded {start + len(batch)} / {len(missing)}", flush=True)
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path, ids=np.array(list(vectors)), vectors=np.stack([*vectors.values()])
        )
    return vectors


def build_application(cache: Path, tier: str, vectors_path: Path | None = None) -> Any:
    """Build (or open) the WANDS application, with its vectors and the query embedder."""
    manifest = load_manifest(HERE / "manifest.yaml")
    paths = {f.name: fetch_file(f, cache) for f in manifest.files}
    source = FastCSVSource(
        str(paths["product.tsv"]), id_field=manifest.id_field, delimiter="\t"
    ).iter_documents()
    size = manifest.sampling.tiers[tier]
    docs = sample_documents(source, manifest.id_field, size, manifest.sampling.seed)
    # Unrated products have empty rating cells, which a NUMERIC field rejects.
    docs = [{k: v for k, v in d.items() if v not in ("", None)} for d in docs]

    embedder = LibEmbeddingProvider(MODEL, max_length=MAX_TOKENS)
    vectors = product_vectors(docs, embedder, vectors_path or cache / "wands-minilm-l6-v2.npz")
    provider = NumpyProvider()
    keys = [str(d["product_id"]) for d in docs]
    provider.add([(k, vectors[k].astype(np.float32).tolist()) for k in keys])

    work = cache / f"studio-{tier}"
    work.mkdir(parents=True, exist_ok=True)
    products, index = work / "products.jsonl", work / "index"
    if not products.exists():
        lines = (json.dumps(d, default=str) for d in docs)
        products.write_text("\n".join(lines), encoding="utf-8")
    app = EcommerceSearchApplication(
        source=JSONSource(str(products), id_field=manifest.id_field),
        storage=FileStorage(str(index)),
        vector_provider=provider,
        embedding_provider=embedder,
    )
    app = app.open() if any(index.glob("*.toc")) else app.build()

    queries = read_tsv(paths["query.tsv"])
    text = "\n".join(f"{r['query_id']}\t{r['query']}" for r in queries)
    (work / "queries.tsv").write_text(text, encoding="utf-8")
    known = set(keys)
    qrels = (
        f"{r['query_id']} 0 {r['product_id']} {int(GRADES[r['label']])}"
        for r in read_tsv(paths["label.tsv"])
        if r["product_id"] in known
    )
    (work / "qrels.txt").write_text("\n".join(qrels), encoding="utf-8")
    return app


def main() -> None:
    from whoosh_ng_studio import LocalBackend, run

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path, help="download and index directory")
    parser.add_argument("--tier", default="small", help="manifest tier (small, full)")
    parser.add_argument("--vectors", type=Path, help="product vectors (.npz) to reuse")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args()
    hub = SearchHub()
    hub.register("wands", build_application(args.cache, args.tier, args.vectors))
    work = args.cache / f"studio-{args.tier}"
    run(
        LocalBackend(hub),
        port=args.port,
        show=not args.no_browser,
        eval_roots=[work],
        data_dir=work / "studio-data",
    )


if __name__ == "__main__":
    main()
