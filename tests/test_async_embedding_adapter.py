"""Tests for AsyncEmbeddingProvider and AsyncEmbeddingAdapter."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

import pytest

from whoosh_modern.embeddings import (
    AsyncEmbeddingAdapter,
    AsyncEmbeddingProvider,
)


class _Sync:
    def __init__(self) -> None:
        self.threads: list[int] = []

    def embed(self, text: str) -> Sequence[float]:
        self.threads.append(threading.get_ident())
        return [float(len(text)), 1.0]


class _WithBatch(_Sync):
    def __init__(self) -> None:
        super().__init__()
        self.batches: list[list[str]] = []

    def embed_batch(self, texts: list[str]) -> list[Sequence[float]]:
        self.batches.append(texts)
        return [[float(len(t))] for t in texts]


def test_exports_and_protocol() -> None:
    adapter = AsyncEmbeddingAdapter(_Sync())
    assert isinstance(adapter, AsyncEmbeddingProvider)
    assert not isinstance(_Sync(), AsyncEmbeddingProvider)


def test_aembed_runs_in_a_worker_thread() -> None:
    sync = _Sync()

    async def run() -> tuple[Sequence[float], int]:
        return await AsyncEmbeddingAdapter(sync).aembed("abc"), threading.get_ident()

    vector, loop_thread = asyncio.run(run())
    assert list(vector) == [3.0, 1.0]
    assert sync.threads
    assert sync.threads[0] != loop_thread


def test_aembed_batch_without_embed_batch() -> None:
    out = asyncio.run(AsyncEmbeddingAdapter(_Sync()).aembed_batch(["a", "bb"]))
    assert [list(v) for v in out] == [[1.0, 1.0], [2.0, 1.0]]


def test_aembed_batch_uses_embed_batch() -> None:
    provider = _WithBatch()
    out = asyncio.run(AsyncEmbeddingAdapter(provider).aembed_batch(("a", "bb")))
    assert [list(v) for v in out] == [[1.0], [2.0]]
    assert provider.batches == [["a", "bb"]]


def test_custom_executor_and_concurrency() -> None:
    sync = _Sync()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="emb") as pool:
        adapter = AsyncEmbeddingAdapter(sync, executor=pool)

        async def run() -> list[Sequence[float]]:
            return list(await asyncio.gather(*(adapter.aembed("x" * n) for n in range(1, 5))))

        out = asyncio.run(run())
    assert [v[0] for v in out] == [1.0, 2.0, 3.0, 4.0]
    assert len(set(sync.threads)) == 1  # single worker
    assert adapter.provider is sync


def test_errors_propagate() -> None:
    class Bad:
        def embed(self, text: str) -> Sequence[float]:
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(AsyncEmbeddingAdapter(Bad()).aembed("x"))
