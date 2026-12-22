"""Dense/sparse taskiq-flow DAG (ENR-5); skipped without the ``enrichment-flow`` extra."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.enrichment import SparseEnrichmentRunner

from .test_runner import FakeProvider
from .test_sparse import FakeSparse, Rig, rig  # noqa: F401  (fixture)

pytest.importorskip("taskiq")
pytest.importorskip("taskiq_flow")

from taskiq import InMemoryBroker  # noqa: E402

from whoosh_modern.integrations.taskiq.flow import (  # noqa: E402
    _REGISTRY,
    build_pipeline,
    make_dense_sparse_pipeline,
    register_pipeline,
)


def _dag(rig: Rig, broker: InMemoryBroker, encoder: Any = None, **kw: Any) -> Any:
    return make_dense_sparse_pipeline(
        broker, rig.env.runner(owner="d"), rig.sparse_runner(encoder, owner="s"), **kw
    )


async def _run(pipeline: Any, broker: InMemoryBroker, n: int = 1) -> list[dict[str, Any]]:
    await broker.startup()
    try:
        return await asyncio.gather(*(pipeline.kiq_dataflow() for _ in range(n)))
    finally:
        await broker.shutdown()


def test_both_branches_persist(rig: Rig) -> None:
    rig.add(a="alpha", b="beta")
    broker = InMemoryBroker()
    (out,) = asyncio.run(_run(_dag(rig, broker), broker))
    st = out["status"]
    assert st["dense"]["done"] == 2
    assert st["sparse"]["done"] == 2
    assert (st["pipeline"], st["version"]) == ("dense_sparse", "1")
    assert rig.env.vectors.get("ix", "b", "dense") is not None
    assert rig.sparse_store.get("ix", "b").vector == {"beta": 1.0}  # type: ignore[union-attr]


def test_failing_branch_does_not_block_other(rig: Rig) -> None:
    rig.add(a="alpha")
    broker = InMemoryBroker()
    (out,) = asyncio.run(_run(_dag(rig, broker, FakeSparse(fail=True)), broker))
    assert out["status"]["dense"]["done"] == 1
    assert out["status"]["sparse"]["retried"] == 1
    assert rig.env.vectors.get("ix", "a", "dense") is not None
    assert rig.sparse_store.get("ix", "a") is None  # missing sparse, document still indexed


def test_branch_exception_is_reported(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.add(a="alpha")
    broker = InMemoryBroker()
    pipeline = _dag(rig, broker)

    def boom(*_: Any) -> None:
        raise RuntimeError("crash")

    monkeypatch.setattr(SparseEnrichmentRunner, "process_ids", boom)
    (out,) = asyncio.run(_run(pipeline, broker))
    assert "crash" in out["status"]["sparse"]["error"]
    assert out["status"]["dense"]["done"] == 1


def test_per_kind_limits(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    try:
        rig.add(**{c: f"w{c}" for c in "abcdef"})
        broker = InMemoryBroker()
        sparse, dense = FakeSparse(delay=0.05), FakeProvider()
        pipeline = make_dense_sparse_pipeline(
            broker,
            rig.env.runner(dense, owner="d", batch_size=1),
            rig.sparse_runner(sparse, owner="s", batch_size=1),
            max_parallel_batches={"dense": 2, "sparse": 1},
        )
        outs = asyncio.run(_run(pipeline, broker, n=6))
        assert sparse.peak == 1
        # no request dropped: all six documents got both vectors
        assert sum(o["status"]["sparse"]["done"] for o in outs) == 6
        assert sum(o["status"]["dense"]["done"] for o in outs) == 6
    finally:
        rig.env.app.close()


def test_registry_name_and_version(rig: Rig) -> None:
    broker = InMemoryBroker()
    pipeline = build_pipeline(
        broker, "dense_sparse", "1",
        dense=rig.env.runner(owner="d"), sparse=rig.sparse_runner(owner="s"),
    )  # fmt: skip
    assert (pipeline.pipeline_name, pipeline.pipeline_version) == ("dense_sparse", "1")
    with pytest.raises(KeyError):
        build_pipeline(broker, "dense_sparse", "99")
    with pytest.raises(ValueError, match="already registered"):
        register_pipeline("dense_sparse", "1", make_dense_sparse_pipeline)
    register_pipeline("dense_sparse", "2-test", make_dense_sparse_pipeline)
    other = InMemoryBroker()
    v2 = build_pipeline(
        other, "dense_sparse", "2-test",
        dense=rig.env.runner(owner="d"), sparse=rig.sparse_runner(owner="s"),
    )  # fmt: skip
    assert v2.pipeline_version == "2-test"
    assert any(".v2-test." in n for n in other.get_all_tasks())
    _REGISTRY.pop(("dense_sparse", "2-test"))
