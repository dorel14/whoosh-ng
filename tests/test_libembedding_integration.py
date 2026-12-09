"""Real-model integration tests for the libembedding-ng provider.

The unit tests in ``test_libembedding_provider.py`` mock libembedding. These
tests load a real model to catch API drift in libembedding-ng releases. They
download a model on first run, so they are opt-in: set
``WHOOSH_NG_RUN_MODEL_TESTS=1`` to enable them.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import math
import os

import pytest

pytest.importorskip("libembedding")

from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        os.environ.get("WHOOSH_NG_RUN_MODEL_TESTS") != "1",
        reason="set WHOOSH_NG_RUN_MODEL_TESTS=1 to run real-model tests",
    ),
]


@pytest.fixture(scope="module")
def provider() -> LibEmbeddingProvider:
    """Load the ``fast`` preset once for the whole module."""
    return LibEmbeddingProvider(model_name="fast")


def test_embed_returns_normalized_vector(provider: LibEmbeddingProvider) -> None:
    """A single embedding matches the declared dimension and is unit-norm."""
    vector = provider.embed("moteur de recherche plein texte")
    assert len(vector) == provider.dimension
    assert math.isclose(math.sqrt(sum(x * x for x in vector)), 1.0, rel_tol=1e-3)


def test_embed_batch_shape(provider: LibEmbeddingProvider) -> None:
    """Batch embedding keeps input order and dimension."""
    vectors = provider.embed_batch(["alpha", "beta gamma", "delta"])
    assert len(vectors) == 3
    assert all(len(v) == provider.dimension for v in vectors)


def test_semantic_ordering(provider: LibEmbeddingProvider) -> None:
    """Related texts are closer than unrelated ones."""
    query, near, far = provider.embed_batch(
        ["how to cook pasta", "boiling spaghetti recipe", "stock market crash"]
    )

    def dot(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert dot(query, near) > dot(query, far)


def test_truncate_dim_matryoshka() -> None:
    """``truncate_dim=128`` yields 128-dim vectors and reports it."""
    with LibEmbeddingProvider(model_name="fast", truncate_dim=128) as small:
        assert small.dimension == 128
        assert len(small.embed("matryoshka")) == 128
        assert all(len(v) == 128 for v in small.embed_batch(["a", "b"]))


def test_close_is_idempotent() -> None:
    """close() can be called twice without raising."""
    p = LibEmbeddingProvider(model_name="fast")
    p.close()
    p.close()


def test_pool_matches_single_model(provider: LibEmbeddingProvider) -> None:
    """``workers=2`` uses a real TextEmbeddingPool giving the same vectors."""
    texts = ["alpha", "beta gamma", "delta", "epsilon"]
    expected = provider.embed_batch(texts)
    with LibEmbeddingProvider(model_name="fast", workers=2, cache_size=16) as pooled:
        assert pooled.dimension == provider.dimension
        got = pooled.embed_batch(texts)
    for a, b in zip(expected, got, strict=True):
        assert all(math.isclose(x, y, abs_tol=1e-4) for x, y in zip(a, b, strict=True))
