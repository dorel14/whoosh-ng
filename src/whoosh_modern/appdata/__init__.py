"""Search application dataset manifests: format, checksummed fetch, sampling, import.

A ``manifest.yaml`` describes a public dataset (source, license, files with sha256,
sampling tiers, queries and relevance judgments) without bundling its raw data.
This package validates manifests, downloads files into a cache while verifying
their checksum, selects a deterministic sample per tier, imports the documents
into an index and runs a relevance report. Not to be confused with
:mod:`whoosh_modern.datasets` (saved mapping specs).

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from whoosh_modern.appdata.manifest import (
    AppDatasetManifest,
    DatasetFile,
    License,
    ManifestError,
    Sampling,
    load_manifest,
)
from whoosh_modern.appdata.runtime import (
    ChecksumError,
    evaluate_dataset,
    fetch_file,
    import_dataset,
    load_queries,
    sample_documents,
)

__all__ = [
    "AppDatasetManifest",
    "ChecksumError",
    "DatasetFile",
    "License",
    "ManifestError",
    "Sampling",
    "evaluate_dataset",
    "fetch_file",
    "import_dataset",
    "load_manifest",
    "load_queries",
    "sample_documents",
]
