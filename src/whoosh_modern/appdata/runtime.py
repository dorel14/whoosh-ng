"""Fetch with checksum, deterministic sampling, index import and relevance report.

Nothing downloaded is ever executed: files are only hashed and parsed as data.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import hashlib
import heapq
import os
import tempfile
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from whoosh.fields import ID
from whoosh.index import Index
from whoosh_modern.appdata.manifest import AppDatasetManifest, DatasetFile
from whoosh_modern.evaluation import EvaluationReport, evaluate, load_qrels

__all__ = [
    "ChecksumError",
    "evaluate_dataset",
    "fetch_file",
    "import_dataset",
    "load_queries",
    "sample_documents",
]

_SCHEMES = {"http", "https", "file"}


class ChecksumError(ValueError):
    """Raised when a file's sha256 differs from the manifest."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_file(entry: DatasetFile, cache_dir: str | Path) -> Path:
    """Download ``entry`` into ``cache_dir`` and verify its sha256.

    A cached file with the right checksum is reused. ``entry.url`` is an
    http(s) or file:// URL, or a plain local path.

    Raises:
        ChecksumError: On a mismatch; the bad download is discarded.
        ValueError: On an unsupported URL scheme.
    """
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / entry.name
    if dest.exists() and _sha256(dest) == entry.sha256:
        return dest
    parsed = urlparse(entry.url)
    if len(parsed.scheme) <= 1:  # plain path, including "C:\..."
        url = Path(entry.url).resolve().as_uri()
    elif parsed.scheme in _SCHEMES:
        url = entry.url
    else:
        raise ValueError(f"unsupported URL scheme {parsed.scheme!r}: use http, https or file")
    fd, tmp_name = tempfile.mkstemp(dir=cache, suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 - scheme checked above
            while chunk := resp.read(1 << 20):
                out.write(chunk)
        actual = _sha256(tmp)
        if actual != entry.sha256:
            raise ChecksumError(
                f"{entry.name}: sha256 mismatch (expected {entry.sha256}, got {actual})"
            )
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def sample_documents(
    docs: Iterable[dict[str, Any]], id_field: str, size: int, seed: int
) -> list[dict[str, Any]]:
    """Return the ``size`` documents with the smallest ``sha256(seed:id)``.

    The choice depends only on the ids and the seed, not on input order, the
    platform or the Python version, and a smaller tier is a subset of a larger
    one. Documents come back in input order.
    """

    def key(item: tuple[int, dict[str, Any]]) -> bytes:
        if id_field not in item[1]:
            raise ValueError(f"document #{item[0]} has no id field {id_field!r}")
        return hashlib.sha256(f"{seed}:{item[1][id_field]}".encode()).digest()

    picked = heapq.nsmallest(size, enumerate(docs), key=key)
    return [doc for _, doc in sorted(picked, key=lambda p: p[0])]


def _source(path: Path, fmt: str, id_field: str) -> Any:
    from whoosh_modern.data_sources.fast_csv import FastCSVSource
    from whoosh_modern.data_sources.json import JSONSource
    from whoosh_modern.data_sources.parquet_ds import ParquetSource

    if fmt in ("json", "jsonl"):
        return JSONSource(str(path), id_field=id_field)
    if fmt == "csv":
        return FastCSVSource(str(path), id_field=id_field)
    return ParquetSource(str(path), id_field=id_field)


def _documents(manifest: AppDatasetManifest, cache_dir: Path) -> tuple[Any, Path]:
    entry = manifest.file(manifest.documents)
    path = fetch_file(entry, cache_dir)
    return _source(path, entry.format, manifest.id_field), path


def import_dataset(
    manifest: AppDatasetManifest,
    tier: str,
    cache_dir: str | Path,
    create_index: Callable[[Any], Index],
) -> int:
    """Fetch the documents file, sample ``tier`` and add it to a new index.

    Args:
        manifest: A validated manifest.
        tier: A key of ``manifest.sampling.tiers``.
        cache_dir: Download cache.
        create_index: Receives the discovered schema, returns an empty index.

    Returns:
        The number of documents indexed.
    """
    if tier not in manifest.sampling.tiers:
        raise ValueError(f"unknown tier {tier!r}; available: {', '.join(manifest.sampling.tiers)}")
    source, _ = _documents(manifest, Path(cache_dir))
    schema = source.discover_schema()
    # The id must be a stored term so search hits can be matched to qrels.
    if manifest.id_field not in schema:
        raise ValueError(f"id field {manifest.id_field!r} not found in the dataset documents")
    schema.remove(manifest.id_field)
    schema.add(manifest.id_field, ID(stored=True, unique=True))
    sample = sample_documents(
        source.iter_documents(),
        manifest.id_field,
        manifest.sampling.tiers[tier],
        manifest.sampling.seed,
    )
    index = create_index(schema)
    with index.writer() as writer:
        for doc in sample:
            writer.add_document(**{k: v for k, v in doc.items() if k in schema})
    return len(sample)


def load_queries(path: str | Path) -> dict[str, str]:
    """Read a queries file: one ``query_id<TAB>query text`` per line (``#`` comments)."""
    queries: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.rstrip("\r\n")
            if not text.strip() or text.startswith("#"):
                continue
            query_id, sep, query = text.partition("\t")
            if not sep or not query.strip():
                raise ValueError(f"{path}:{number}: expected 'query_id<TAB>query text'")
            queries[query_id.strip()] = query.strip()
    return queries


def evaluate_dataset(
    manifest: AppDatasetManifest,
    cache_dir: str | Path,
    search: Callable[[str], Iterable[Any]],
    *,
    k: int = 10,
) -> EvaluationReport:
    """Fetch the queries and qrels files of ``manifest`` and run a relevance report."""
    if not (manifest.queries and manifest.qrels):
        raise ValueError(f"manifest {manifest.name!r} declares no queries and qrels")
    queries = load_queries(fetch_file(manifest.file(manifest.queries), cache_dir))
    qrels = load_qrels(fetch_file(manifest.file(manifest.qrels), cache_dir))
    return evaluate(search, queries, qrels, k=k)
