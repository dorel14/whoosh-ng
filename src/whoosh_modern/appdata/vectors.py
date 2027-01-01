"""Document vectors kept in a file, so that a demo embeds its catalog once.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

__all__ = ["cached_vectors"]


def cached_vectors(
    docs: Sequence[dict[str, Any]],
    id_field: str,
    text: Callable[[dict[str, Any]], str],
    embedder: Any,
    path: str | Path,
    *,
    batch_size: int = 1024,
    progress: Callable[[int, int], None] | None = None,
) -> list[tuple[str, list[float]]]:
    """Return ``(id, vector)`` of each document, embedding the ones missing from ``path``.

    The file (``.npz``, half precision) is keyed on the id only: use another
    file for another model or another text.

    Args:
        docs: The documents.
        id_field: Name of the field that identifies a document.
        text: Returns the text to embed for a document.
        embedder: Embedding provider (``embed_batch``).
        path: Vectors file, created or completed.
        batch_size: Documents embedded at once; the file is written at the end.
        progress: Called with (done, total) after each batch.

    Returns:
        Pairs in the order of ``docs``, for ``VectorProvider.add``.
    """
    import numpy as np

    target = Path(path)
    vectors: dict[str, Any] = {}
    if target.exists():
        with np.load(target) as saved:
            vectors = dict(zip(saved["ids"].tolist(), saved["vectors"], strict=True))
    missing = [doc for doc in docs if str(doc[id_field]) not in vectors]
    for start in range(0, len(missing), batch_size):
        batch = missing[start : start + batch_size]
        for doc, vector in zip(batch, embedder.embed_batch([text(d) for d in batch]), strict=True):
            vectors[str(doc[id_field])] = np.asarray(vector, dtype=np.float16)
        if progress is not None:
            progress(start + len(batch), len(missing))
    if missing:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.stem}.{os.getpid()}.part.npz")
        np.savez_compressed(
            temporary, ids=np.array([*vectors]), vectors=np.stack([*vectors.values()])
        )
        temporary.replace(target)
    keys = [str(doc[id_field]) for doc in docs]
    return [(key, vectors[key].astype(np.float32).tolist()) for key in keys]
