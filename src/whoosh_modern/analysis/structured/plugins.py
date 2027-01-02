"""Analyzers installed as Python packages.

A package announces its analyzers with an entry point::

    [project.entry-points."whoosh_ng.plugins.analyzers"]
    warehouse = "my_package:plugin"

The target is an :class:`AnalyzerPlugin`, one analyzer class, or the definition
of a :class:`~whoosh_modern.analysis.structured.custom.CustomAnalyzer`.

Installing a package does not run it: :func:`installed_plugins` lists the names
without importing anything, and only the plugins asked for are loaded, by
:func:`load_plugins` or by the :data:`PLUGINS_VARIABLE` environment variable.
Only installed packages are looked at, never a directory.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import metadata
from typing import TYPE_CHECKING, Any, Literal

from whoosh_modern.analysis.structured.base import StructuredAnalyzer

if TYPE_CHECKING:
    from whoosh_modern.analysis.structured.registry import StructuredAnalyzerRegistry

logger = logging.getLogger(__name__)

__all__ = [
    "ENTRY_POINT_GROUP",
    "PLUGINS_VARIABLE",
    "AnalyzerPlugin",
    "InstalledPlugin",
    "PluginError",
    "installed_plugins",
    "load_plugins",
]

ENTRY_POINT_GROUP = "whoosh_ng.plugins.analyzers"
#: Names of the plugins that the shared registry loads, separated by commas, or ``all``.
PLUGINS_VARIABLE = "WHOOSH_NG_ANALYZER_PLUGINS"


class PluginError(ValueError):
    """A plugin is missing, malformed or made for another version."""


@dataclass(frozen=True)
class AnalyzerPlugin:
    """What a package says of its analyzers.

    Attributes:
        name: Name of the plugin.
        version: Its version.
        analyzers: Analyzer classes, or definitions as data.
        min_version: First whoosh-ng version it works with (``"8.0"``).
        max_version: First version it does **not** work with (``"9"``).
        requires: Packages it needs, by distribution name.
    """

    name: str
    version: str
    analyzers: tuple[type[StructuredAnalyzer] | Mapping[str, Any], ...]
    min_version: str = ""
    max_version: str = ""
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class InstalledPlugin:
    """A plugin that is installed, known without loading it.

    Attributes:
        name: Name of its entry point.
        package: Name of its package.
        version: Version of its package.
        target: Object it points to, ``my_package:plugin``.
    """

    name: str
    package: str
    version: str
    target: str


def _entry_points() -> list[metadata.EntryPoint]:
    return sorted(metadata.entry_points(group=ENTRY_POINT_GROUP), key=lambda ep: ep.name)


def installed_plugins() -> tuple[InstalledPlugin, ...]:
    """Return the plugins that are installed, without importing them."""
    return tuple(
        InstalledPlugin(
            ep.name, ep.dist.name if ep.dist else "", ep.dist.version if ep.dist else "", ep.value
        )
        for ep in _entry_points()
    )


def _numbers(version: str) -> tuple[int, ...]:
    """Return ``8.2.1rc1`` as ``(8, 2, 1)``, without trailing zeros."""
    numbers = [int(n) for n in re.findall(r"\d+", re.split(r"[a-z+-]", version, maxsplit=1)[0])]
    while numbers and not numbers[-1]:
        numbers.pop()
    return tuple(numbers)


def _own_version() -> str:
    try:
        return metadata.version("whoosh-ng")
    except metadata.PackageNotFoundError:  # run from the sources
        return ""


def _as_plugin(target: Any, name: str, version: str) -> AnalyzerPlugin:
    if isinstance(target, AnalyzerPlugin):
        return target
    if isinstance(target, Mapping) or (
        isinstance(target, type) and issubclass(target, StructuredAnalyzer)
    ):
        return AnalyzerPlugin(name, version, (target,))
    raise PluginError("an AnalyzerPlugin, an analyzer class or a definition is expected")


def check_plugin(plugin: AnalyzerPlugin) -> None:
    """Check what a plugin says of itself.

    Raises:
        PluginError: If a name, a version or a package is missing, or if the
            plugin is made for another version of whoosh-ng.
    """
    if not plugin.name or not _numbers(plugin.version):
        raise PluginError("a plugin needs a name and a version")
    if not plugin.analyzers:
        raise PluginError("the plugin has no analyzer")
    own = _own_version()
    if own and plugin.min_version and _numbers(own) < _numbers(plugin.min_version):
        raise PluginError(f"whoosh-ng {plugin.min_version} or later is needed, this is {own}")
    if own and plugin.max_version and _numbers(own) >= _numbers(plugin.max_version):
        raise PluginError(f"whoosh-ng before {plugin.max_version} is needed, this is {own}")
    for package in plugin.requires:
        try:
            metadata.version(package)
        except metadata.PackageNotFoundError:
            raise PluginError(f"package {package!r} is not installed") from None


def load_plugins(
    registry: StructuredAnalyzerRegistry, names: Iterable[str] | Literal["all"] = "all"
) -> tuple[str, ...]:
    """Load installed plugins and register their analyzers.

    A plugin is registered whole or not at all, and never takes the name of
    an analyzer that exists.

    Args:
        registry: Where to register.
        names: Names of the plugins, or ``"all"``.

    Returns:
        The names of the analyzers added.

    Raises:
        PluginError: If a plugin named is not installed, or cannot be used.
            With ``"all"``, a plugin that cannot be used is logged and skipped.
    """
    found = {ep.name: ep for ep in _entry_points()}
    wanted = list(found) if names == "all" else list(names)
    added: list[str] = []
    for name in wanted:
        if name not in found:
            raise PluginError(
                f"plugin {name!r} is not installed, found: {', '.join(found) or 'none'}"
            )
        try:
            added += _load(registry, found[name])
        except Exception as exc:  # the code of a package can raise anything
            if names != "all":
                raise PluginError(f"plugin {name!r}: {exc}") from exc
            logger.warning("Analyzer plugin %r skipped: %s", name, exc)
    return tuple(added)


def _load(registry: StructuredAnalyzerRegistry, ep: metadata.EntryPoint) -> list[str]:
    plugin = _as_plugin(ep.load(), ep.name, ep.dist.version if ep.dist else "0.1")
    check_plugin(plugin)
    done: list[str] = []
    try:
        for analyzer in plugin.analyzers:
            before = set(registry.list())
            if isinstance(analyzer, Mapping):
                registry.define(analyzer)
            else:
                registry.register(analyzer)
            done += sorted(set(registry.list()) - before)
    except Exception:
        for name in done:
            registry.unregister(name)
        raise
    return done


def load_from_environment(registry: StructuredAnalyzerRegistry) -> None:
    """Load the plugins that :data:`PLUGINS_VARIABLE` names; problems are logged."""
    names = [n.strip() for n in os.environ.get(PLUGINS_VARIABLE, "").split(",") if n.strip()]
    for name in names:
        try:
            load_plugins(registry, "all" if name == "all" else (name,))
        except PluginError as exc:
            logger.warning("%s: %s", PLUGINS_VARIABLE, exc)
