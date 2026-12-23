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
from whoosh_modern.introspection import (
    DocumentPage,
    FieldInfo,
    IndexStats,
    browse,
    describe_schema,
    index_stats,
)
from whoosh_modern.searching.hub import SearchHub

__all__ = ["IndexSummary", "LocalBackend", "StudioBackend", "UnknownIndexError"]


class UnknownIndexError(KeyError):
    """No index has the requested name."""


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

    def schema(self, name: str) -> list[FieldInfo]:
        """Describe the fields of index ``name``."""
        ...

    def stats(self, name: str, top_terms: int = 10) -> IndexStats:
        """Read the statistics of index ``name``."""
        ...

    def browse(self, name: str, offset: int = 0, limit: int = 20) -> DocumentPage:
        """Return a page of the stored documents of index ``name``."""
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
            index = self._index(name)
            summaries.append(IndexSummary(name, index.doc_count(), tuple(index.schema.names())))
        return summaries

    def _index(self, name: str) -> Index:
        try:
            target = self.hub.get(name)
        except KeyError:
            raise UnknownIndexError(name) from None
        return target if isinstance(target, Index) else target.index

    def schema(self, name: str) -> list[FieldInfo]:
        """Describe the fields of index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        return describe_schema(self._index(name).schema)

    def stats(self, name: str, top_terms: int = 10) -> IndexStats:
        """Read the statistics of index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        return index_stats(self._index(name), top_terms=top_terms)

    def browse(self, name: str, offset: int = 0, limit: int = 20) -> DocumentPage:
        """Return a page of the stored documents of index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        return browse(self._index(name), offset=offset, limit=limit)

    def close(self) -> None:
        """Close the searchers kept by the hub."""
        self.hub.close()
