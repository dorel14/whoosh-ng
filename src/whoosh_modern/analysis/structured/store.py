"""Keep the definitions of identifiers in a directory, one JSON file each.

Search Studio writes them; an application reads the same directory::

    DefinitionStore("workspace/codes").load()
    schema = Schema(loc=TEXT(analyzer=get_registry().create("warehouse_location")))
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from whoosh_modern.analysis.structured.custom import check_definition
from whoosh_modern.analysis.structured.registry import (
    AnalyzerConfigError,
    AnalyzerConflictError,
    StructuredAnalyzerRegistry,
    get_registry,
)

logger = logging.getLogger(__name__)

__all__ = ["DefinitionStore"]


class DefinitionStore:
    """Definitions kept in a directory and known to a registry.

    Args:
        directory: Where the files are; created at the first save.
        registry: Where the analyzers are registered; the shared one if omitted.
    """

    def __init__(
        self, directory: str | Path, registry: StructuredAnalyzerRegistry | None = None
    ) -> None:
        self.directory = Path(directory)
        self.registry = registry or get_registry()

    def list(self) -> list[dict[str, Any]]:
        """Return the definitions, by name; a file that is wrong is logged and skipped."""
        found = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                definition = check_definition(json.loads(path.read_text(encoding="utf-8")))
                if definition["name"] != path.stem:
                    raise ValueError("the name is not that of the file")
            except (OSError, TypeError, ValueError) as exc:
                logger.warning("Definition %s skipped: %s", path.name, exc)
                continue
            found.append(definition)
        return found

    def get(self, name: str) -> dict[str, Any] | None:
        """Return one definition, or ``None``."""
        return next((d for d in self.list() if d["name"] == name), None)

    def load(self) -> tuple[str, ...]:
        """Register every definition; return their names.

        One whose name belongs to another analyzer is logged and skipped.
        """
        names = []
        for definition in self.list():
            try:
                self._define(definition)
            except AnalyzerConflictError as exc:
                logger.warning("Definition %s skipped: %s", definition["name"], exc)
                continue
            names.append(definition["name"])
        return tuple(names)

    def _define(self, definition: Mapping[str, Any]) -> None:
        """Register a definition, over another definition of this name only."""
        known = self.registry.definition(str(definition.get("name")))
        self.registry.define(definition, replace=known is not None)

    def save(self, definition: Mapping[str, Any]) -> dict[str, Any]:
        """Register a definition and write it; replaces the one of the same name.

        Indexes that exist keep the definition they were made with.

        Returns:
            The checked definition.

        Raises:
            AnalyzerConfigError: If it is wrong.
            AnalyzerConflictError: If its name is that of another analyzer.
            OSError: If it cannot be written; nothing changes then.
        """
        before = self.registry.definition(str(definition.get("name")))
        self._define(definition)
        checked = self.registry.definition(definition["name"])
        assert checked is not None
        path = self.directory / f"{checked['name']}.json"
        part = path.with_suffix(f".{uuid.uuid4().hex}.part")
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            part.write_text(json.dumps(checked, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(part, path)  # never half a file
        except OSError:  # the registry says what the directory holds
            self.registry.unregister(checked["name"])
            if before is not None:
                self.registry.define(before)
            raise
        return checked

    def delete(self, name: str) -> None:
        """Forget a definition and delete its file.

        Raises:
            AnalyzerConfigError: If there is none of this name here.
        """
        if self.get(name) is None:
            raise AnalyzerConfigError(f"no definition {name!r}")
        (self.directory / f"{name}.json").unlink()
        if self.registry.definition(name) is not None:
            self.registry.unregister(name)
