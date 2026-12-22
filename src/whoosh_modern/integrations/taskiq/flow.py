"""Linear taskiq-flow pipeline over the enrichment outbox (extra ``enrichment-flow``).

Three chained steps, each reusing :class:`EnrichmentRunner`: ``load`` leases a batch
and returns its job ids, ``process`` prepares, embeds, validates and persists them
(the runner's lease, generation and retry rules apply), ``status`` returns the
counts. Only job ids and counts travel between steps: never text or vectors, which
is why RFC steps prepare, embed, validate and persist are one ``process`` step here.
``taskiq_flow`` is imported when the pipeline is built, not at import time.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import asyncio
from typing import Any

from whoosh_modern.enrichment.runner import EnrichmentRunner
from whoosh_modern.integrations.taskiq.dispatcher import require_taskiq

__all__ = ["make_enrichment_pipeline"]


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
