"""Helpers of ``SearchApplication.backup`` / ``restore``.

Turns the ``backup:`` configuration block into a destination, state stores and
an HMAC key, and produces the secret-free configuration document archived with
each backup. Secrets follow the rule of the data-source layer: ``env:`` and
``keyring:`` references are kept as references (they are not secret), inline
secrets are masked with ``***``. A restored configuration therefore never
contains a credential.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

from whoosh_modern.backup.destinations import BackupDestination, LocalDestination
from whoosh_modern.backup.errors import BackupError
from whoosh_modern.backup.stores import DirectoryStore, FileStore, SQLiteStore, StateStore
from whoosh_modern.data_sources.secrets import (
    MASK,
    is_secret_ref,
    is_sensitive_key,
    redact_url,
    resolve_secret,
)
from whoosh_modern.data_sources.errors import SecretResolutionError

__all__ = ["build_stores", "resolve_destination", "resolve_hmac_key", "scrub_config"]

_INLINE_REF = re.compile(r"\$\{(?:env|keyring):[^}]+\}")


def _scrub_text(value: str) -> str:
    """Mask URL/DSN credentials while keeping ``${env:...}`` references."""
    if is_secret_ref(value):
        return value
    refs: list[str] = []

    def _hold(match: re.Match[str]) -> str:
        refs.append(match.group(0))
        return f"REFPLACEHOLDER{len(refs) - 1}X"

    masked = redact_url(_INLINE_REF.sub(_hold, value))
    for i, ref in enumerate(refs):
        masked = masked.replace(f"REFPLACEHOLDER{i}X", ref)
    return masked


def scrub_config(value: Any) -> Any:
    """Return a JSON-ready copy of a configuration with inline secrets masked.

    String values of sensitive keys (``password``, ``token``, ``api_key``,
    ``hmac_key``...) are replaced by ``***`` unless they are ``env:`` or
    ``keyring:`` references; URLs and DSNs have their credentials masked.

    Args:
        value: A mapping, sequence or scalar (typically ``model_dump(mode="json")``).

    Returns:
        The scrubbed copy.
    """
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if (is_sensitive_key(k) or k == "hmac_key") and isinstance(v, str):
                out[str(k)] = v if is_secret_ref(v) else MASK
            else:
                out[str(k)] = scrub_config(v)
        return out
    if isinstance(value, list | tuple):
        return [scrub_config(v) for v in value]
    if isinstance(value, str):
        return _scrub_text(value)
    return value


def config_document(config: Any) -> dict[str, Any] | None:
    """Return the secret-free configuration document of an application, if any."""
    if config is None:
        return None
    dump = getattr(config, "model_dump", None)
    if not callable(dump):
        return None
    doc = scrub_config(dump(mode="json"))
    return doc if isinstance(doc, dict) else None


def resolve_destination(
    destination: BackupDestination | str | os.PathLike[str] | None, backup_config: Any
) -> BackupDestination:
    """Return a destination from an object, a path, or the ``backup:`` block.

    Raises:
        BackupError: If none is available.
    """
    if destination is None:
        destination = getattr(backup_config, "destination", None)
    if destination is None:
        raise BackupError("No backup destination: pass one or set backup.destination")
    if isinstance(destination, str) and destination.startswith("s3://"):
        from whoosh_modern.backup.s3 import S3Destination

        bucket, _, prefix = destination[5:].partition("/")
        return S3Destination(bucket, prefix)
    if isinstance(destination, str | os.PathLike):
        return LocalDestination(destination)
    return destination


def resolve_hmac_key(hmac_key: bytes | str | None, backup_config: Any) -> bytes | None:
    """Return the signing key: the explicit one, or the ``backup.hmac_key`` reference."""
    if isinstance(hmac_key, str):
        return hmac_key.encode("utf-8")
    if hmac_key is not None:
        return hmac_key
    ref = getattr(backup_config, "hmac_key", None)
    if ref is None:
        return None
    try:
        return resolve_secret(ref).encode("utf-8")
    except SecretResolutionError as exc:
        raise BackupError(f"Cannot resolve backup.hmac_key: {exc}") from exc


def build_stores(backup_config: Any, extra: Sequence[StateStore] | None = None) -> list[StateStore]:
    """Build the state stores of the ``backup:`` block plus explicit ones.

    The embedding cache is added only if ``include_embedding_cache`` is true.
    """
    stores: list[StateStore] = []
    kinds = {"directory": DirectoryStore, "sqlite": SQLiteStore, "file": FileStore}
    if backup_config is not None:
        for item in backup_config.include:
            stores.append(kinds[item.kind](item.name, item.path))
        if backup_config.include_embedding_cache and backup_config.embedding_cache_path:
            stores.append(FileStore("embedding_cache", backup_config.embedding_cache_path))
    stores.extend(extra or ())
    return stores
