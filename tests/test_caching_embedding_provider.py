"""Tests for CachingEmbeddingProvider and the writer cache_backend option."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import numpy as np

from whoosh_modern.cache import MemoryCacheBackend
from whoosh_modern.embeddings.caching import CachingEmbeddingProvider
from whoosh_modern.indexing.embedding_writer import EmbeddingBatchWriter


class FakeProvider:
    dimension = 4

    def __init__(self, model_name: str = "m1") -> None:
        self.model_name = model_name
        self.embed_calls: list[str] = []
        self.batch_calls: list[list[str]] = []

    def _vec(self, text: str) -> list[float]:
        return [float(len(text)), 1.0, 2.0, 3.0]

    def embed(self, text: str) -> list[float]:
        self.embed_calls.append(text)
        return self._vec(text)

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.batch_calls.append(list(texts))
        return [self._vec(t) for t in texts]


class NoBatchProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        return [float(len(text)), 0.5]


def test_embed_hit_returns_equal_vector() -> None:
    p = FakeProvider()
    c = CachingEmbeddingProvider(p)
    first = c.embed("hello")
    second = c.embed("hello")
    assert first == [5.0, 1.0, 2.0, 3.0]  # provider result untouched on miss
    assert isinstance(second, np.ndarray)
    np.testing.assert_allclose(second, first)
    assert p.embed_calls == ["hello"]
    assert c.stats()["hits"] == 1


def test_hit_is_a_copy() -> None:
    c = CachingEmbeddingProvider(FakeProvider())
    c.embed("x")
    a = c.embed("x")
    a[0] = 99.0
    assert c.embed("x")[0] == 1.0


def test_batch_only_misses_dedup_order() -> None:
    p = FakeProvider()
    c = CachingEmbeddingProvider(p)
    c.embed("bb")
    out = c.embed_batch(["a", "bb", "a", "ccc", "bb"])
    assert p.batch_calls == [["a", "ccc"]]
    assert [float(v[0]) for v in out] == [1.0, 2.0, 1.0, 3.0, 2.0]
    c.embed_batch(["a", "ccc"])
    assert len(p.batch_calls) == 1


def test_batch_fallback_without_embed_batch() -> None:
    p = NoBatchProvider()
    c = CachingEmbeddingProvider(p)
    out = c.embed_batch(["a", "bb", "a"])
    assert p.calls == ["a", "bb"]
    assert [float(v[0]) for v in out] == [1.0, 2.0, 1.0]


def test_getattr_forwarding() -> None:
    c = CachingEmbeddingProvider(FakeProvider("zz"))
    assert c.dimension == 4
    assert c.model_name == "zz"


def test_namespace_default_and_collision() -> None:
    backend = MemoryCacheBackend()
    p1, p2 = FakeProvider("m1"), FakeProvider("m2")
    c1 = CachingEmbeddingProvider(p1, backend)
    c2 = CachingEmbeddingProvider(p2, backend)
    c1.embed("t")
    c2.embed("t")
    assert p1.embed_calls == ["t"]
    assert p2.embed_calls == ["t"]
    assert backend.stats()["size"] == 2
    assert c1._key("t").startswith("emb:m1:")


def test_namespace_falls_back_to_class_name() -> None:
    c = CachingEmbeddingProvider(NoBatchProvider())
    assert c._key("t").startswith("emb:NoBatchProvider:")


def test_stored_value_is_float32_bytes() -> None:
    backend = MemoryCacheBackend()
    c = CachingEmbeddingProvider(FakeProvider(), backend, namespace="n")
    c.embed("abc")
    blob = backend.get(c._key("abc"))
    assert isinstance(blob, bytes)
    assert len(blob) == 16


def test_writer_shares_backend() -> None:
    backend = MemoryCacheBackend()
    p1 = FakeProvider()
    w1 = EmbeddingBatchWriter(MagicMock(), embedding_provider=p1, cache_backend=backend)
    texts = ["alpha", "beta"]
    r1: dict[str, Any] = w1._embed_texts_deduplicated(texts)
    assert len(p1.batch_calls) == 1
    assert any(k.startswith("embw:") for k in backend._data)  # type: ignore[attr-defined]

    p2 = FakeProvider()
    w2 = EmbeddingBatchWriter(MagicMock(), embedding_provider=p2, cache_backend=backend)
    r2 = w2._embed_texts_deduplicated(texts)
    assert p2.batch_calls == []
    for t in texts:
        np.testing.assert_allclose(r2[t], r1[t])
    stats = w2.get_stats()["cache"]
    assert stats["hits"] == 2
    assert "hit_rate_percent" in stats


def test_writer_default_cache_unchanged() -> None:
    w = EmbeddingBatchWriter(MagicMock(), embedding_provider=FakeProvider())
    from whoosh_modern.indexing.embedding_writer import ThreadSafeLRUCache

    assert isinstance(w._cache, ThreadSafeLRUCache)
