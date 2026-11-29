"""Plugin base classes and the entry-point driven :class:`PluginManager`.

Plugins are discovered from the ``whoosh_ng.plugins`` entry-point group.
The historical ``whoosh.*`` groups are still scanned but deprecated. A plugin
that fails to import or instantiate is logged and skipped unless ``strict``
loading is requested.

Auteur: SoniqueBay Team
Version: 2.0.0
"""

from __future__ import annotations

import logging
import threading
import warnings
from abc import ABC
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, cast

if TYPE_CHECKING:
    from whoosh.middleware.chain import MiddlewareChain  # type: ignore[import]
    from whoosh.query import Query  # type: ignore[import]

from whoosh.util.async_utils import is_async_callable, run_async_from_sync  # type: ignore[import]

logger = logging.getLogger(__name__)

#: Canonical entry-point group for every Whoosh-NG plugin.
CANONICAL_GROUP = "whoosh_ng.plugins"

#: Legacy groups, still scanned but deprecated in favour of ``CANONICAL_GROUP``.
LEGACY_GROUPS: tuple[str, ...] = (
    "whoosh.plugins",
    "whoosh.datasources",
    "whoosh.vector.providers",
    "whoosh.middlewares",
    "whoosh.embeddings",
    "whoosh.language",
    "whoosh.apps",
)

#: Entry-point groups discovered by :meth:`PluginManager.load_plugins`.
STANDARD_GROUPS: tuple[str, ...] = (CANONICAL_GROUP, *LEGACY_GROUPS)


@dataclass
class PluginMetadata:
    """Metadata for a plugin."""

    name: str
    version: str
    depends_on: list[str] = field(default_factory=list)
    priority: int = 0
    middleware: list[str] = field(default_factory=list)


class Plugin(ABC):
    name: str
    version: str
    conflicts_with: list[str] = []
    owner: str = ""
    depends_on: list[str] = []
    priority: int = 0
    middleware: list[str] = []

    @classmethod
    def is_available(cls) -> bool:
        """Tell whether the optional dependencies of this plugin are installed.

        Returns:
            ``True`` by default. Plugins backed by optional extras override
            this so discovery can skip them without importing the extra.
        """
        return True

    def register(self, manager: PluginManager) -> None:
        pass

    def register_hooks(self) -> None:
        pass


class AnalyzerPlugin(Plugin):
    """Base class for plugins that provide custom analyzers.

    Subclasses should set the ``name`` attribute and implement
    ``register()`` to register one or more analyzers with the manager.
    """

    def register(self, manager: PluginManager) -> None:
        raise NotImplementedError


class QueryRewritePlugin(Plugin):
    """Base class for plugins that rewrite queries before execution.

    Subclasses should implement ``rewrite(query, searcher)`` to return a
    modified or replacement query.
    """

    def rewrite(self, query: Query, searcher: Any) -> Query:
        return query


class PluginManager:
    default: ClassVar[PluginManager | None] = None
    # Guards lazy creation of ``default`` (double-checked locking).
    _default_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        self._plugins: dict[str, Plugin] = {}
        self._order: list[str] = []
        self._enabled: set[str] = set()
        self._analyzers: dict[str, Any] = {}
        self._query_rewriters: dict[str, QueryRewritePlugin] = {}
        self._datasources: dict[str, Any] = {}
        self._vector_providers: dict[str, Any] = {}
        self._middlewares: dict[str, Any] = {}
        self._embeddings: dict[str, Any] = {}

    @classmethod
    def load_plugins(cls, group: str | None = None, *, strict: bool = False) -> None:
        """Discover and register plugins from entry points.

        Args:
            group: A single entry-point group to scan. ``None`` scans the
                canonical group and every legacy group.
            strict: Re-raise the first plugin failure instead of logging and
                skipping it.

        Raises:
            RuntimeError: In strict mode, when a plugin cannot be loaded.
        """
        if cls.default is None:
            with cls._default_lock:
                if cls.default is None:
                    cls.default = cls()
        groups = STANDARD_GROUPS if group is None else (group,)
        for name in groups:
            cls.default._load(name, strict=strict)

    def _load(self, group: str, *, strict: bool = False) -> None:
        from importlib.metadata import entry_points

        eps = entry_points()
        if hasattr(eps, "select"):
            group_eps = list(eps.select(group=group))
        else:
            group_eps = [ep for ep in eps if getattr(ep, "group", None) == group]
        if group_eps and group in LEGACY_GROUPS:
            warnings.warn(
                f"Entry-point group '{group}' is deprecated; "
                f"declare plugins under '{CANONICAL_GROUP}' instead.",
                DeprecationWarning,
                stacklevel=3,
            )
        for ep in group_eps:
            try:
                plugin_cls = ep.load()
                if not (isinstance(plugin_cls, type) and issubclass(plugin_cls, Plugin)):
                    raise TypeError(f"entry point '{ep.name}' is not a Plugin subclass")
                if not plugin_cls.is_available():
                    logger.info("Plugin '%s' skipped: optional dependency missing", ep.name)
                    continue
                self.register(plugin_cls())
            except Exception as exc:
                if strict:
                    raise RuntimeError(f"Failed to load plugin '{ep.name}': {exc}") from exc
                logger.warning("Skipping plugin '%s': %s", ep.name, exc, exc_info=True)

    def register(self, plugin: Plugin) -> None:
        if plugin.name in self._plugins:
            raise ValueError(f"Plugin '{plugin.name}' is already registered")
        self._plugins[plugin.name] = plugin
        self._order.append(plugin.name)
        self._enabled.add(plugin.name)
        if is_async_callable(plugin.register):
            coro = plugin.register(self)  # type: ignore[func-returns-value]
            run_async_from_sync(cast("Coroutine[Any, Any, None]", coro))
        else:
            plugin.register(self)
        plugin.register_hooks()

    def get(self, name: str) -> Plugin:
        try:
            return self._plugins[name]
        except KeyError:
            raise KeyError(f"Plugin '{name}' is not registered")

    def list_plugins(self) -> list[str]:
        return list(self._order)

    def enable(self, name: str) -> None:
        self._enabled.add(name)

    def disable(self, name: str) -> None:
        self._enabled.discard(name)

    def list_enabled(self) -> list[str]:
        return list(self._enabled)

    @staticmethod
    def _parse_version(version: str) -> tuple[int, ...]:
        return tuple(int(part) for part in version.split(".") if part.isdigit())

    def validate_version(self, name: str, required: str) -> bool:
        plugin = self.get(name)
        return self._parse_version(plugin.version) >= self._parse_version(required)

    def detect_conflicts(self, name1: str, name2: str) -> bool:
        plugin = self._plugins.get(name1)
        if plugin is None:
            return False
        return name2 in getattr(plugin, "conflicts_with", [])

    def get_middleware_chain(self) -> MiddlewareChain:
        """Return a MiddlewareChain containing all plugin middleware, sorted by priority."""
        from whoosh.middleware.chain import MiddlewareChain

        middlewares = []
        for name in self._order:
            plugin = self._plugins.get(name)
            if plugin and hasattr(plugin, "middleware"):
                for mw_name in plugin.middleware:
                    if mw_name:
                        middlewares.append(self._get_middleware(mw_name))
        return MiddlewareChain(middlewares)

    def _get_middleware(self, name: str) -> Any:
        """Import and instantiate a middleware by string name."""
        from importlib import import_module

        parts = name.rsplit(".", 1)
        module_path = parts[0]
        class_name = parts[1] if len(parts) > 1 else parts[0]
        module = import_module(module_path)
        return getattr(module, class_name)()

    def register_analyzer(self, name: str, analyzer: Any) -> None:
        """Register a named analyzer provided by an analyzer plugin."""
        self._analyzers[name] = analyzer

    def get_analyzer(self, name: str) -> Any:
        """Return a registered analyzer by name."""
        if name not in self._analyzers:
            raise KeyError(f"Analyzer '{name}' is not registered")
        return self._analyzers[name]

    def list_analyzers(self) -> list[str]:
        """Return the names of all registered analyzers."""
        return list(self._analyzers.keys())

    def register_query_rewriter(self, plugin: QueryRewritePlugin) -> None:
        """Register a query rewriter plugin."""
        self._query_rewriters[plugin.name] = plugin

    def get_query_rewriter(self, name: str) -> QueryRewritePlugin:
        """Return a registered query rewriter plugin by name."""
        if name not in self._query_rewriters:
            raise KeyError(f"Query rewriter '{name}' is not registered")
        return self._query_rewriters[name]

    def list_query_rewriters(self) -> list[str]:
        """Return the names of all registered query rewriters."""
        return list(self._query_rewriters.keys())

    # --- Datasource registry -------------------------------------------------
    def register_datasource(self, name: str, datasource: Any) -> None:
        """Register a named datasource provider."""
        self._datasources[name] = datasource

    def get_datasource(self, name: str) -> Any:
        """Return a registered datasource by name."""
        if name not in self._datasources:
            raise KeyError(f"Datasource '{name}' is not registered")
        return self._datasources[name]

    def list_datasources(self) -> list[str]:
        """Return the names of all registered datasources."""
        return list(self._datasources.keys())

    # --- Vector provider registry -------------------------------------------
    def register_vector_provider(self, name: str, provider: Any) -> None:
        """Register a named vector provider."""
        self._vector_providers[name] = provider

    def get_vector_provider(self, name: str) -> Any:
        """Return a registered vector provider by name."""
        if name not in self._vector_providers:
            raise KeyError(f"Vector provider '{name}' is not registered")
        return self._vector_providers[name]

    def list_vector_providers(self) -> list[str]:
        """Return the names of all registered vector providers."""
        return list(self._vector_providers.keys())

    # --- Middleware registry -------------------------------------------------
    def register_middleware(self, name: str, middleware: Any) -> None:
        """Register a named middleware instance/type."""
        self._middlewares[name] = middleware

    def get_middleware(self, name: str) -> Any:
        """Return a registered middleware by name."""
        if name not in self._middlewares:
            raise KeyError(f"Middleware '{name}' is not registered")
        return self._middlewares[name]

    def list_middlewares(self) -> list[str]:
        """Return the names of all registered middlewares."""
        return list(self._middlewares.keys())

    # --- Embedding registry --------------------------------------------------
    def register_embedding(self, name: str, embedding: Any) -> None:
        """Register a named embedding provider."""
        self._embeddings[name] = embedding

    def get_embedding(self, name: str) -> Any:
        """Return a registered embedding provider by name."""
        if name not in self._embeddings:
            raise KeyError(f"Embedding '{name}' is not registered")
        return self._embeddings[name]

    def list_embeddings(self) -> list[str]:
        """Return the names of all registered embedding providers."""
        return list(self._embeddings.keys())
