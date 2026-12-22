"""taskiq-flow pipelines over the enrichment outbox (extra ``enrichment-flow``).

Three chained steps, each reusing :class:`EnrichmentRunner`: ``load`` leases a batch
and returns its job ids, ``process`` prepares, embeds, validates and persists them
(the runner's lease, generation and retry rules apply), ``status`` returns the
counts. Only job ids and counts travel between steps: never text or vectors, which
is why RFC steps prepare, embed, validate and persist are one ``process`` step here.
``taskiq_flow`` is imported when the pipeline is built, not at import time.

ENR-5 adds a DAG (:func:`make_dense_sparse_pipeline`): ``load`` leases a batch per
kind, then ``dense`` and ``sparse`` run in parallel, and ``status`` fans in both
results. A branch error is reported in its result and never stops the other branch.
Each kind has its own ``max_parallel_batches`` (a semaphore: extra batches wait, none
is dropped). Pipelines are registered by name and version (:func:`register_pipeline`);
the version is part of the task names and of the status, so queued work stays
reproducible after the pipeline changes.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from whoosh_modern.enrichment.runner import EnrichmentRunner
from whoosh_modern.integrations.taskiq.dispatcher import require_taskiq

__all__ = [
    "build_pipeline",
    "make_dense_sparse_pipeline",
    "make_enrichment_pipeline",
    "register_pipeline",
]


def make_enrichment_pipeline(
    broker: Any, runner: EnrichmentRunner, *, prefix: str = "whoosh_ng.enrichment.flow"
) -> Any:
    """Register the three step tasks on ``broker`` and return a ``taskiq_flow.Pipeline``.

    Adds ``PipelineMiddleware`` to the broker when it is missing. Run one batch with
    ``await pipeline.kiq()``. Redelivering ``process`` is a no-op: jobs whose lease
    is gone are skipped.

    Args:
        broker: The worker's Taskiq broker.
        runner: Runner bound to the index, outbox, vector store and embedder.
        prefix: Task-name prefix; the step names are ``<prefix>.load|process|status``.

    Returns:
        A ``taskiq_flow.Pipeline`` chaining load, process and status.
    """
    flow = require_taskiq("taskiq_flow", "enrichment-flow")
    if not any(isinstance(m, flow.PipelineMiddleware) for m in broker.middlewares):
        broker.add_middlewares(flow.PipelineMiddleware())

    async def load() -> list[int]:
        return await asyncio.to_thread(runner.claim_ids)

    async def process(job_ids: list[int]) -> dict[str, int]:
        return await asyncio.to_thread(runner.process_ids, job_ids)

    async def status(stats: dict[str, int]) -> dict[str, int]:
        return stats

    steps = [
        broker.register_task(fn, task_name=f"{prefix}.{fn.__name__}")
        for fn in (load, process, status)
    ]
    pipeline = flow.Pipeline(broker)
    for step in steps:
        pipeline = pipeline.call_next(step)
    return pipeline


_REGISTRY: dict[tuple[str, str], Callable[..., Any]] = {}


def register_pipeline(name: str, version: str, factory: Callable[..., Any]) -> None:
    """Build a registered pipeline; it carries ``pipeline_name`` and ``pipeline_version``.

    Raises:
        ValueError: The pair is already registered (bump the version instead).
    """
    if (name, version) in _REGISTRY:
        raise ValueError(f"pipeline {name!r} version {version!r} is already registered")
    _REGISTRY[name, version] = factory


def build_pipeline(broker: Any, name: str, version: str, **kwargs: Any) -> Any:
    """Build a registered pipeline; the result carries ``pipeline_name`` and ``pipeline_version``.

    Raises:
        KeyError: Unknown ``(name, version)``.
    """
    try:
        factory = _REGISTRY[name, version]
    except KeyError:
        raise KeyError(f"no pipeline {name!r} version {version!r} registered") from None
    return factory(broker, name=name, version=version, **kwargs)


def make_dense_sparse_pipeline(
    broker: Any,
    dense: EnrichmentRunner,
    sparse: EnrichmentRunner,
    *,
    name: str = "dense_sparse",
    version: str = "1",
    max_parallel_batches: dict[str, int] | None = None,
) -> Any:
    """Register the DAG tasks on ``broker`` and return a ``taskiq_flow.DataflowPipeline``.

    Run one round with ``await pipeline.kiq_dataflow()``; it returns a dict whose
    ``status`` entry holds ``pipeline``, ``version``, ``dense`` and ``sparse`` (the
    runner counts, or ``{"error": ...}`` for a failed branch).

    Args:
        broker: The worker's Taskiq broker.
        dense: Runner of kind ``dense``.
        sparse: Runner of kind ``sparse`` (a distinct lease owner).
        name: Pipeline name, part of the task names.
        version: Pipeline version, part of the task names and of the status.
        max_parallel_batches: Concurrent batches per kind inside this process
            (default 1 each); further batches wait for a slot.
    """
    flow = require_taskiq("taskiq_flow", "enrichment-flow")
    if not any(isinstance(m, flow.PipelineMiddleware) for m in broker.middlewares):
        broker.add_middlewares(flow.PipelineMiddleware())
    limits = {"dense": 1, "sparse": 1, **(max_parallel_batches or {})}
    runners = {"dense": dense, "sparse": sparse}

    async def load() -> dict[str, list[int]]:
        return {k: await asyncio.to_thread(r.claim_ids) for k, r in runners.items()}

    def branch(kind: str) -> Callable[..., Any]:
        slots = asyncio.Semaphore(limits[kind])

        async def step(batch: dict[str, list[int]]) -> dict[str, Any]:
            async with slots:
                try:
                    return await asyncio.to_thread(runners[kind].process_ids, batch[kind])
                except Exception as exc:  # the other branch must still complete
                    return {"error": f"{type(exc).__name__}: {exc}"}

        step.__name__ = kind
        return step

    async def status(dense_stats: dict[str, Any], sparse_stats: dict[str, Any]) -> dict[str, Any]:
        return {"pipeline": name, "version": version, "dense": dense_stats, "sparse": sparse_stats}

    specs = (
        (load, "batch", []),
        (branch("dense"), "dense_stats", ["batch"]),
        (branch("sparse"), "sparse_stats", ["batch"]),
        (status, "status", ["dense_stats", "sparse_stats"]),
    )
    tasks = [
        broker.register_task(
            flow.pipeline_task(output=out, inputs=ins)(fn),
            task_name=f"whoosh_ng.enrichment.dag.{name}.v{version}.{fn.__name__}",
        )
        for fn, out, ins in specs
    ]
    pipeline = flow.DataflowPipeline.from_tasks(broker, tasks)
    pipeline.pipeline_name, pipeline.pipeline_version = name, version
    return pipeline


register_pipeline("dense_sparse", "1", make_dense_sparse_pipeline)
