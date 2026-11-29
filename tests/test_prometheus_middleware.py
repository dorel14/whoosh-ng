"""Tests for the optional Prometheus metrics middleware.

Covers :class:`whoosh.middleware.metrics.PrometheusMiddleware`: the import
behaviour when ``prometheus_client`` is absent, and the counter/histogram
updates performed by the search and index hooks. The functional tests are
skipped when ``prometheus_client`` is not installed.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import contextlib
import importlib
import sys
from collections.abc import Iterator
from typing import Any

import pytest

from whoosh.middleware.context import MiddlewareContext


@pytest.fixture
def metrics_module() -> Any:
    """Return the metrics module, reloaded so it runs against the current environment."""
    import whoosh.middleware.metrics as module

    return importlib.reload(module)


@pytest.fixture
def middleware(metrics_module: Any) -> Iterator[Any]:
    """Create a middleware instance and unregister its collectors afterwards.

    The global default registry is used. Collectors are unregistered after each
    test to avoid duplicate-name errors.
    """
    prometheus_client = pytest.importorskip("prometheus_client")
    mw = metrics_module.PrometheusMiddleware()
    try:
        yield mw
    finally:
        for collector in (mw._search_counter, mw._index_counter, mw._search_duration):
            with contextlib.suppress(KeyError):
                prometheus_client.REGISTRY.unregister(collector)


def _sample(name: str) -> float | None:
    """Read a sample value from the default Prometheus registry."""
    prometheus_client = pytest.importorskip("prometheus_client")
    return prometheus_client.REGISTRY.get_sample_value(name)


class TestMissingPrometheus:
    """Behaviour when ``prometheus_client`` cannot be imported."""

    def test_module_imports_without_prometheus(
        self, monkeypatch: pytest.MonkeyPatch, metrics_module: Any
    ) -> None:
        # A None entry in sys.modules makes any import of the package raise ImportError.
        monkeypatch.setitem(sys.modules, "prometheus_client", None)
        module = importlib.reload(metrics_module)
        assert module.PrometheusMiddleware.__name__ == "PrometheusMiddleware"

    def test_constructor_raises_clear_import_error(
        self, monkeypatch: pytest.MonkeyPatch, metrics_module: Any
    ) -> None:
        monkeypatch.setitem(sys.modules, "prometheus_client", None)
        with pytest.raises(ImportError, match="prometheus-client") as excinfo:
            metrics_module.PrometheusMiddleware()
        assert excinfo.value.__cause__ is not None
        assert "whoosh-ng[metrics]" in str(excinfo.value)


class TestPrometheusMiddleware:
    """Functional tests; skipped when ``prometheus_client`` is not installed."""

    def test_lifecycle_hooks_return_none(self, middleware: Any) -> None:
        ctx = MiddlewareContext("search")
        assert middleware.startup(ctx) is None
        assert middleware.on_commit(ctx) is None
        assert middleware.shutdown(ctx) is None

    def test_before_search_records_start_time(self, middleware: Any) -> None:
        ctx = MiddlewareContext("search")
        result = middleware.before_search(ctx)
        assert result is ctx
        assert isinstance(ctx.metadata["_start_time"], float)

    def test_after_search_increments_counter_and_observes_duration(
        self, middleware: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ctx = MiddlewareContext("search")
        ctx.metadata["_start_time"] = 100.0
        monkeypatch.setattr("time.time", lambda: 100.25)

        result = middleware.after_search(ctx)

        assert result is ctx
        assert _sample("whoosh_searches_total") == 1.0
        assert _sample("whoosh_search_duration_seconds_count") == 1.0
        assert _sample("whoosh_search_duration_seconds_sum") == pytest.approx(0.25)

    def test_after_search_without_start_time_skips_histogram(self, middleware: Any) -> None:
        middleware.after_search(MiddlewareContext("search"))
        assert _sample("whoosh_searches_total") == 1.0
        assert _sample("whoosh_search_duration_seconds_count") == 0.0

    def test_full_search_cycle_through_before_and_after(self, middleware: Any) -> None:
        ctx = MiddlewareContext("search")
        middleware.before_search(ctx)
        middleware.after_search(ctx)
        middleware.after_search(ctx)
        assert _sample("whoosh_searches_total") == 2.0
        assert _sample("whoosh_search_duration_seconds_count") == 2.0

    def test_after_index_increments_document_counter(self, middleware: Any) -> None:
        ctx = MiddlewareContext("index")
        middleware.after_index(ctx)
        middleware.after_index(ctx)
        middleware.after_index(ctx)
        assert _sample("whoosh_documents_indexed_total") == 3.0
        assert _sample("whoosh_searches_total") == 0.0


class TestRegistryIsolation:
    """Shared registry reuses collectors; separate registries stay independent."""

    def test_two_instances_same_registry_share_counter(self, metrics_module: Any) -> None:
        prometheus_client = pytest.importorskip("prometheus_client")
        registry = prometheus_client.CollectorRegistry()

        first = metrics_module.PrometheusMiddleware(registry=registry)
        second = metrics_module.PrometheusMiddleware(registry=registry)

        assert first._search_counter is second._search_counter
        first.after_search(MiddlewareContext("search"))
        second.after_search(MiddlewareContext("search"))
        assert registry.get_sample_value("whoosh_searches_total") == 2.0

    def test_separate_registries_are_independent(self, metrics_module: Any) -> None:
        prometheus_client = pytest.importorskip("prometheus_client")
        reg_a = prometheus_client.CollectorRegistry()
        reg_b = prometheus_client.CollectorRegistry()

        mw_a = metrics_module.PrometheusMiddleware(registry=reg_a)
        mw_b = metrics_module.PrometheusMiddleware(registry=reg_b)

        mw_a.after_index(MiddlewareContext("index"))
        mw_a.after_index(MiddlewareContext("index"))
        assert reg_a.get_sample_value("whoosh_documents_indexed_total") == 2.0
        assert reg_b.get_sample_value("whoosh_documents_indexed_total") == 0.0
