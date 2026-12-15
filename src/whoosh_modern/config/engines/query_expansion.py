"""Engine for building a ``QueryExpansionMiddleware`` from ``WhooshNGConfig.query_expansion``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from typing import Any

from whoosh_modern.config.models import WhooshNGConfig


class QueryExpansionEngine:
    """Build the query expansion middleware described by ``query_expansion``.

    Attributes:
        _config: The merged application configuration.
    """

    def __init__(self, config: WhooshNGConfig) -> None:
        """Initialize the engine with a merged configuration.

        Args:
            config: Merged Whoosh-NG configuration.
        """
        self._config = config

    def build(self, schema: Any) -> Any:
        """Build the middleware for an index schema.

        Args:
            schema: The schema of the built index, used to pick the expanded
                field when ``query_expansion.field`` is not set.

        Returns:
            A :class:`whoosh_modern.query_expansion.QueryExpansionMiddleware`,
            or ``None`` when expansion is absent or disabled.

        Raises:
            ValueError: If no field can be expanded (the field is not in the
                schema, or the schema has no TEXT field).
        """
        settings = self._config.query_expansion
        if settings is None or not settings.enabled:
            return None
        from whoosh.fields import TEXT
        from whoosh_modern.query_expansion import (
            QueryExpansionMiddleware,
            QueryExpansionPresets,
        )

        fieldname = settings.field
        if fieldname is None:
            text_fields = [name for name in schema.names() if isinstance(schema[name], TEXT)]
            if not text_fields:
                raise ValueError("query_expansion needs a TEXT field to expand; the index has none")
            fieldname = text_fields[0]
        elif fieldname not in schema:
            raise ValueError(f"query_expansion.field {fieldname!r} is not in the index schema")
        elif not isinstance(schema[fieldname], TEXT):
            raise ValueError(f"query_expansion.field {fieldname!r} must be a TEXT field")
        preset = getattr(QueryExpansionPresets, settings.preset)
        expander = preset(fieldname, settings.synonyms)
        return QueryExpansionMiddleware(expander, default=settings.default)


__all__ = ["QueryExpansionEngine"]
