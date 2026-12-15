"""Engine for building a Whoosh ``Schema`` from ``WhooshNGConfig.fields``.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from whoosh.fields import (
    BOOLEAN,
    DATETIME,
    ID,
    KEYWORD,
    NUMERIC,
    TEXT,
    Schema,
)
from whoosh_modern.config.engines.analyzer import AnalyzerEngine
from whoosh_modern.config.models import WhooshNGConfig


class SchemaEngine:
    """Build a Whoosh ``Schema`` from ``WhooshNGConfig.fields``.

    Each field gets its type, ``stored`` and ``sortable`` options, and text
    fields the analyzer of :class:`AnalyzerEngine` (language, stop words,
    stemming with dictionary stem overrides).

    Attributes:
        _config: The merged application configuration.
        _analyzers: Engine building the text analyzers.
    """

    def __init__(
        self, config: WhooshNGConfig, stem_overrides: Mapping[str, str] | None = None
    ) -> None:
        """Initialize the engine with a merged configuration.

        Args:
            config: Merged Whoosh-NG configuration.
            stem_overrides: Optional word -> stem mapping applied to every
                stemmed text field (see :class:`AnalyzerEngine`).
        """
        self._config = config
        self._analyzers = AnalyzerEngine(config, stem_overrides)

    def build(self) -> Schema:
        """Build a Whoosh ``Schema`` from the configured fields.

        Returns:
            A configured Whoosh ``Schema`` instance.
        """
        return Schema(**self.build_fields())

    def build_fields(self) -> dict[str, Any]:
        """Build the field objects of the configured fields.

        Returns:
            Field name -> Whoosh field object.
        """
        return {
            name: self._field(field_config) for name, field_config in self._config.fields.items()
        }

    def _field(self, field_config: Any) -> Any:
        field_type = field_config.type.lower()
        stored = field_config.stored
        sortable = field_config.sortable
        if field_type == "keyword":
            return KEYWORD(stored=stored, sortable=sortable)
        if field_type == "numeric":
            return NUMERIC(stored=stored, sortable=sortable)
        if field_type == "datetime":
            return DATETIME(stored=stored, sortable=sortable)
        if field_type == "boolean":
            return BOOLEAN(stored=stored)
        if field_type == "id":
            return ID(stored=stored, sortable=sortable)
        analyzer = self._analyzers.analyzer_for(field_config)
        if analyzer is None:
            return TEXT(stored=stored, sortable=sortable)
        return TEXT(stored=stored, sortable=sortable, analyzer=analyzer)
