"""Tests for pickle-free vector/embedding persistence.

Covers EmbeddingCache and HNSWProvider round trips, legacy file loading and
rejection of malicious legacy pickles.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import os
import pickle

import numpy as np
import pytest

from whoosh.util.safe_pickle import UnsafePickleError
from whoosh_modern.embeddings.embedding_cache import EmbeddingCache, LegacyCacheFormatError


class _Evil:
    def __reduce__(self):
        return (os.getcwd, ())


def _write_legacy_cache(path: str) -> None:
    texts = np.array(["a", "b"], dtype=object)
    vecs = np.array([[1, 2], [3, 4]], dtype=np.float32)
    np.savez(path, texts=texts, vectors=vecs)


def test_cache_round_trip_no_pickle(tmp_path):
    p = str(tmp_path / "c.npz")
    EmbeddingCache.save(
        p, {"x": np.array([1, 2], dtype=np.float32), "yé": np.array([3, 4], dtype=np.float32)}
    )
    with np.load(p, allow_pickle=False) as d:
        assert d["texts"].dtype.kind == "U"
    out = EmbeddingCache.load(p)
    assert set(out) == {"x", "yé"}
    assert out["yé"].tolist() == [3.0, 4.0]


def test_cache_empty_round_trip(tmp_path):
    p = str(tmp_path / "e.npz")
    EmbeddingCache.save(p, {})
    assert EmbeddingCache.load(p) == {}


def test_cache_legacy_refused_by_default(tmp_path):
    p = str(tmp_path / "old.npz")
    _write_legacy_cache(p)
    with pytest.raises(LegacyCacheFormatError, match="migrate"):
        EmbeddingCache.load(p)


def test_cache_legacy_opt_in_and_migrate(tmp_path):
    p = str(tmp_path / "old.npz")
    _write_legacy_cache(p)
    assert set(EmbeddingCache.load(p, allow_legacy_pickle=True)) == {"a", "b"}
    assert EmbeddingCache.migrate(p) == 2
    assert set(EmbeddingCache.load(p)) == {"a", "b"}


hnswlib = pytest.importorskip("hnswlib")


def _provider():
    from whoosh.providers.hnsw import HNSWProvider

    prov = HNSWProvider(dimension=2)
    prov.add([("d1", [1.0, 0.0]), ("d2", [0.0, 1.0])])
    return prov


def test_hnsw_round_trip_json(tmp_path):
    from whoosh.providers.hnsw import HNSWProvider

    p = str(tmp_path / "idx.bin")
    _provider().save(p)
    assert os.path.exists(p + ".labels.json")
    assert not os.path.exists(p + ".labels")
    new = HNSWProvider(dimension=2)
    new.load(p)
    assert new._labels == {0: "d1", 1: "d2"}
    assert new.search([1.0, 0.0], k=1)[0].doc_id == "d1"


def test_hnsw_legacy_labels_load(tmp_path):
    from whoosh.providers.hnsw import HNSWProvider

    p = str(tmp_path / "idx.bin")
    _provider().save(p)
    os.remove(p + ".labels.json")
    with open(p + ".labels", "wb") as f:
        pickle.dump({0: "d1", 1: "d2"}, f)
    new = HNSWProvider(dimension=2)
    new.load(p)
    assert new._labels == {0: "d1", 1: "d2"}


def test_hnsw_malicious_legacy_rejected(tmp_path):
    from whoosh.providers.hnsw import HNSWProvider

    p = str(tmp_path / "idx.bin")
    _provider().save(p)
    os.remove(p + ".labels.json")
    with open(p + ".labels", "wb") as f:
        pickle.dump(_Evil(), f)
    with pytest.raises(UnsafePickleError):
        HNSWProvider(dimension=2).load(p)
