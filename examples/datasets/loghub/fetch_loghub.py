"""Fetch the pinned LogHub Apache and OpenSSH samples, index them, print the demo baseline.

Usage: python examples/datasets/loghub/fetch_loghub.py --cache DIR --accept-loghub-terms

LogHub data is for research or academic use under the LogHub terms (printed without the
flag). Queries are our own: each has a regex that a matching line must satisfy; the
script reports, per query, the hits, the lines in the data that satisfy the regex
(the expected count), and the precision and recall of the search against them.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import csv
import re
import tempfile
import time
from pathlib import Path

import yaml

from whoosh_modern.appdata import DatasetFile, fetch_file
from whoosh_modern.apps import LogSearchApplication
from whoosh_modern.storage import FileStorage

HERE = Path(__file__).parent
FORMATS = {"apache": ("Apache_2k.log", 2005), "openssh": ("OpenSSH_2k.log", 2015)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, help="download cache directory")
    parser.add_argument("--accept-loghub-terms", action="store_true", help="accept the terms")
    args = parser.parse_args()
    manifest = yaml.safe_load((HERE / "manifest.yaml").read_text(encoding="utf-8"))
    if not args.accept_loghub_terms:
        print(manifest["license"]["terms"])
        raise SystemExit(
            "LogHub data is for research or academic use under these terms. "
            "Re-run with --accept-loghub-terms to accept them and download."
        )
    paths = {
        f["name"]: fetch_file(DatasetFile(f["name"], f["url"], f["sha256"]), args.cache)
        for f in manifest["files"]
    }
    with (HERE / manifest["queries"]).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    print("dataset  query  hits  expected  precision  recall  ms")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, (filename, year) in FORMATS.items():
            lines = paths[filename].read_text(encoding="utf-8").splitlines()
            app = LogSearchApplication.from_lines(
                lines, name, year=year, service=name, storage=FileStorage(str(Path(tmp) / name))
            ).build()
            for row in (r for r in rows if r["dataset"] == name):
                check = re.compile(row["check"], re.I)
                expected = sum(bool(check.search(line)) for line in lines)
                start = time.perf_counter()
                hits = [h["raw"] for h in app.search(row["query"], limit=None)]
                ms = (time.perf_counter() - start) * 1000
                good = sum(bool(check.search(raw)) for raw in hits)
                precision = good / len(hits) if hits else 0.0
                recall = good / expected if expected else 0.0
                print(
                    f"{name}  {row['query']}  {len(hits)}  {expected}  "
                    f"{precision:.3f}  {recall:.3f}  {ms:.1f}"
                )
            app.close()


if __name__ == "__main__":
    main()
