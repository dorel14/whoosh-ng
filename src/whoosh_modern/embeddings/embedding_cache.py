"""Persistent on-disk cache for text embeddings (NumPy ``.npz`` format).

This lets an indexing run reuse embeddings computed in a previous run:
texts that are already present in the cache skip model inference entirely,
which can turn a re-index of an unchanged dataset into a pure write pass.

Auteur: SoniqueBay Team
Version: 1.1.0
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np


_log = logging.getLogger(__name__)


class LegacyCacheFormatError(ValueError):
    """Raised when a cache file uses the old pickle-based format."""


class EmbeddingCache:
    """Load/save a ``{text: vector}`` mapping as a compressed NumPy archive.

    The archive stores two parallel arrays (``texts`` as a fixed-width unicode
    array and ``vectors`` as ``float32``). No object arrays are written, so the
    file loads with ``allow_pickle=False`` and cannot execute code.

    Files written by older versions stored ``texts`` as an object array, which
    requires pickle to read. They are refused unless ``allow_legacy_pickle=True``
    is passed; use :meth:`migrate` once on files you trust.
    """

    @staticmethod
    def load(path: str, allow_legacy_pickle: bool = False) -> dict[str, np.ndarray]:
        """Load a cached mapping from disk.

        Args:
            path: Path to an ``.npz`` file previously written by :meth:`save`.
            allow_legacy_pickle: Accept the old pickle-based format. Only enable
                this for files you created yourself: unpickling can run code.

        Returns:
            A mapping from text to its ``float32`` embedding vector. Returns an
            empty dict when the file is missing or unreadable.

        Raises:
            LegacyCacheFormatError: If the file is in the old pickle format and
                ``allow_legacy_pickle`` is false.
        """
        import numpy as np  # optional "vector" extra, imported on use

        if not path or not os.path.exists(path):
            return {}
        try:
            data = np.load(path, allow_pickle=False)
            texts = data["texts"]
            vectors = data["vectors"]
        except (OSError, ValueError, KeyError) as exc:
            if "allow_pickle" in str(exc) or "pickle" in str(exc).lower():
                if not allow_legacy_pickle:
                    raise LegacyCacheFormatError(
                        f"{path} uses the legacy pickle-based cache format, which is refused "
                        "because loading it can execute arbitrary code. If you trust the file, "
                        "run EmbeddingCache.migrate(path) once (or load with "
                        "allow_legacy_pickle=True); otherwise delete it and rebuild the cache."
                    ) from exc
                _log.warning(
                    "EmbeddingCache: loading legacy pickle cache %s (trusted files only)", path
                )
                try:
                    legacy = np.load(path, allow_pickle=True)
                    texts = legacy["texts"]
                    vectors = legacy["vectors"]
                except (OSError, ValueError, KeyError) as exc2:
                    _log.warning("EmbeddingCache.load failed for %s: %s", path, exc2)
                    return {}
            else:
                _log.warning("EmbeddingCache.load failed for %s: %s", path, exc)
                return {}

        if texts.size == 0:
            return {}
        return {str(t): vectors[i] for i, t in enumerate(texts.tolist())}

    @staticmethod
    def migrate(path: str) -> int:
        """Rewrite a legacy pickle-based cache in the safe format, in place.

        Only call this on files you trust: reading the old format unpickles data.

        Args:
            path: Cache file to convert.

        Returns:
            Number of entries rewritten.
        """
        cache = EmbeddingCache.load(path, allow_legacy_pickle=True)
        EmbeddingCache.save(path, cache)
        return len(cache)

    @staticmethod
    def save(path: str, cache: dict[str, Any]) -> None:
        """Persist a ``{text: vector}`` mapping to disk.

        Args:
            path: Destination ``.npz`` path. Parent directories are created.
            cache: Mapping from text to a vector (``ndarray`` or ``bytes`` blob).
        """
        import numpy as np  # optional "vector" extra, imported on use

        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        if not cache:
            empty_texts = np.empty((0,), dtype="<U1")
            empty_vecs = np.empty((0, 0), dtype=np.float32)
            np.savez(path, texts=empty_texts, vectors=empty_vecs)
            return

        texts = np.array([str(k) for k in cache], dtype=np.str_)
        vectors = np.stack(
            [
                np.asarray(v, dtype=np.float32)
                if isinstance(v, np.ndarray)
                else np.frombuffer(v, dtype=np.float32)
                for v in cache.values()
            ]
        ).astype(np.float32)
        np.savez(path, texts=texts, vectors=vectors)
