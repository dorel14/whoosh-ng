"""Manifest model and validated loader for ``manifest.yaml``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from whoosh_modern.config.loader import load_yaml

__all__ = [
    "AppDatasetManifest",
    "DatasetFile",
    "License",
    "ManifestError",
    "Sampling",
    "load_manifest",
]

_SHA256 = re.compile(r"[0-9a-f]{64}")
_FORMATS = ("json", "jsonl", "csv", "parquet")


class ManifestError(ValueError):
    """Raised when a manifest is missing a field or holds an invalid value."""


@dataclass(frozen=True)
class DatasetFile:
    """One downloadable file: ``name`` is its cache file name (no directory)."""

    name: str
    url: str
    sha256: str
    format: str = ""


@dataclass(frozen=True)
class License:
    """License of the exact downloaded files and the attribution to display."""

    name: str
    attribution: str = ""
    redistribution_reviewed: bool = False
    notes: str = ""


@dataclass(frozen=True)
class Sampling:
    """Deterministic sampling: ``tiers`` maps a tier name to a document count."""

    seed: int
    tiers: dict[str, int]


@dataclass(frozen=True)
class AppDatasetManifest:
    """A validated dataset manifest."""

    name: str
    date: str
    source: dict[str, Any]
    files: tuple[DatasetFile, ...]
    license: License
    sampling: Sampling
    id_field: str
    documents: str
    preprocessing: tuple[str, ...] = ()
    schema_hint: dict[str, Any] = field(default_factory=dict)
    queries: str = ""
    qrels: str = ""

    def file(self, name: str) -> DatasetFile:
        """Return the file called ``name``."""
        for item in self.files:
            if item.name == name:
                return item
        raise ManifestError(f"no file named {name!r} in manifest {self.name!r}")


def _req(data: dict[str, Any], key: str, kind: type, where: str) -> Any:
    if key not in data:
        raise ManifestError(f"{where}: missing required field {key!r}")
    value = data[key]
    if (
        not isinstance(value, kind)
        or (kind is int and isinstance(value, bool))
        or (kind is str and not value.strip())
    ):
        raise ManifestError(f"{where}.{key}: expected a non-empty {kind.__name__}, got {value!r}")
    return value


def _file(raw: Any, index: int) -> DatasetFile:
    where = f"files[{index}]"
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: expected a mapping")
    name = _req(raw, "name", str, where)
    if name != Path(name).name or name in (".", ".."):  # no path traversal out of the cache
        raise ManifestError(f"{where}.name: {name!r} must be a plain file name")
    sha = str(_req(raw, "sha256", str, where)).lower()
    if not _SHA256.fullmatch(sha):
        raise ManifestError(f"{where}.sha256: expected 64 hex characters")
    fmt = str(raw.get("format") or Path(name).suffix.lstrip(".")).lower()
    return DatasetFile(name, _req(raw, "url", str, where), sha, fmt)


def parse_manifest(data: Any) -> AppDatasetManifest:
    """Validate a parsed manifest mapping.

    Raises:
        ManifestError: On any missing or invalid field.
    """
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a mapping")
    source = _req(data, "source", dict, "manifest")
    _req(source, "url", str, "source")
    if not (source.get("commit") or source.get("version")):
        raise ManifestError("source: 'commit' or 'version' is required to pin the data")
    raw_files = _req(data, "files", list, "manifest")
    if not raw_files:
        raise ManifestError("files: at least one file is required")
    files = tuple(_file(f, i) for i, f in enumerate(raw_files))
    lic = _req(data, "license", dict, "manifest")
    sampling = _req(data, "sampling", dict, "manifest")
    tiers = _req(sampling, "tiers", dict, "sampling")
    if not tiers or any(
        not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in tiers.values()
    ):
        raise ManifestError("sampling.tiers: expected tier name -> positive document count")
    seed = _req(sampling, "seed", int, "sampling")
    manifest = AppDatasetManifest(
        name=_req(data, "name", str, "manifest"),
        date=str(data.get("date") or ""),
        source=source,
        files=files,
        license=License(
            _req(lic, "name", str, "license"),
            str(lic.get("attribution", "")),
            bool(lic.get("redistribution_reviewed", False)),
            str(lic.get("notes", "")),
        ),
        sampling=Sampling(seed, {str(k): v for k, v in tiers.items()}),
        id_field=_req(data, "id_field", str, "manifest"),
        documents=_req(data, "documents", str, "manifest"),
        preprocessing=tuple(str(s) for s in data.get("preprocessing") or ()),
        schema_hint=dict(data.get("schema") or {}),
        queries=str(data.get("queries") or ""),
        qrels=str(data.get("qrels") or ""),
    )
    if not manifest.date:
        raise ManifestError("manifest: missing required field 'date'")
    names = {f.name for f in files}
    for key in ("documents", "queries", "qrels"):
        ref = getattr(manifest, key)
        if ref and ref not in names:
            raise ManifestError(f"{key}: {ref!r} is not listed in files")
    if manifest.documents and manifest.file(manifest.documents).format not in _FORMATS:
        raise ManifestError(f"documents: format must be one of {', '.join(_FORMATS)}")
    return manifest


def load_manifest(path: str | Path) -> AppDatasetManifest:
    """Read and validate a ``manifest.yaml`` file.

    Raises:
        ManifestError: On any missing or invalid field.
        FileNotFoundError: If the file does not exist.
    """
    return parse_manifest(load_yaml(path))
