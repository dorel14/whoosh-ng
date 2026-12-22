"""Fetch WANDS, index a tier with EcommerceSearchApplication and print the relevance baseline.

Usage: python examples/datasets/wands/run_wands.py --cache DIR [--tier small|full] [--out DIR]

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path

from whoosh_modern.appdata import fetch_file, load_manifest, sample_documents
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.evaluation import evaluate

GRADES = {"Exact": 2.0, "Partial": 1.0, "Irrelevant": 0.0}
HERE = Path(__file__).parent


def read_tsv(path: Path) -> list[dict[str, str]]:
    """Read a tab-separated file with a header (quotes are literal in WANDS)."""
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, help="download cache directory")
    parser.add_argument("--tier", default="small", help="manifest tier (small, full)")
    parser.add_argument("--out", help="index directory (default: temporary)")
    args = parser.parse_args()

    manifest = load_manifest(HERE / "manifest.yaml")
    paths = {f.name: fetch_file(f, args.cache) for f in manifest.files}
    docs = FastCSVSource(
        str(paths["product.tsv"]), id_field=manifest.id_field, delimiter="\t"
    ).iter_documents()
    sample = sample_documents(
        docs, manifest.id_field, manifest.sampling.tiers[args.tier], manifest.sampling.seed
    )
    # Unrated products have empty rating cells, which a NUMERIC field rejects.
    sample = [{k: v for k, v in d.items() if v not in ("", None)} for d in sample]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sample_file = Path(tmp) / "sample.jsonl"
        lines = (json.dumps(d, default=str) for d in sample)
        sample_file.write_text("\n".join(lines), encoding="utf-8")
        from whoosh_modern.storage import FileStorage

        out = args.out or str(Path(tmp) / "index")
        app = EcommerceSearchApplication(
            source=JSONSource(str(sample_file), id_field=manifest.id_field),
            storage=FileStorage(out),
        ).build()
        queries = {r["query_id"]: r["query"] for r in read_tsv(paths["query.tsv"])}
        qrels: dict[str, dict[str, float]] = {}
        for row in read_tsv(paths["label.tsv"]):
            qrels.setdefault(row["query_id"], {})[row["product_id"]] = GRADES[row["label"]]

        def search(text: str) -> list[str]:
            hits = app.search(text, group="or", limit=100)
            return [str(h[manifest.id_field]) for h in hits]

        k100 = evaluate(search, queries, qrels, k=100)
        k10 = evaluate(search, queries, qrels, k=10)
        app.close()
    print(f"tier={args.tier} docs={len(sample)} queries={len(k10.queries)}")
    m10 = k10.means
    print(
        f"nDCG@10={m10['ndcg']:.4f} MRR@10={m10['mrr']:.4f} Recall@100={k100.means['recall']:.4f}"
    )


if __name__ == "__main__":
    main()
