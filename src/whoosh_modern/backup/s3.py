"""S3 backup destination (BKP-4).

``S3Destination`` stores backup keys as objects of an S3 (or S3-compatible)
bucket under an optional prefix. ``boto3`` is optional (extra ``s3``) and is
imported only when no ``client`` is injected. Credentials come from the boto3
credential chain or ``client_kwargs``; they are never written to a manifest.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import contextlib
import tempfile
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager
from typing import Any, BinaryIO

from whoosh_modern.backup.errors import DestinationError

__all__ = ["S3Destination"]

_LOCK_KEY = ".lock"
_LOCK_STALE = 60.0
_SPOOL = 64 * 1024 * 1024


def _code(exc: Exception) -> str:
    err = getattr(exc, "response", {}).get("Error", {})
    return str(err.get("Code", ""))


class S3Destination:
    """Store backups in an S3 bucket.

    Args:
        bucket: Bucket name.
        prefix: Key prefix inside the bucket (slashes at the ends are stripped).
        client: Optional ready ``boto3`` S3 client (tests, custom sessions).
        **client_kwargs: Passed to ``boto3.client("s3", ...)`` (``endpoint_url``...).

    Raises:
        ImportError: If ``boto3`` is missing and no ``client`` is given.
    """

    def __init__(
        self, bucket: str, prefix: str = "", client: Any = None, **client_kwargs: Any
    ) -> None:
        if client is None:
            try:
                import boto3  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]
            except ImportError as exc:  # pragma: no cover - depends on env
                raise ImportError("S3Destination needs boto3: pip install whoosh-ng[s3]") from exc
            client = boto3.client("s3", **client_kwargs)
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        self._c = client

    def _key(self, key: str) -> str:
        if not key or key.startswith("/") or any(p in ("", ".", "..") for p in key.split("/")):
            raise DestinationError(f"Invalid destination key {key!r}")
        return self.prefix + key

    @contextlib.contextmanager
    def open_write(self, key: str) -> Iterator[BinaryIO]:
        """Spool to a temporary file, upload (multipart) only on success."""
        full = self._key(key)
        with tempfile.SpooledTemporaryFile(max_size=_SPOOL) as tmp:
            yield tmp  # type: ignore[misc]
            tmp.seek(0)
            try:
                self._c.upload_fileobj(tmp, self.bucket, full)
            except Exception as exc:
                raise DestinationError(f"Cannot write {key!r}: {exc}") from exc

    def open_read(self, key: str) -> BinaryIO:
        """Return the streaming body of ``key``."""
        try:
            return self._c.get_object(Bucket=self.bucket, Key=self._key(key))["Body"]
        except DestinationError:
            raise
        except Exception as exc:
            raise DestinationError(f"Cannot read {key!r}: {exc}") from exc

    def exists(self, key: str) -> bool:
        """Return whether ``key`` exists (HEAD, 404 means no)."""
        try:
            self._c.head_object(Bucket=self.bucket, Key=self._key(key))
        except DestinationError:
            raise
        except Exception as exc:
            if _code(exc) in ("404", "NoSuchKey", "NotFound"):
                return False
            raise DestinationError(f"Cannot stat {key!r}: {exc}") from exc
        return True

    def list(self, prefix: str = "") -> list[str]:
        """Return the sorted keys starting with ``prefix`` (lock object excluded)."""
        keys = []
        pages = self._c.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=self.prefix + prefix
        )
        for page in pages:
            keys.extend(o["Key"][len(self.prefix) :] for o in page.get("Contents", ()))
        return sorted(k for k in keys if k != _LOCK_KEY)

    def delete(self, key: str) -> None:
        """Delete ``key`` (S3 deletes of missing keys succeed)."""
        try:
            self._c.delete_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:
            raise DestinationError(f"Cannot delete {key!r}: {exc}") from exc

    def mtime(self, key: str) -> float:
        """Return ``LastModified`` of ``key`` as epoch seconds."""
        try:
            head = self._c.head_object(Bucket=self.bucket, Key=self._key(key))
        except DestinationError:
            raise
        except Exception as exc:
            raise DestinationError(f"Cannot stat {key!r}: {exc}") from exc
        return float(head["LastModified"].timestamp())

    @contextlib.contextmanager
    def _locked(self, timeout: float) -> Iterator[None]:
        full = self.prefix + _LOCK_KEY
        deadline = time.monotonic() + timeout
        while True:
            try:
                self._c.put_object(Bucket=self.bucket, Key=full, Body=b"", IfNoneMatch="*")
                break
            except Exception as exc:
                if _code(exc) not in ("PreconditionFailed", "412", "ConditionalRequestConflict"):
                    raise DestinationError(f"Cannot lock destination: {exc}") from exc
            with contextlib.suppress(Exception):  # steal a stale lock
                head = self._c.head_object(Bucket=self.bucket, Key=full)
                if time.time() - head["LastModified"].timestamp() > _LOCK_STALE:
                    self._c.delete_object(Bucket=self.bucket, Key=full)
                    continue
            if time.monotonic() >= deadline:
                raise DestinationError("Backup destination is locked by another process")
            time.sleep(0.2)
        try:
            yield
        finally:
            with contextlib.suppress(Exception):
                self._c.delete_object(Bucket=self.bucket, Key=full)

    def lock(self, timeout: float = 30.0) -> AbstractContextManager[None]:
        """Best-effort lock: a ``.lock`` object created with ``IfNoneMatch="*"``.

        shortcut: stale after 60 s and not renewed (a run longer than that can
        lose the lock); needs a store supporting conditional writes (AWS S3,
        recent MinIO). Upgrade to a heartbeat or an external lock if needed.
        """
        return self._locked(timeout)
