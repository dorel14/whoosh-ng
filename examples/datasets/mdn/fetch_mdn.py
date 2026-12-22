"""Fetch a pinned MDN subtree, index it with DocumentationSearchApplication, print the baseline.

Usage: python examples/datasets/mdn/fetch_mdn.py --cache DIR [--out DIR]

Needs git. The subtree is fetched with a shallow, blobless, sparse clone of the pinned
commit and checked against the git tree id of the manifest. The queries are known-item
lookups (query -> the page documenting it) written for this repository.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

from whoosh_modern.appdata import DatasetFile, fetch_file
from whoosh_modern.apps import DocumentationSearchApplication
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.evaluation import evaluate
from whoosh_modern.storage import FileStorage

HERE = Path(__file__).parent
SITE = "https://developer.mozilla.org/en-US/docs/"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def checkout(source: dict[str, Any], cache: Path) -> Path:
    """Return the subtree directory at the pinned commit, verified by its git tree id."""
    repo = cache / "mdn-content"
    if not repo.exists():
        repo.mkdir(parents=True)
        git("init", "-q", cwd=repo)
        git("remote", "add", "origin", source["url"], cwd=repo)
    git("sparse-checkout", "set", source["subtree"], cwd=repo)
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", source["commit"], cwd=repo)
    git("checkout", "-q", "--force", "FETCH_HEAD", cwd=repo)
    tree = git("rev-parse", f"HEAD:{source['subtree']}", cwd=repo)
    if tree != source["tree"]:
        raise SystemExit(f"tree mismatch: expected {source['tree']}, got {tree}")
    return repo / source["subtree"]


def parse_page(path: Path, root: Path) -> dict[str, str]:
    """Turn one ``index.md`` into a document (front matter, headings, body)."""
    _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
    meta = yaml.safe_load(front)
    page = path.parent.relative_to(root).as_posix()
    return {
        "id": page,
        "title": str(meta["title"]),
        "headings": " ".join(
            line.lstrip("# ") for line in body.splitlines() if line.startswith("#")
        ),
        "body": body,
        "section": page.split("/")[0],
        "product": "javascript",
        "language": "en-US",
        "url": SITE + str(meta["slug"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, help="download cache directory")
    parser.add_argument("--out", help="index directory (default: temporary)")
    args = parser.parse_args()
    cache = Path(args.cache)
    manifest = yaml.safe_load((HERE / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][0]
    fetch_file(DatasetFile(entry["name"], entry["url"], entry["sha256"]), cache)  # license text
    root = checkout(manifest["source"], cache)
    docs = [parse_page(p, root) for p in sorted(root.rglob("index.md"))]
    with (HERE / manifest["queries"]).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    queries = {str(i): r["query"] for i, r in enumerate(rows)}
    qrels = {str(i): {r["page"]: 1.0} for i, r in enumerate(rows)}
    missing = {r["page"] for r in rows} - {d["id"] for d in docs}
    if missing:
        raise SystemExit(f"queries point to unknown pages: {sorted(missing)}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sample = Path(tmp) / "pages.jsonl"
        sample.write_text("\n".join(json.dumps(d) for d in docs), encoding="utf-8")
        app = DocumentationSearchApplication(
            source=JSONSource(str(sample), id_field="id"),
            storage=FileStorage(args.out or str(Path(tmp) / "ix")),
        ).build()

        def search(text: str) -> list[str]:
            return [str(h["id"]) for h in app.search(text, group="or", limit=10)]

        report = evaluate(search, queries, qrels, k=10)
        top1 = sum(search(r["query"])[:1] == [r["page"]] for r in rows) / len(rows)
        app.close()
    print(f"pages={len(docs)} queries={len(queries)} commit={manifest['source']['commit'][:8]}")
    print(f"MRR@10={report.means['mrr']:.4f} success@1={top1:.4f}")


if __name__ == "__main__":
    main()
