"""Tests for the vectors file of the demo datasets."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("numpy")

from whoosh_modern.appdata.vectors import cached_vectors


class _Embedder:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.texts += texts
        return [[float(len(t)), 0.5] for t in texts]


def test_only_missing_documents_are_embedded(tmp_path: Path) -> None:
    path, embedder, seen = tmp_path / "deep" / "v.npz", _Embedder(), []
    docs = [{"id": i, "t": "x" * i} for i in range(1, 4)]
    first = cached_vectors(docs[:2], "id", lambda d: d["t"], embedder, path)
    assert first == [("1", [1.0, 0.5]), ("2", [2.0, 0.5])]
    both = cached_vectors(
        docs[::-1],
        "id",
        lambda d: d["t"],
        embedder,
        path,
        progress=lambda done, total: seen.append((done, total)),
    )
    assert [key for key, _ in both] == ["3", "2", "1"]
    assert embedder.texts == ["x", "xx", "xxx"]
    assert seen == [(1, 1)]
    cached_vectors(docs, "id", lambda d: d["t"], embedder, path)
    assert len(embedder.texts) == 3
