# type: ignore
"""Observability middleware for Whoosh-NG.

Optional metrics collection with Prometheus exporter.
Requires prometheus-client to be installed.
"""

import threading

from whoosh.middleware.context import MiddlewareContext

# Collectors are keyed by registry so instances sharing a registry reuse them;
# registering the fixed metric names twice on one registry raises ValueError.
_METRICS_LOCK = threading.Lock()
_METRICS_CACHE: dict[int, tuple[object, tuple[object, object, object]]] = {}


class PrometheusMiddleware:
    """Middleware that exports metrics to Prometheus.

    Requires prometheus-client to be installed via extras.

    Args:
        registry: Prometheus registry to register collectors on. Defaults to
            ``prometheus_client.REGISTRY``.
    """

    def __init__(self, registry: object = None) -> None:
        try:
            from prometheus_client import REGISTRY, Counter, Histogram
        except ImportError as exc:
            raise ImportError(
                "PrometheusMiddleware requires prometheus-client. "
                "Install with: pip install whoosh-ng[metrics]"
            ) from exc

        target = REGISTRY if registry is None else registry
        with _METRICS_LOCK:
            cached = _METRICS_CACHE.get(id(target))
            if cached is None:
                metrics = (
                    Counter(
                        "whoosh_searches_total",
                        "Total number of searches executed",
                        registry=target,
                    ),
                    Counter(
                        "whoosh_documents_indexed_total",
                        "Total number of documents indexed",
                        registry=target,
                    ),
                    Histogram(
                        "whoosh_search_duration_seconds", "Search execution time", registry=target
                    ),
                )
                # Keep a reference to the registry so its id() cannot be reused.
                cached = (target, metrics)
                _METRICS_CACHE[id(target)] = cached
        self._search_counter, self._index_counter, self._search_duration = cached[1]

    def before_search(self, context: MiddlewareContext) -> MiddlewareContext:
        import time

        context.metadata["_start_time"] = time.time()
        return context

    def after_search(self, context: MiddlewareContext) -> MiddlewareContext:
        import time

        self._search_counter.inc()
        start = context.metadata.get("_start_time")
        if start:
            self._search_duration.observe(time.time() - start)
        return context

    def after_index(self, context: MiddlewareContext) -> MiddlewareContext:
        self._index_counter.inc()
        return context

    def on_commit(self, context: MiddlewareContext) -> None:
        pass

    def shutdown(self, context: MiddlewareContext) -> None:
        pass

    def startup(self, context: MiddlewareContext) -> None:
        pass


__all__ = ["PrometheusMiddleware"]
