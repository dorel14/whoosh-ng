"""Thin :class:`~whoosh.plugins.manager.Plugin` wrappers for optional extras.

Entry points in the ``whoosh_ng.plugins`` group must resolve to ``Plugin``
subclasses. ``whoosh_fastapi``, ``whoosh_admin`` and the Prometheus middleware
raise ``ImportError`` at import time when their extra is missing, so these
wrappers live here and import those modules lazily. Importing this module
never requires fastapi or prometheus_client.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

from importlib.util import find_spec
from typing import Any

from whoosh.plugins.manager import Plugin


def _has(*modules: str) -> bool:
    """Return ``True`` when every named module can be found."""
    return all(find_spec(m) is not None for m in modules)


class FastAPIPlugin(Plugin):
    """Expose the FastAPI REST application factory as a plugin."""

    name = "whoosh_fastapi"
    version = "5.1.0"

    @classmethod
    def is_available(cls) -> bool:
        """Return whether fastapi is installed."""
        return _has("fastapi")

    def create_app(self, index: Any, **kwargs: Any) -> Any:
        """Build the REST app; see :func:`whoosh_fastapi.create_app`.

        Args:
            index: Index to expose.
            **kwargs: Forwarded to ``whoosh_fastapi.create_app``.

        Returns:
            A configured FastAPI application.
        """
        from whoosh_fastapi import create_app

        return create_app(index, **kwargs)


class AdminPlugin(Plugin):
    """Expose the admin UI application factory as a plugin."""

    name = "whoosh_admin"
    version = "5.1.0"

    @classmethod
    def is_available(cls) -> bool:
        """Return whether fastapi is installed."""
        return _has("fastapi")

    def create_app(self, index: Any, **kwargs: Any) -> Any:
        """Build the admin app; see :func:`whoosh_admin.create_admin_app`.

        Args:
            index: Index to administer.
            **kwargs: Forwarded to ``whoosh_admin.create_admin_app``.

        Returns:
            A configured FastAPI application.
        """
        from whoosh_admin import create_admin_app

        return create_admin_app(index, **kwargs)


class ObservabilityPlugin(Plugin):
    """Register :class:`~whoosh.middleware.metrics.PrometheusMiddleware`."""

    name = "whoosh_observability"
    version = "5.1.0"

    @classmethod
    def is_available(cls) -> bool:
        """Return whether prometheus_client is installed."""
        return _has("prometheus_client")

    def register(self, manager: Any) -> None:
        """Register the Prometheus middleware class under ``prometheus``.

        Args:
            manager: The plugin manager.
        """
        from whoosh.middleware.metrics import PrometheusMiddleware

        manager.register_middleware("prometheus", PrometheusMiddleware)


__all__ = ["AdminPlugin", "FastAPIPlugin", "ObservabilityPlugin"]
