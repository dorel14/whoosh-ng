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
from typing import Any, Protocol

from whoosh.index import Index, exists_in, open_dir
from whoosh_modern.datasets import (
    Dataset,
    DatasetError,
    DatasetIssue,
    DatasetStore,
    FileDatasetStore,
)
from whoosh_modern.introspection import (
    DocumentPage,
    FieldInfo,
    IndexStats,
    browse,
    describe_schema,
    index_stats,
)
from whoosh_modern.searching.explanation import SearchExplanation
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio.query import (
    Capabilities,
    QueryHit,
    QueryRequest,
    QueryResults,
    capabilities,
    explain_hit,
    run_query,
)

__all__ = [
    "IndexSummary",
    "LocalBackend",
    "StudioBackend",
    "UnknownDatasetError",
    "UnknownIndexError",
]


class UnknownIndexError(KeyError):
    """No index has the requested name."""


class UnknownDatasetError(KeyError):
    """No dataset has the requested name."""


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

    def capabilities(self, name: str) -> Capabilities:
        """Tell what index ``name`` can do beyond lexical search."""
        ...

    def query(self, name: str, request: QueryRequest) -> QueryResults:
        """Run a search on index ``name``."""
        ...

    def explain(self, name: str, request: QueryRequest, hit: QueryHit) -> SearchExplanation | None:
        """Explain why ``hit`` of ``request`` ranks where it does on index ``name``."""
        ...

    def datasets(self) -> list[Dataset]:
        """Return every dataset definition, sorted by name (empty without a store)."""
        ...

    def dataset(self, name: str) -> Dataset:
        """Return dataset ``name``."""
        ...

    def dataset_issues(self, name: str) -> list[DatasetIssue]:
        """Return the problems :meth:`Dataset.validate` finds in dataset ``name``."""
        ...

    def close(self) -> None:
        """Release the resources held by the backend."""
        ...


class LocalBackend:
    """In-process backend over a :class:`SearchHub`.

    Args:
        hub: The hub holding the indexes (``Index`` or ``SearchApplication``).
        datasets: Store of the dataset definitions, if any.
    """

    def __init__(self, hub: SearchHub, datasets: DatasetStore | None = None) -> None:
        self.hub = hub
        self.dataset_store = datasets

    @classmethod
    def from_paths(
        cls, paths: Iterable[str | Path], datasets: str | Path | None = None
    ) -> LocalBackend:
        """Open the indexes found at ``paths``.

        A path holding an index is registered under its directory name; any
        other directory is searched for one index per subdirectory. Index
        files use pickle: only open directories you control.

        Args:
            paths: Index directories or parents of index directories.
            datasets: Directory of a :class:`FileDatasetStore`, if any.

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
        return cls(hub, FileDatasetStore(datasets) if datasets is not None else None)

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

    def _target(self, name: str) -> Any:
        try:
            return self.hub.get(name)
        except KeyError:
            raise UnknownIndexError(name) from None

    def _index(self, name: str) -> Index:
        target = self._target(name)
        return target if isinstance(target, Index) else target.index

    def capabilities(self, name: str) -> Capabilities:
        """Tell what index ``name`` can do beyond lexical search.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        return capabilities(self._target(name))

    def query(self, name: str, request: QueryRequest) -> QueryResults:
        """Run a search on index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
            QueryTooCostlyError: If the query goes beyond the Studio limits.
            ValueError: If the mode or the sort field is not available.
        """
        return run_query(self._target(name), request)

    def explain(self, name: str, request: QueryRequest, hit: QueryHit) -> SearchExplanation | None:
        """Explain why ``hit`` of ``request`` ranks where it does on index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
            QueryTooCostlyError: If the query goes beyond the Studio limits.
        """
        return explain_hit(self._target(name), request, hit)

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

    def datasets(self) -> list[Dataset]:
        """Return every dataset definition, sorted by name (empty without a store)."""
        if self.dataset_store is None:
            return []
        return sorted(self.dataset_store.list(), key=lambda d: d.name)

    def dataset(self, name: str) -> Dataset:
        """Return dataset ``name``.

        Raises:
            UnknownDatasetError: If no dataset has that name.
        """
        try:
            found = self.dataset_store.get(name) if self.dataset_store is not None else None
        except DatasetError:  # not a valid dataset name, e.g. typed in the URL
            found = None
        if found is None:
            raise UnknownDatasetError(name)
        return found

    def dataset_issues(self, name: str) -> list[DatasetIssue]:
        """Return the problems found in dataset ``name``.

        Raises:
            UnknownDatasetError: If no dataset has that name.
        """
        return self.dataset(name).validate()

    def close(self) -> None:
        """Close the searchers kept by the hub."""
        self.hub.close()
