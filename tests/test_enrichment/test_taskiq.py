"""Taskiq dispatch backend and taskiq-flow pipeline over the enrichment outbox (ENR-3).

Skipped when the ``enrichment-taskiq`` extra is not installed.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("taskiq")

from taskiq import InMemoryBroker  # noqa: E402

from whoosh_modern.enrichment import EnrichmentRequest, JobStatus  # noqa: E402
from whoosh_modern.integrations.taskiq import (  # noqa: E402
    TaskiqDispatcher,
    make_enrichment_task,
)

from .test_runner import Env, FakeProvider  # noqa: E402


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = Env(tmp_path)
    yield e
    e.app.close()


def _run(coro):  # noqa: ANN001, ANN202
    return asyncio.run(coro)


async def _dispatch(broker: InMemoryBroker, request: EnrichmentRequest) -> bool:
    await broker.startup()
    try:
        result = await TaskiqDispatcher(broker).dispatch(request)
        await broker.wait_all()
        return result.accepted
    finally:
        await broker.shutdown()


def _add(env: Env, dispatcher=None, **docs: str) -> None:  # noqa: ANN001
    with env.writer(dispatcher=dispatcher) as w:
        w.add_batch([{"id": k, "body": v} for k, v in docs.items()])


def _request(ids: tuple[str, ...]) -> EnrichmentRequest:
    return EnrichmentRequest("ix", ids, "dense")


def test_dispatch_to_task_stores_vector(env: Env) -> None:
    _add(env, a="alpha text", b="beta text")
    broker = InMemoryBroker()
    make_enrichment_task(broker, env.runner())
    assert _run(_dispatch(broker, _request(("a", "b"))))
    assert env.vectors.get("ix", "a", "dense").vector[0] == 1.0
    assert env.vectors.get("ix", "b", "dense").vector[1] == 1.0
    assert env.outbox.list_by_status(JobStatus.READY) == []


def test_writer_commit_publishes_via_broker(env: Env) -> None:
    """The real commit path: EnrichingBatchWriter -> TaskiqDispatcher -> task."""
    broker = InMemoryBroker()
    make_enrichment_task(broker, env.runner())
    _run(broker.startup())
    try:
        _add(env, TaskiqDispatcher(broker), a="alpha")
        _run(broker.wait_all())
    finally:
        _run(broker.shutdown())
    assert env.vectors.get("ix", "a", "dense") is not None


def test_redelivery_is_a_noop(env: Env) -> None:
    _add(env, a="alpha")
    provider = FakeProvider()
    broker = InMemoryBroker()
    make_enrichment_task(broker, env.runner(provider))
    req = _request(("a",))
    _run(_dispatch(broker, req))
    seq, calls = env.vectors.current_seq(), provider.calls
    _run(_dispatch(broker, req))
    assert (env.vectors.current_seq(), provider.calls) == (seq, calls)


def test_stale_generation_ignored(env: Env) -> None:
    _add(env, a="alpha")
    # A newer version is indexed behind the job: the first job is discarded.
    with env.writer() as w:
        w.update_document(id="a", body="beta")
    broker = InMemoryBroker()
    make_enrichment_task(broker, env.runner())
    _run(_dispatch(broker, _request(("a",))))
    rec = env.vectors.get("ix", "a", "dense")
    assert rec is not None
    assert rec.generation == 2  # the stale job stored nothing
    assert len(env.outbox.list_by_status(JobStatus.DISCARDED)) == 1
    assert rec.vector[1] == 1.0  # "beta"


def test_failure_goes_through_outbox_retry(env: Env) -> None:
    _add(env, a="alpha")
    provider = FakeProvider(fail=1)  # first embedding raises
    broker = InMemoryBroker()
    make_enrichment_task(broker, env.runner(provider))
    _run(_dispatch(broker, _request(("a",))))
    assert provider.calls == 2  # retried inside the same delivery
    assert env.outbox.list_by_status(JobStatus.DONE)
    assert [a for a in env.outbox.attempts(1) if a[2]]  # the failed attempt is recorded


def test_broker_error_is_not_accepted() -> None:
    class Broken(InMemoryBroker):
        async def kick(self, message):  # noqa: ANN001, ANN201
            raise RuntimeError("down")

    assert _run(_dispatch(Broken(), _request(("a",)))) is False


def test_flow_pipeline(env: Env) -> None:
    pytest.importorskip("taskiq_flow", reason="extra enrichment-flow not installed")
    from whoosh_modern.integrations.taskiq.flow import make_enrichment_pipeline

    _add(env, a="alpha", b="beta")
    broker = InMemoryBroker()
    pipeline = make_enrichment_pipeline(broker, env.runner())

    async def go() -> dict[str, int]:
        await broker.startup()
        try:
            task = await pipeline.kiq()
            res = await task.wait_result(timeout=10)
            return res.return_value
        finally:
            await broker.shutdown()

    stats = _run(go())
    assert stats["done"] == 2
    assert env.vectors.get("ix", "b", "dense") is not None


def test_core_does_not_import_taskiq() -> None:
    import subprocess

    code = (
        "import sys, whoosh, whoosh_modern.enrichment;"
        "assert not any(m.split('.')[0] in ('taskiq','taskiq_flow') for m in sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
