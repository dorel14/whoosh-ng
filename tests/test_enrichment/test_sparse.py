"""Sparse enrichment channel (ENR-5)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.enrichment import (
    SparseEnrichmentRunner,
    SqliteSparseStore,
)

from .test_runner import Env, FakeProvider


class FakeSparse:
    """Encoder: one term per word, weight 1. Tracks concurrent calls."""

    model_name = "fake-sparse"

    def __init__(self, fail: bool = False, delay: float = 0.0) -> None:
        self.fail, self.delay, self.active, self.peak = fail, delay, 0, 0
        self._lock = threading.Lock()

    def encode(self, texts: Sequence[str]) -> list[dict[str, float]]:
        with self._lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.delay)
            if self.fail:
                raise RuntimeError("encoder down")
            return [dict.fromkeys(t.split(), 1.0) for t in texts]
        finally:
            with self._lock:
                self.active -= 1


class Rig:
    def __init__(self, root: Path) -> None:
        self.env = Env(root)
        self.sparse_store = SqliteSparseStore(self.env.db)

    def sparse_runner(self, encoder: Any = None, **kw: Any) -> SparseEnrichmentRunner:
        kw.setdefault("backoff_base", 0.0)
        return SparseEnrichmentRunner(
            self.env.app.index, self.env.outbox, self.sparse_store, encoder or FakeSparse(),
            index_id="ix", fields=["body"], **kw,
        )  # fmt: skip

    def add(self, **docs: str) -> None:
        with self.env.writer(kinds=("dense", "sparse")) as w:
            w.add_batch([{"id": k, "body": v} for k, v in docs.items()])


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = Rig(tmp_path)
    yield r
    r.env.app.close()


def test_sparse_runner_persists_independently(rig: Rig) -> None:
    rig.add(a="alpha beta")
    stats = rig.sparse_runner().run_until_idle()
    assert stats["done"] == 1
    assert rig.sparse_store.get("ix", "a").vector == {"alpha": 1.0, "beta": 1.0}
    assert rig.env.vectors.get("ix", "a", "dense") is None  # dense not run yet
    rig.env.runner().run_until_idle()
    assert rig.env.vectors.get("ix", "a", "dense") is not None


def test_sparse_stale_generation_rejected(rig: Rig) -> None:
    rig.add(a="old text")
    with rig.env.writer(kinds=("dense", "sparse")) as w:
        w.update_document(id="a", body="new text")  # generation 2; the generation 1 job is stale
    stats = rig.sparse_runner().run_until_idle()
    assert stats["stale"] == 1
    assert stats["done"] == 1
    rec = rig.sparse_store.get("ix", "a")
    assert rec is not None
    assert rec.generation == 2
    assert "new" in (rec.vector or {})
    assert rig.sparse_store.put("ix", "a", "sparse", 1, "m", {"old": 1.0}) is False
    assert rig.sparse_store.delete("ix", "a", "sparse", 1) == 0
    assert rig.sparse_store.delete("ix", "a", "sparse", 2) == 1
    assert rig.sparse_store.put("ix", "a", "sparse", 2, "m", {"x": 1.0}) is False  # tombstone
    assert rig.sparse_store.get("ix", "a").deleted  # type: ignore[union-attr]


def test_kinds_do_not_cross(rig: Rig) -> None:
    rig.add(a="alpha")
    assert rig.env.runner().run_once()["claimed"] == 1  # dense only
    assert rig.sparse_store.get("ix", "a") is None
    assert rig.sparse_runner().run_once()["claimed"] == 1



def test_sparse_ignores_provider_dimension(rig: Rig) -> None:
    """A sparse encoder exposing its vocabulary size as ``dimension`` is not checked."""
    enc = FakeSparse()
    enc.dimension = 30522  # type: ignore[attr-defined]
    rig.add(a="alpha")
    assert rig.sparse_runner(enc).run_until_idle()["done"] == 1
