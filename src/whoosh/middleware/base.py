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
    """Middleware that marks documents for compression at the backend level.

    Note: Compression should be applied at the storage/backend level, not on
    the raw document. This middleware marks documents with a flag for the backend
    to apply compression.
    """

    def before_index(self, context: MiddlewareContext) -> MiddlewareContext:
        if context.document is not None:
            context.document["_compressed"] = True
        return context


class EncryptionMiddleware(Middleware):
    """Middleware that marks documents for encryption at the backend level.

    Note: Encryption should be applied at the storage/backend level with explicit
    key management, not on the raw document. This middleware marks documents
    with a flag for the backend to apply encryption.
    """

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


def _freeze(value: Any) -> Hashable:
    """Return a hashable cache-key form of call arguments.

    Hashable values are used as-is (compared with ``==``, so equal queries
    share a key). Unhashable ones fall back to their ``repr`` tagged with the
    type, which never makes two different values equal by accident.

    Args:
        value: A tuple of positional arguments or a dict of keyword arguments.

    Returns:
        A hashable key part.
    """
    if isinstance(value, dict):
        value = tuple(sorted(value.items(), key=lambda item: item[0]))
    try:
        hash(value)
    except TypeError:
        return ("repr", type(value).__qualname__, repr(value))
    return value


class CacheMiddleware(Middleware):
    """Bounded cache for search results and wrapped callables.

    Search results are cached per searcher: a searcher is a point-in-time
    view of the index, so its results never go stale, and a ``Results``
    object must not outlive the searcher that produced it. The key holds the
    operation, the query, the search keyword arguments and the page number.
    Entries of a searcher are dropped when it is closed through
    :class:`~whoosh.middleware.wrappers.MiddlewareSearcher` (``on_close``).
    Searches run with a custom collector are never cached.

    :meth:`before_search` puts a cached result in ``context.results`` and
    sets ``context.metadata["_cached"] = True``; the wrapper then skips the
    search. :meth:`after_search` stores fresh results.

    :meth:`wrap` caches a callable's result keyed on its arguments. Both
    paths share the same bounded store and statistics.

    The store is guarded by a lock, so one instance can be shared by
    searchers used from several threads.

    Args:
        maxsize: Maximum number of cached entries. When full, the oldest
            entry (insertion order) is evicted.

    Raises:
        ValueError: If ``maxsize`` is not positive.

    .. deprecated:: 7.1
        Use :class:`whoosh_modern.cache.CacheBackend` implementations such as
        :class:`whoosh_modern.cache.MemoryCacheBackend` instead.
    """

    def __init__(self, maxsize: int = 128) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        warnings.warn(
            "CacheMiddleware is deprecated; use whoosh_modern.cache "
            "(CacheBackend, MemoryCacheBackend) instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        self._lock = threading.RLock()
        # key -> (weak reference to the searcher or None, value)
        self._cache: dict[Hashable, tuple[weakref.ref[Any] | None, Any]] = {}
        self._maxsize = maxsize
        self._hits = 0
        self._misses = 0

    # -- core hooks ---------------------------------------------------

    def before_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Serve a cached result for the context when available.

        Args:
            context: The current middleware context.

        Returns:
            The context, possibly populated with the cached results.
        """
        key = self._search_key(context)
        if key is None:
            return context
        with self._lock:
            found, value = self._lookup(key, context.searcher)
            if found:
                self._hits += 1
        if found:
            context.results = value
            context.metadata["_cached"] = True
        return context

    def after_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Store the search results for the context.

        Args:
            context: The current middleware context.

        Returns:
            The unchanged context.
        """
        if context.metadata.get("_cached") or context.results is None:
            return context
        key = self._search_key(context)
        if key is None:
            return context
        with self._lock:
            self._misses += 1
            self._store(key, context.results, context.searcher)
        return context

    def on_close(self, context: MiddlewareContext) -> None:
        """Drop the entries of a searcher that is being closed.

        Args:
            context: The middleware context; ``context.searcher`` is closing.
        """
        if context.searcher is None:
            return
        sid = id(context.searcher)
        with self._lock:
            for key in [k for k in self._cache if isinstance(k, tuple) and k[1] == sid]:
                del self._cache[key]

    # -- explicit access (backwards compatible) ------------------------

    def get_cached(self, query: str) -> Any | None:
        """Return the cached result of a plain ``search`` for *query*.

        Only entries stored without a searcher and without search arguments
        are visible here.

        Args:
            query: The query string.

        Returns:
            The cached result, or ``None``.
        """
        with self._lock:
            return self._lookup(self._key("search", None, query, {}, None), None)[1]

    def set_cached(self, query: str, results: Any) -> None:
        """Store *results* for a plain ``search`` of *query*.

        Args:
            query: The query string.
            results: The value to cache.
        """
        with self._lock:
            self._store(self._key("search", None, query, {}, None), results, None)

    # -- internals ----------------------------------------------------

    @staticmethod
    def _key(
        operation: str, searcher: Any, query: Hashable, kwargs: dict[str, Any], pagenum: Any
    ) -> Hashable:
        """Build a search cache key.

        Args:
            operation: The wrapper operation (``search``, ``search_page``...).
            searcher: The searcher, or ``None``.
            query: The query string, or ``(defaultfield, query)`` for ``find``.
            kwargs: The search keyword arguments.
            pagenum: The page number, or ``None``.

        Returns:
            A hashable key.
        """
        sid = None if searcher is None else id(searcher)
        return ("search", sid, operation, query, _freeze(kwargs), pagenum)

    def _search_key(self, context: MiddlewareContext) -> Hashable | None:
        """Build the cache key for a context.

        Args:
            context: The current middleware context.

        Returns:
            The cache key, or ``None`` when the search must not be cached.
        """
        if not context.query or context.collector is not None:
            return None
        query: Hashable = context.query
        if "defaultfield" in context.metadata:
            query = (context.metadata["defaultfield"], context.query)
        return self._key(
            context.operation,
            context.searcher,
            query,
            context.metadata.get("search_kwargs") or {},
            context.metadata.get("pagenum"),
        )

    def _lookup(self, key: Hashable, searcher: Any) -> tuple[bool, Any]:
        """Find an entry, checking it belongs to *searcher*.

        Args:
            key: The cache key.
            searcher: The searcher the entry must belong to, or ``None``.

        Returns:
            ``(found, value)``.
        """
        entry = self._cache.get(key)
        if entry is None:
            return False, None
        ref, value = entry
        if ref is not None and ref() is not searcher:
            # The id was reused by another searcher: the entry is stale.
            del self._cache[key]
            return False, None
        return True, value

    def _store(self, key: Hashable, value: Any, searcher: Any = None) -> None:
        """Insert an entry, evicting the oldest one when full.

        Args:
            key: Cache key.
            value: Value to cache.
            searcher: Searcher owning the entry, or ``None``.
        """
        ref = None
        if searcher is not None:
            try:
                ref = weakref.ref(searcher)
            except TypeError:
                return  # cannot verify ownership later: do not cache
        if key not in self._cache and len(self._cache) >= self._maxsize:
            del self._cache[next(iter(self._cache))]
        self._cache[key] = (ref, value)

    def wrap(self, operation: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap a callable with result caching.

        Args:
            operation: The callable to wrap.

        Returns:
            A callable caching results keyed on the operation's module,
            qualified name, and argument representation.
        """

        def wrapped(*args: Any, **kwargs: Any) -> Any:
            """Return a cached result for *operation* or compute and cache it."""
            module = getattr(operation, "__module__", "?")
            qualname = getattr(operation, "__qualname__", repr(operation))
            key = ("wrap", module, qualname, _freeze(args), _freeze(kwargs))
            with self._lock:
                found, value = self._lookup(key, None)
                if found:
                    self._hits += 1
            if found:
                return value
            result = operation(*args, **kwargs)
            with self._lock:
                self._misses += 1
                self._store(key, result)
            return result

        return wrapped

    @property
    def stats(self) -> dict[str, int]:
        """Return cache statistics.

        Returns:
            A dictionary with the ``"hits"``, ``"misses"`` and ``"size"``
            keys describing the current cache state.
        """
        with self._lock:
            return {"hits": self._hits, "misses": self._misses, "size": len(self._cache)}

    def clear(self) -> None:
        """Clear all cached entries and reset the hit/miss counters."""
        with self._lock:
            self._cache.clear()
            self._hits = 0
            self._misses = 0


__all__ = [
    "Middleware",
    "CompressionMiddleware",
    "EncryptionMiddleware",
    "MetricsMiddleware",
    "CacheMiddleware",
]
