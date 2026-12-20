"""Backup manifest: what a backup contains, with integrity data.

The manifest is a JSON document listing every archived file with its size and
SHA-256. It is written last, so a backup without a valid manifest is partial
and never restorable. An optional HMAC-SHA256 signature (``manifest.sig``,
computed over the exact bytes of ``manifest.json`` with a caller-held key)
protects the whole archive: the digests it covers authenticate every file.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Any

from whoosh_modern.backup.errors import ManifestError, SignatureError

__all__ = ["FORMAT_VERSION", "BackupManifest", "ManifestFile", "sign", "verify_signature"]

FORMAT_VERSION = 1
"""Manifest format understood by this release."""


@dataclass(frozen=True)
class ManifestFile:
    """One archived file.

    Attributes:
        path: Path inside the backup, e.g. ``index/MAIN_ab12.seg``.
        size: Size in bytes.
        sha256: Hex SHA-256 of the content.
    """

    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class BackupManifest:
    """Description of one backup.

    Attributes:
        backup_id: Identifier (directory name in the destination).
        created_at: UTC creation time, ISO 8601.
        whoosh_ng_version: Library version that wrote the backup.
        index_name: Name of the index (``MAIN`` by default).
        generation: TOC generation the snapshot is pinned to.
        toc_version: Whoosh version recorded in that TOC.
        schema_fingerprint: ``schema_fingerprint`` of the index schema.
        files: Archived files.
        kind: ``"full"`` (incremental backups arrive with BKP-3).
        signed: Whether a ``manifest.sig`` accompanies the manifest.
    """

    backup_id: str
    created_at: str
    whoosh_ng_version: str
    index_name: str
    generation: int
    toc_version: Any
    schema_fingerprint: str
    files: tuple[ManifestFile, ...] = field(default_factory=tuple)
    kind: str = "full"
    signed: bool = False

    def to_bytes(self) -> bytes:
        """Serialise to canonical JSON (sorted keys, UTF-8)."""
        doc = {
            "format": FORMAT_VERSION,
            "backup_id": self.backup_id,
            "whoosh_ng_version": self.whoosh_ng_version,
            "created_at": self.created_at,
            "kind": self.kind,
            "parent": None,
            "index": {
                "name": self.index_name,
                "generation": self.generation,
                "toc_version": self.toc_version,
                "schema_fingerprint": self.schema_fingerprint,
            },
            "files": [{"path": f.path, "size": f.size, "sha256": f.sha256} for f in self.files],
            "signature": "hmac-sha256" if self.signed else None,
        }
        return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> BackupManifest:
        """Parse a manifest.

        Raises:
            ManifestError: If the document is malformed or of another format.
        """
        try:
            doc = json.loads(data.decode("utf-8"))
            if doc["format"] != FORMAT_VERSION:
                raise ManifestError(f"Unsupported backup format {doc['format']!r}")
            idx = doc["index"]
            files = tuple(
                ManifestFile(str(f["path"]), int(f["size"]), str(f["sha256"])) for f in doc["files"]
            )
            return cls(
                backup_id=str(doc["backup_id"]),
                created_at=str(doc["created_at"]),
                whoosh_ng_version=str(doc["whoosh_ng_version"]),
                index_name=str(idx["name"]),
                generation=int(idx["generation"]),
                toc_version=idx.get("toc_version"),
                schema_fingerprint=str(idx["schema_fingerprint"]),
                files=files,
                kind=str(doc.get("kind", "full")),
                signed=doc.get("signature") is not None,
            )
        except ManifestError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ManifestError(f"Malformed backup manifest: {exc!r}") from exc


def sign(manifest_bytes: bytes, key: bytes) -> str:
    """Return the hex HMAC-SHA256 of ``manifest_bytes``."""
    return hmac.new(key, manifest_bytes, hashlib.sha256).hexdigest()


def verify_signature(manifest_bytes: bytes, signature: str | None, key: bytes) -> None:
    """Check a signature in constant time.

    Raises:
        SignatureError: If the signature is absent or wrong (wrong key or
            tampered manifest).
    """
    if not signature:
        raise SignatureError("The backup is not signed but a key was given")
    if not hmac.compare_digest(sign(manifest_bytes, key), signature.strip()):
        raise SignatureError("Manifest signature mismatch (wrong key or tampered backup)")
