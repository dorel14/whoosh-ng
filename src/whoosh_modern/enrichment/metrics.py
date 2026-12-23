"""Prometheus metrics of the enrichment runners (``whoosh_enrichment_*``).

``EnrichmentMetrics`` wraps the collectors of RFC section 15 that are cheap to
keep: request, completion, failure, retry and stale totals, queue depth,
processing time and batch size, labelled by index and kind. ``prometheus_client``
is optional: without it every method is a no-op, so runners can always be given
a metrics object.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import threading
from typing import Any

__all__ = ["EnrichmentMetrics"]

_LOCK = threading.Lock()
# Collectors per registry: registering a metric name twice on one registry raises.
_CACHE: dict[int, tuple[Any, dict[str, Any]]] = {}
_COUNTERS = {
    "claimed": ("requests_total", "Jobs claimed by runners"),
    "done": ("completed_total", "Jobs completed"),
    "failed": ("failed_total", "Jobs dead-lettered"),
    "retried": ("retries_total", "Jobs sent back for a retry"),
    "stale": ("stale_total", "Jobs discarded as stale"),
}


class EnrichmentMetrics:
    """Record runner statistics in a Prometheus registry.

    Args:
        registry: Prometheus registry (default ``prometheus_client.REGISTRY``).

    ``enabled`` is False when ``prometheus_client`` is not installed.
    """

    def __init__(self, registry: Any = None) -> None:
        try:
            from prometheus_client import REGISTRY, Counter, Gauge, Histogram
        except ImportError:
            self.enabled = False
            self._m: dict[str, Any] = {}
            return
        self.enabled = True
        target = REGISTRY if registry is None else registry
        labels = ["index", "kind"]
        with _LOCK:
            cached = _CACHE.get(id(target))
            if cached is None:
                m: dict[str, Any] = {
                    stat: Counter(f"whoosh_enrichment_{name}", doc, labels, registry=target)
                    for stat, (name, doc) in _COUNTERS.items()
                }
                m["depth"] = Gauge(
                    "whoosh_enrichment_queue_depth", "Jobs waiting for a worker", labels,
                    registry=target,
                )  # fmt: skip
                m["seconds"] = Histogram(
                    "whoosh_enrichment_processing_seconds", "Time to process one batch", labels,
                    registry=target,
                )  # fmt: skip
                m["batch"] = Histogram(
                    "whoosh_enrichment_batch_size", "Jobs per processed batch", labels,
                    buckets=(1, 2, 4, 8, 16, 32, 64, 128, 256), registry=target,
                )  # fmt: skip
                # Keep the registry referenced so its id() cannot be reused.
                cached = (target, m)
                _CACHE[id(target)] = cached
        self._m = cached[1]

    def record(
        self, index: str, kind: str, stats: dict[str, int], seconds: float, depth: int
    ) -> None:
        """Add one batch (``stats`` as returned by ``run_once``) and set the queue depth."""
        if not self.enabled:
            return
        for stat in _COUNTERS:
            if stats.get(stat):
                self._m[stat].labels(index, kind).inc(stats[stat])
        self._m["depth"].labels(index, kind).set(depth)
        if stats.get("claimed"):
            self._m["seconds"].labels(index, kind).observe(seconds)
            self._m["batch"].labels(index, kind).observe(stats["claimed"])
