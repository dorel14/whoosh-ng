"""Context object passed to middleware hooks."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any


@dataclass(eq=False)
class MiddlewareContext:
    """Context object passed to middleware hooks.

    Contains all information about the current operation without passing many
    arguments. ``operation`` names the wrapper call (``"add_document"``,
    ``"search"``, ``"commit"``...). The other attributes are filled by the
    wrapper that runs the hooks; ``labels`` and ``metadata`` are free-form.

    Args:
        operation: Name of the operation being run.
    """

    operation: str
    index: Any = None
    backend: Any = None
    writer: Any = None
    searcher: Any = None
    document: dict[str, Any] | None = None
    query: str = ""
    collector: Any = None
    results: Any = None
    labels: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def copy(self) -> MiddlewareContext:
        """Create a shallow copy of the context.

        ``labels`` and ``metadata`` are copied; other values are shared.

        Returns:
            The new context.
        """
        return dataclasses.replace(self, labels=dict(self.labels), metadata=dict(self.metadata))


__all__ = ["MiddlewareContext"]
