---
title: "Application Datasets"
sidebar_position: 75
---

# Application Datasets

A `manifest.yaml` describes a public dataset for a demo or a benchmark without bundling its raw data: where it comes from, its license, the files with their sha256, how to sample it, and optional queries and relevance judgments. The loader validates the manifest, downloads each file into a cache while checking its checksum, picks a deterministic sample per size tier, indexes it, and runs a relevance report.

> **Module:** `whoosh_modern.appdata`

This is not `whoosh_modern.datasets`, which stores saved mapping specs. The datasets themselves are meant to live in a separate repository; this repository only holds the format and the loader.

## Manifest

```yaml
name: ecommerce-tiny
date: 2026-12-21            # download or pinning date
source:
  url: https://example.org/project
  commit: 0123abc           # or version: pins the exact data
license:
  name: MIT
  attribution: "Data by Example Project"
  redistribution_reviewed: false
  notes: Checked on the exact files, not only on the repository.
files:
  - {name: products.csv, url: "https://example.org/products.csv", sha256: "<64 hex>"}
  - {name: queries.tsv,  url: "https://example.org/queries.tsv",  sha256: "<64 hex>"}
  - {name: qrels.txt,    url: "https://example.org/qrels.txt",    sha256: "<64 hex>"}
documents: products.csv     # one of the files; json, jsonl, csv or parquet
id_field: product_id
preprocessing: ["dropped rows without a title"]
sampling:
  seed: 42
  tiers: {small: 5000, medium: 100000}
queries: queries.tsv        # optional
qrels: qrels.txt            # optional
schema: {}                  # free-form mapping hint
```

Missing or invalid fields raise `ManifestError` with the field path. File names must be plain names (no directory), checksums 64 hex characters, and `documents`, `queries` and `qrels` must refer to a listed file.

## Use

```python
from whoosh.filedb.filestore import FileStorage
from whoosh_modern.appdata import evaluate_dataset, import_dataset, load_manifest

manifest = load_manifest("manifest.yaml")
import_dataset(manifest, "small", "cache/", lambda schema: FileStorage("ix").create_index(schema))
report = evaluate_dataset(manifest, "cache/", my_search_function)  # id list per query text
```

- `fetch_file(entry, cache_dir)` accepts `https://`, `file://` URLs or local paths, verifies the sha256, and raises `ChecksumError` on mismatch (the download is discarded). Downloaded files are only hashed and parsed as data, never executed.
- `sample_documents(docs, id_field, size, seed)` keeps the documents with the smallest `sha256("seed:id")`. The result does not depend on input order, platform or Python version, and a smaller tier is a subset of a larger one.
- `import_dataset` uses the existing JSON/JSONL, CSV and Parquet data sources and stores the id field as a unique stored `ID`.
- Queries are `query_id<TAB>text` lines; qrels use the TREC or BEIR format read by `whoosh_modern.evaluation.load_qrels`.

## License checklist

- Never commit third-party raw data: commit manifests and download scripts with checksums.
- Verify the license of the exact downloaded files, not only the repository.
- Record the attribution to display and whether redistribution was reviewed.
- Pin a commit or version and record the download date.
