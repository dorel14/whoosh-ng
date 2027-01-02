from __future__ import annotations

import threading
import warnings
import weakref
from collections.abc import Callable, Hashable
from typing import Any

from whoosh.middleware.context import MiddlewareContext
from whoosh.middleware.exceptions import MiddlewareError, StopOperation


class Middleware:
    """Base class for Whoosh middleware.

    Middleware can hook into the indexing and search pipeline.
    Supports both sync and async hooks via inspect.isawaitable detection.
    """

    def startup(self, context: MiddlewareContext) -> None:
        """Called once when the middleware is initialized."""
        pass

    def shutdown(self, context: MiddlewareContext) -> None:
        """Called once when the middleware is being torn down."""
        pass

    def before_index(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called before a document is indexed."""
        return context

    def after_index(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called after a document is indexed."""
        return context

    def before_delete(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called before a document is deleted."""
        return context

    def after_delete(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called after a document is deleted."""
        return context

    def before_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called before a search query is executed."""
        return context

    def after_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Called after a search query is executed."""
        return context

    def on_error(self, context: MiddlewareContext, exc: Exception) -> None:
        """Called when an exception occurs during indexing or search.

        The wrapper re-raises ``exc`` after notifying every middleware, so the
        default does nothing. Raising here replaces the original exception
        with a ``MiddlewareError``.
        """

    def on_commit(self, context: MiddlewareContext) -> None:
        """Called after a commit operation."""
        pass

    def on_close(self, context: MiddlewareContext) -> None:
        """Called when a wrapped searcher is closed (``context.searcher``)."""


class CompressionMiddleware(Middleware):
    """Sets ``_compressed = True`` on documents; it compresses nothing by itself."""

    def before_index(self, context: MiddlewareContext) -> MiddlewareContext:
        if context.document is not None:
            context.document["_compressed"] = True
        return context


class EncryptionMiddleware(Middleware):
    """Deprecated: sets ``_encrypted = True`` on documents and **encrypts nothing**.

    No part of whoosh-NG reads this mark. To protect an index at rest, encrypt
    the volume that holds it.
    """

    def __init__(self) -> None:
        warnings.warn(
            "EncryptionMiddleware encrypts nothing, it only marks documents; encrypt the "
            "volume that holds the index instead. It will be removed in 9.0.",
            DeprecationWarning,
            stacklevel=2,
        )

    def before_index(self, context: MiddlewareContext) -> MiddlewareContext:
        if context.document is not None:
            context.document["_encrypted"] = True
        return context


class MetricsMiddleware(Middleware):
    """Middleware that tracks indexing and search metrics internally."""

    def __init__(self) -> None:
        self._metrics: dict[str, int] = {}

    def after_index(self, context: MiddlewareContext) -> MiddlewareContext:
        self._metrics["documents_indexed"] = self._metrics.get("documents_indexed", 0) + 1
        return context

    def after_search(self, context: MiddlewareContext) -> MiddlewareContext:
        self._metrics["searches_executed"] = self._metrics.get("searches_executed", 0) + 1
        return context

    def get_metrics(self) -> dict[str, int]:
        return dict(self._metrics)


__all__ = [
    "Middleware",
    "CompressionMiddleware",
    "EncryptionMiddleware",
    "MetricsMiddleware",
]
