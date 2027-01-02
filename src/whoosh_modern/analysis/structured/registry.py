"""Structured analyzers by name, for schemas described by a configuration."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from functools import lru_cache
from threading import Lock
from typing import Any

from whoosh_modern.analysis.structured.base import StructuredAnalyzer

__all__ = [
    "AnalyzerConfigError",
    "AnalyzerConflictError",
    "StructuredAnalyzerRegistry",
    "get_registry",
]


class AnalyzerConflictError(ValueError):
    """Another analyzer already has this name."""


class AnalyzerConfigError(ValueError):
    """The analyzer is unknown, or does not accept these options."""


class StructuredAnalyzerRegistry:
    """Analyzer classes by name.

    Args:
        builtins: Register the analyzers of whoosh-NG.
    """

    def __init__(self, *, builtins: bool = True) -> None:
        self._classes: dict[str, type[StructuredAnalyzer]] = {}
        self._lock = Lock()
        if builtins:
            from whoosh_modern.analysis.structured.codes import (
                GTINAnalyzer,
                PostalCodeAnalyzer,
                UUIDAnalyzer,
            )
            from whoosh_modern.analysis.structured.gs1 import GS1Analyzer, SSCCAnalyzer
            from whoosh_modern.analysis.structured.net import (
                EmailAnalyzer,
                IPAddressAnalyzer,
                URLAnalyzer,
            )
            from whoosh_modern.analysis.structured.phone import PhoneNumberAnalyzer

            for cls in (
                EmailAnalyzer,
                GS1Analyzer,
                GTINAnalyzer,
                IPAddressAnalyzer,
                SSCCAnalyzer,
                PhoneNumberAnalyzer,
                PostalCodeAnalyzer,
                URLAnalyzer,
                UUIDAnalyzer,
            ):
                self.register(cls)

    def register(self, analyzer: type[StructuredAnalyzer], *, replace: bool = False) -> None:
        """Add an analyzer class under its ``name``.

        Args:
            analyzer: The class.
            replace: Accept to replace another class of the same name. Indexes
                that exist keep the analyzer they were made with.

        Raises:
            AnalyzerConfigError: If the class has no name.
            AnalyzerConflictError: If the name is taken.
        """
        if not (isinstance(analyzer, type) and issubclass(analyzer, StructuredAnalyzer)):
            raise AnalyzerConfigError("a subclass of StructuredAnalyzer is needed")
        if not analyzer.name:
            raise AnalyzerConfigError(f"{analyzer.__name__} has no name")
        with self._lock:
            known = self._classes.get(analyzer.name)
            if known is not None and known is not analyzer and not replace:
                raise AnalyzerConflictError(
                    f"analyzer {analyzer.name!r} is already {known.__name__} {known.version}"
                )
            self._classes[analyzer.name] = analyzer

    def unregister(self, name: str) -> None:
        """Remove an analyzer.

        Raises:
            AnalyzerConfigError: If it is unknown.
        """
        self.get(name)
        with self._lock:
            self._classes.pop(name, None)

    def has(self, name: str) -> bool:
        """Return whether an analyzer has this name."""
        return name in self._classes

    def list(self) -> tuple[str, ...]:
        """Return the names, sorted."""
        return tuple(sorted(self._classes))

    def get(self, name: str) -> type[StructuredAnalyzer]:
        """Return an analyzer class.

        Raises:
            AnalyzerConfigError: If it is unknown.
        """
        try:
            return self._classes[name]
        except KeyError:
            raise AnalyzerConfigError(
                f"unknown analyzer {name!r}, known: {', '.join(self.list())}"
            ) from None

    def create(self, name: str, options: Mapping[str, Any] | None = None) -> StructuredAnalyzer:
        """Return an analyzer with its options.

        Raises:
            AnalyzerConfigError: If the analyzer is unknown or refuses an option.
            ImportError: If it needs a package that is not installed.
        """
        cls = self.get(name)
        given = dict(options or {})
        accepted = set(inspect.signature(cls).parameters)
        unknown = sorted(set(given) - accepted)
        if unknown:
            raise AnalyzerConfigError(
                f"analyzer {name!r} has no option {unknown[0]!r}, "
                f"accepted: {', '.join(sorted(accepted)) or 'none'}"
            )
        try:
            return cls(**given)
        except (TypeError, ValueError) as exc:
            raise AnalyzerConfigError(f"analyzer {name!r}: {exc}") from exc

    def validate_configuration(self, name: str, options: Mapping[str, Any] | None = None) -> None:
        """Check that :meth:`create` accepts these options.

        Raises:
            AnalyzerConfigError: If it does not.
            ImportError: If the analyzer needs a package that is not installed.
        """
        self.create(name, options)


@lru_cache(maxsize=1)
def get_registry() -> StructuredAnalyzerRegistry:
    """Return the shared registry."""
    return StructuredAnalyzerRegistry()
