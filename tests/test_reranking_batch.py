"""Batching behaviour of LibEmbeddingReranker (phase 4.4)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any

import pytest

from whoosh_modern.reranking import LibEmbeddingReranker


@dataclass
class _Result:
    index: int
    score: float


class _CountingModel:
    instances: list[_CountingModel] = []

    def __init__(self, model_name: str = "", **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.calls: list[list[str]] = []
        _CountingModel.instances.append(self)

    def rerank(self, query: str, documents: list[str]) -> list[_Result]:
        self.calls.append(list(documents))
        return [_Result(i, float(len(d))) for i, d in enumerate(documents)]


class _Module:
    Reranker = _CountingModel


class TestBatching:
    def test_one_native_call_for_all_documents(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _CountingModel.instances.clear()
        monkeypatch.setitem(sys.modules, "libembedding", _Module)
        docs = [f"doc {i}" * (i + 1) for i in range(50)]
        r = LibEmbeddingReranker()
        scores = r.score("q", docs)
        assert len(scores) == 50
        model = _CountingModel.instances[0]
        assert len(model.calls) == 1
        assert model.calls[0] == docs

    def test_batch_size_is_forwarded_to_constructor(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _CountingModel.instances.clear()
        monkeypatch.setitem(sys.modules, "libembedding", _Module)
        LibEmbeddingReranker(batch_size=16).score("q", ["a"])
        assert _CountingModel.instances[0].kwargs == {"batch_size": 16}


@pytest.mark.skipif(
    os.environ.get("WHOOSH_NG_RUN_MODEL_TESTS") != "1",
    reason="loads bge-reranker-base; set WHOOSH_NG_RUN_MODEL_TESTS=1",
)
def test_real_model_batched_equals_single() -> None:  # pragma: no cover - opt-in
    pytest.importorskip("libembedding")
    docs = [
        "Python is a programming language.",
        "The cat sat on the mat.",
        "Search engines rank documents with BM25 and neural rerankers.",
        "Bananas are rich in potassium.",
    ]
    query = "how do search engines rank documents"
    with LibEmbeddingReranker("BAAI/bge-reranker-base") as r:
        batched = r.score(query, docs)
        single = [r.score(query, [d])[0] for d in docs]
    for b, s in zip(batched, single, strict=True):
        assert abs(b - s) < 1e-4
    order = lambda xs: sorted(range(len(xs)), key=lambda i: -xs[i])  # noqa: E731
    assert order(batched) == order(single)
