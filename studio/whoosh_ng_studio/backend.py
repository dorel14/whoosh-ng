"""Engine access for Search Studio.

The pages talk to a :class:`StudioBackend`, never to the engine directly, so
an HTTP client to ``whoosh_fastapi`` can replace :class:`LocalBackend` later
without touching them. :class:`LocalBackend` runs in the Studio process and
uses only the public whoosh-ng API (:class:`~whoosh_modern.searching.hub.SearchHub`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from whoosh.index import Index, exists_in, open_dir
from whoosh_modern.searching.hub import SearchHub

__all__ = ["IndexSummary", "LocalBackend", "StudioBackend"]


@dataclass(frozen=True)
class IndexSummary:
    """What the Studio home page shows about one index.

    Attributes:
        name: Name of the index in the backend.
        doc_count: Number of live documents.
        fields: Schema field names, in schema order.
    """

    name: str
    doc_count: int
    fields: tuple[str, ...]


class StudioBackend(Protocol):
    """The engine operations Search Studio uses."""

    def indexes(self) -> list[IndexSummary]:
        """Return a summary of every index, in registration order."""
        ...

    def close(self) -> None:
        """Release the resources held by the backend."""
        ...


class LocalBackend:
    """In-process backend over a :class:`SearchHub`.

    Args:
        hub: The hub holding the indexes (``Index`` or ``SearchApplication``).
    """

    def __init__(self, hub: SearchHub) -> None:
        self.hub = hub

    @classmethod
    def from_paths(cls, paths: Iterable[str | Path]) -> LocalBackend:
        """Open the indexes found at ``paths``.

        A path holding an index is registered under its directory name; any
        other directory is searched for one index per subdirectory. Index
        files use pickle: only open directories you control.

        Args:
            paths: Index directories or parents of index directories.

        Returns:
            A backend over the indexes found.

        Raises:
            NotADirectoryError: If a path is not a directory.
        """
        hub = SearchHub()
        for raw in paths:
            path = Path(raw)
            if exists_in(path):
                hub.register(path.resolve().name, open_dir(path))
            else:
                hub.auto_discover(path)
        return cls(hub)

    def indexes(self) -> list[IndexSummary]:
        """Return a summary of every index of the hub.

        Returns:
            One summary per index, in registration order.
        """
        summaries = []
        for name in self.hub.names():
            target = self.hub.get(name)
            index = target if isinstance(target, Index) else target.index
            summaries.append(IndexSummary(name, index.doc_count(), tuple(index.schema.names())))
        return summaries

    def close(self) -> None:
        """Close the searchers kept by the hub."""
        self.hub.close()
