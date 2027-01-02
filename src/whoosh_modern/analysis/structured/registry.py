"""Structured analyzers by name, for schemas described by a configuration."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from functools import lru_cache
from threading import Lock
from typing import Any

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.plugins import installed_plugins, load_from_environment

__all__ = [
    "PRESETS",
    "AnalyzerConfigError",
    "AnalyzerConflictError",
    "StructuredAnalyzerRegistry",
    "get_registry",
]


#: Identifiers that usually come together, by kind of application.
PRESETS: dict[str, tuple[str, ...]] = {
    "catalog": ("gtin", "sku", "isbn", "issn", "isrc", "url"),
    "contacts": ("email", "phone", "postal_code", "siren", "siret", "vat", "url"),
    "logistics": ("gs1", "gtin", "sku", "sscc", "container", "postal_code"),
    "trade": ("container", "customs_code", "eori", "incoterm", "mrn", "gtin", "vat"),
    "vehicles": ("vin", "phone", "postal_code"),
    "technical": ("email", "ip", "url", "uuid"),
}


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
        self._definitions: dict[str, dict[str, Any]] = {}
        self._lock = Lock()
        if builtins:
            from whoosh_modern.analysis.structured.codes import (
                GTINAnalyzer,
                PostalCodeAnalyzer,
                UUIDAnalyzer,
            )
            from whoosh_modern.analysis.structured.company import (
                IBANAnalyzer,
                NIRAnalyzer,
                SIRENAnalyzer,
                SIRETAnalyzer,
                VATAnalyzer,
            )
            from whoosh_modern.analysis.structured.custom import CustomAnalyzer
            from whoosh_modern.analysis.structured.gs1 import GS1Analyzer, SSCCAnalyzer
            from whoosh_modern.analysis.structured.net import (
                EmailAnalyzer,
                IPAddressAnalyzer,
                URLAnalyzer,
            )
            from whoosh_modern.analysis.structured.phone import PhoneNumberAnalyzer
            from whoosh_modern.analysis.structured.trade import (
                ContainerAnalyzer,
                CustomsCodeAnalyzer,
                EORIAnalyzer,
                IncotermAnalyzer,
                MRNAnalyzer,
            )
            from whoosh_modern.analysis.structured.works import (
                ISBNAnalyzer,
                ISRCAnalyzer,
                ISSNAnalyzer,
                SKUAnalyzer,
                VINAnalyzer,
            )

            for cls in (
                CustomAnalyzer,
                ContainerAnalyzer,
                CustomsCodeAnalyzer,
                EORIAnalyzer,
                IncotermAnalyzer,
                MRNAnalyzer,
                IBANAnalyzer,
                NIRAnalyzer,
                SIRENAnalyzer,
                SIRETAnalyzer,
                VATAnalyzer,
                ISBNAnalyzer,
                ISRCAnalyzer,
                ISSNAnalyzer,
                SKUAnalyzer,
                VINAnalyzer,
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

    @classmethod
    def preset(cls, name: str) -> StructuredAnalyzerRegistry:
        """Return a registry that holds the analyzers of one of :data:`PRESETS`.

        With it, :func:`~whoosh_modern.analysis.structured.detect_identifier`
        proposes only what such an application holds.

        Raises:
            AnalyzerConfigError: If the preset is unknown.
        """
        if name not in PRESETS:
            raise AnalyzerConfigError(f"unknown preset {name!r}, known: {', '.join(PRESETS)}")
        every, found = cls(), cls(builtins=False)
        for analyzer in PRESETS[name]:
            found.register(every.get(analyzer))
        return found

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
            self._definitions.pop(analyzer.name, None)

    def define(self, definition: Mapping[str, Any], *, replace: bool = False) -> None:
        """Add an analyzer described by data, under the name it gives.

        Args:
            definition: See
                :class:`~whoosh_modern.analysis.structured.custom.CustomAnalyzer`.
            replace: Accept to replace another analyzer of the same name.

        Raises:
            AnalyzerConfigError: If the definition is wrong.
            AnalyzerConflictError: If the name is taken.
        """
        from whoosh_modern.analysis.structured.custom import CustomAnalyzer

        try:
            checked = CustomAnalyzer(definition).definition
        except ValueError as exc:
            raise AnalyzerConfigError(f"analyzer definition: {exc}") from exc
        name = checked["name"]
        with self._lock:
            if name in self._classes and self._definitions.get(name) != checked and not replace:
                raise AnalyzerConflictError(f"analyzer {name!r} exists already")
            self._classes[name] = CustomAnalyzer
            self._definitions[name] = checked

    def definition(self, name: str) -> dict[str, Any] | None:
        """Return the definition of an analyzer described by data, or ``None``."""
        found = self._definitions.get(name)
        return dict(found) if found is not None else None

    def unregister(self, name: str) -> None:
        """Remove an analyzer.

        Raises:
            AnalyzerConfigError: If it is unknown.
        """
        self.get(name)
        with self._lock:
            self._classes.pop(name, None)
            self._definitions.pop(name, None)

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
            hint = ""
            if name in {plugin.name for plugin in installed_plugins()}:
                hint = "; a plugin of this name is installed but not loaded, see load_plugins()"
            raise AnalyzerConfigError(
                f"unknown analyzer {name!r}, known: {', '.join(self.list())}{hint}"
            ) from None

    def facet(self, name: str) -> str:
        """Return the component of an analyzer that groups values well, or nothing.

        Raises:
            AnalyzerConfigError: If the analyzer is unknown.
        """
        cls = self.get(name)
        definition = self._definitions.get(name)
        return str(definition.get("facet") or "") if definition is not None else cls.facet

    def is_sensitive(self, name: str) -> bool:
        """Return whether the values of an analyzer are private.

        Raises:
            AnalyzerConfigError: If the analyzer is unknown.
        """
        cls = self.get(name)
        definition = self._definitions.get(name)
        return bool(definition.get("sensitive")) if definition is not None else cls.sensitive

    def create(self, name: str, options: Mapping[str, Any] | None = None) -> StructuredAnalyzer:
        """Return an analyzer with its options.

        Raises:
            AnalyzerConfigError: If the analyzer is unknown or refuses an option.
            ImportError: If it needs a package that is not installed.
        """
        cls = self.get(name)
        given = dict(options or {})
        accepted = set(inspect.signature(cls).parameters)
        if name in self._definitions:
            accepted.discard("definition")
        unknown = sorted(set(given) - accepted)
        if unknown:
            raise AnalyzerConfigError(
                f"analyzer {name!r} has no option {unknown[0]!r}, "
                f"accepted: {', '.join(sorted(accepted)) or 'none'}"
            )
        try:
            if name in self._definitions:
                given["definition"] = self._definitions[name]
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
    """Return the shared registry, with the plugins that the environment names."""
    registry = StructuredAnalyzerRegistry()
    load_from_environment(registry)
    return registry
