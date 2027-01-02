"""Engine access for Search Studio.

The pages talk to a :class:`StudioBackend`, never to the engine directly, so
an HTTP client to ``whoosh_fastapi`` can replace :class:`LocalBackend` later
without touching them. :class:`LocalBackend` runs in the Studio process and
uses only the public whoosh-ng API (:class:`~whoosh_modern.searching.hub.SearchHub`).

Operations (sync, enrichment queues, backups) are off unless the services are
handed to :class:`LocalBackend`. Studio changes or deletes only the datasets of
its own workspace, and never restores a backup.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from whoosh.index import Index, exists_in, open_dir
from whoosh_modern.backup import (
    BackupManifest,
    LocalDestination,
    backup_index,
    list_backups,
    verify_backup,
)
from whoosh_modern.datasets import (
    Dataset,
    DatasetError,
    DatasetIssue,
    DatasetStore,
    FileDatasetStore,
)
from whoosh_modern.enrichment import QueueStatus, SqliteEnrichmentStore
from whoosh_modern.evaluation import EvaluationReport
from whoosh_modern.evaluation import evaluate as evaluate_search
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
from whoosh_modern.sync import SyncCounters, SyncManager, SyncRun
from whoosh_ng_studio.query import (
    MAX_LIMIT,
    Capabilities,
    QueryHit,
    QueryRequest,
    QueryResults,
    Suggestions,
    capabilities,
    explain_hit,
    id_field,
    run_query,
    suggest,
)
from whoosh_ng_studio.workspace import Workspace

__all__ = [
    "IndexSummary",
    "LocalBackend",
    "OperationUnavailableError",
    "Operations",
    "StudioBackend",
    "UnknownDatasetError",
    "UnknownIndexError",
]


class UnknownIndexError(KeyError):
    """No index has the requested name."""


class OperationUnavailableError(RuntimeError):
    """The operation needs a service the backend was not given."""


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

    #: Where datasets are created; ``None`` turns the creation off.
    workspace: Workspace | None

    def indexes(self) -> list[IndexSummary]:
        """Return a summary of every index, in registration order."""
        ...

    def schema(self, name: str) -> list[FieldInfo]:
        """Describe the fields of index ``name``."""
        ...

    def stats(self, name: str, top_terms: int = 10) -> IndexStats:
        """Read the statistics of index ``name``."""
        ...

    def top_terms(self, name: str, field: str, limit: int = 10) -> list[tuple[str, float]]:
        """Return the most frequent terms of ``field``, most frequent first."""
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

    def suggest(self, name: str, request: QueryRequest) -> Suggestions:
        """Propose queries and documents of index ``name`` for the text being typed."""
        ...

    def explain(self, name: str, request: QueryRequest, hit: QueryHit) -> SearchExplanation | None:
        """Explain why ``hit`` of ``request`` ranks where it does on index ``name``."""
        ...

    def evaluate(
        self,
        name: str,
        strategies: Mapping[str, QueryRequest],
        queries: Mapping[str, str],
        qrels: Mapping[str, Mapping[str, float]],
        k: int = 10,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, EvaluationReport]:
        """Measure each strategy on ``queries`` against ``qrels``; one report per strategy."""
        ...

    def missing_doc_ids(self, name: str, ids: Iterable[str]) -> list[str] | None:
        """Return the ids of ``ids`` no document of index ``name`` has (``None``: cannot tell)."""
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

    def operations(self) -> Operations:
        """Tell which operations are available."""
        ...

    def sync_history(self, dataset: str, limit: int = 20) -> list[SyncRun]:
        """Return the latest sync runs of ``dataset``, newest first."""
        ...

    def create_dataset(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None = None
    ) -> SyncRun:
        """Create ``dataset``, index its source and open the index."""
        ...

    def can_change(self, name: str) -> bool:
        """Tell whether dataset ``name`` can be changed and deleted."""
        ...

    def update_dataset(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None = None
    ) -> SyncRun:
        """Replace the definition of ``dataset`` and index its source again."""
        ...

    def delete_dataset(self, name: str) -> None:
        """Delete dataset ``name`` and its index."""
        ...

    def sync(self, dataset: str, mode: str = "incremental") -> SyncRun:
        """Synchronize ``dataset`` once and return the run."""
        ...

    def enrichment_status(self) -> list[QueueStatus]:
        """Return the state of every enrichment queue."""
        ...

    def set_enrichment_paused(self, index_id: str, kind: str, paused: bool) -> None:
        """Pause or resume one enrichment queue."""
        ...

    def backups(self, name: str) -> list[BackupManifest]:
        """Return the backups of index ``name``, oldest first."""
        ...

    def backup(self, name: str) -> BackupManifest:
        """Back up index ``name`` and return the manifest."""
        ...

    def verify_backup(self, name: str, backup_id: str) -> BackupManifest:
        """Check backup ``backup_id`` of index ``name`` without restoring it."""
        ...

    def close(self) -> None:
        """Release the resources held by the backend."""
        ...


@dataclass(frozen=True)
class Operations:
    """Operations a backend can run.

    Attributes:
        sync: Dataset synchronization (a ``SyncManager`` is set).
        enrichment: Enrichment queue status and pause/resume.
        backups: Index backups (a backup directory is set).
        create: Datasets created from files (a workspace is set).
    """

    sync: bool = False
    enrichment: bool = False
    backups: bool = False
    create: bool = False


class LocalBackend:
    """In-process backend over a :class:`SearchHub`.

    Args:
        hub: The hub holding the indexes (``Index`` or ``SearchApplication``).
        datasets: Store of the dataset definitions, if any.
        sync: Synchronizes the datasets; turns on the sync operations.
        enrichment: Enrichment outbox; turns on the queue status and pause/resume.
        backups: Directory of the backups, one subdirectory per index; turns
            on the backup operations.
        workspace: Where Studio creates datasets and their indexes; gives the
            dataset store and the synchronization when they are not given.
    """

    def __init__(
        self,
        hub: SearchHub,
        datasets: DatasetStore | None = None,
        *,
        sync: SyncManager | None = None,
        enrichment: SqliteEnrichmentStore | None = None,
        backups: str | Path | None = None,
        workspace: Workspace | None = None,
    ) -> None:
        self.hub = hub
        self.workspace = workspace
        if workspace is not None:
            datasets = datasets if datasets is not None else workspace.datasets
            sync = sync if sync is not None else workspace.sync
            for name, index in workspace.indexes():
                hub.register(name, index)
        self.dataset_store = datasets
        self.sync_manager = sync
        self.enrichment_store = enrichment
        self.backup_root = Path(backups) if backups is not None else None

    @classmethod
    def from_paths(
        cls,
        paths: Iterable[str | Path],
        datasets: str | Path | None = None,
        *,
        workspace: Workspace | None = None,
    ) -> LocalBackend:
        """Open the indexes found at ``paths``.

        A path holding an index is registered under its directory name; any
        other directory is searched for one index per subdirectory. Index
        files use pickle: only open directories you control.

        Args:
            paths: Index directories or parents of index directories.
            datasets: Directory of a :class:`FileDatasetStore`, if any.
            workspace: Where datasets are created, if they can be.

        Returns:
            A backend over the indexes found.

        Raises:
            NotADirectoryError: If a path is not a directory.
        """
        hub = SearchHub()
        try:
            for raw in paths:
                path = Path(raw)
                if exists_in(path):
                    hub.register(path.resolve().name, open_dir(path))
                else:
                    hub.auto_discover(path)
        except BaseException:
            hub.close()  # do not leak the indexes opened so far
            raise
        store = FileDatasetStore(datasets) if datasets is not None else None
        return cls(hub, store, workspace=workspace)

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

    def suggest(self, name: str, request: QueryRequest) -> Suggestions:
        """Propose queries and documents of index ``name`` for the text being typed.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        return suggest(self._target(name), request)

    def explain(self, name: str, request: QueryRequest, hit: QueryHit) -> SearchExplanation | None:
        """Explain why ``hit`` of ``request`` ranks where it does on index ``name``.

        Raises:
            UnknownIndexError: If no index has that name.
            QueryTooCostlyError: If the query goes beyond the Studio limits.
        """
        return explain_hit(self._target(name), request, hit)

    def evaluate(
        self,
        name: str,
        strategies: Mapping[str, QueryRequest],
        queries: Mapping[str, str],
        qrels: Mapping[str, Mapping[str, float]],
        k: int = 10,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, EvaluationReport]:
        """Measure each strategy on ``queries`` against ``qrels``.

        Each strategy is its request with the text replaced by the query, at
        offset 0 and ``max(k, limit)`` hits; document ids are ``QueryHit.doc_id``.

        Args:
            name: Index name.
            strategies: Strategy name -> request (its text is ignored).
            queries: Query id -> query text.
            qrels: Query id -> doc id -> grade.
            k: Cutoff of every metric, at most :data:`MAX_LIMIT`.
            progress: Called as ``progress(done, total)`` over all strategies.

        Returns:
            Strategy name -> report, in ``strategies`` order.

        Raises:
            UnknownIndexError: If no index has that name.
            QueryTooCostlyError: If a query goes beyond the Studio limits.
            ValueError: If ``k`` is outside ``1..MAX_LIMIT`` or a mode is not available.
        """
        if not 1 <= k <= MAX_LIMIT:
            raise ValueError(f"k must be between 1 and {MAX_LIMIT}")
        self._target(name)
        total = len(queries) * len(strategies)
        reports: dict[str, EvaluationReport] = {}
        for position, (label, request) in enumerate(strategies.items()):
            base = position * len(queries)
            sized = replace(request, offset=0, limit=min(max(k, request.limit), MAX_LIMIT))

            def search(text: str, sized: QueryRequest = sized) -> list[str]:
                page = self.query(name, replace(sized, text=text))
                return [hit.doc_id for hit in page.hits]

            def step(done: int, _total: int, base: int = base) -> None:
                if progress is not None:
                    progress(base + done, total)

            reports[label] = evaluate_search(search, queries, qrels, k=k, progress=step)
        return reports

    def missing_doc_ids(self, name: str, ids: Iterable[str]) -> list[str] | None:
        """Return the ids of ``ids`` that no document of index ``name`` has.

        Looks each id up in the field hits are named after
        (:func:`~whoosh_ng_studio.query.id_field`).

        Returns:
            The missing ids, or ``None`` when the index has no indexed id field.

        Raises:
            UnknownIndexError: If no index has that name.
        """
        index = self._index(name)
        key = id_field(index)
        if key is None or not index.schema[key].indexed:
            return None
        with index.searcher() as searcher:
            return [i for i in ids if searcher.document_number(**{key: i}) is None]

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

    def top_terms(self, name: str, field: str, limit: int = 10) -> list[tuple[str, float]]:
        """Return the most frequent terms of ``field`` in index ``name``.

        Reads the whole term dictionary of the field, so the Studio runs it on
        demand only.

        Raises:
            UnknownIndexError: If no index has that name.
            ValueError: If the index has no indexed field ``field``.
        """
        index = self._index(name)
        if field not in index.schema.names() or not index.schema[field].indexed:
            raise ValueError(f"index {name!r} has no indexed field {field!r}")
        fieldtype = index.schema[field]
        with index.reader() as reader:
            return [
                (str(fieldtype.from_bytes(term)), weight)
                for weight, term in reader.most_frequent_terms(field, number=limit)
            ]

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

    def operations(self) -> Operations:
        """Tell which operations were given to this backend."""
        return Operations(
            sync=self.sync_manager is not None,
            enrichment=self.enrichment_store is not None,
            backups=self.backup_root is not None,
            create=self.workspace is not None,
        )

    def create_dataset(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None = None
    ) -> SyncRun:
        """Create ``dataset``, index its source and open the index.

        Raises:
            OperationUnavailableError: Without a workspace.
            DatasetError: If the dataset is not valid or its name is taken.
            DatasetCreationError: If the indexing failed; nothing is kept.
        """
        if self.workspace is None:
            raise OperationUnavailableError("no workspace was given to the backend")
        if dataset.name in self.hub.names() or self.workspace.datasets.get(dataset.name):
            raise DatasetError(f"le nom « {dataset.name} » est déjà pris")
        index, run = self.workspace.create(dataset, progress)
        self.hub.register(dataset.name, index)
        return run

    def can_change(self, name: str) -> bool:
        """Tell whether dataset ``name`` belongs to the workspace, so can change."""
        workspace = self.workspace
        if workspace is None or self.dataset_store is not workspace.datasets:
            return False
        try:
            return workspace.datasets.get(name) is not None
        except DatasetError:  # not a valid name, or a damaged file
            return False

    def _own(self, name: str) -> Workspace:
        if self.workspace is None or not self.can_change(name):
            raise OperationUnavailableError(f"dataset {name!r} is not in the workspace")
        return self.workspace

    def update_dataset(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None = None
    ) -> SyncRun:
        """Replace the definition of ``dataset`` and index its source again.

        Searches use the current index until the new one is complete.

        Raises:
            OperationUnavailableError: If the dataset is not in the workspace.
            DatasetError: If it is not valid or changed since it was read.
            DatasetCreationError: If the indexing failed; nothing has changed.
            SyncError: If the dataset is being synchronized.
        """

        def switch(index: Index) -> None:
            self.hub.register(dataset.name, index, replace=True)

        return self._own(dataset.name).update(dataset, progress, switch=switch)

    def delete_dataset(self, name: str) -> None:
        """Delete dataset ``name``, its index, its history and its uploaded file.

        Its backups are kept, and so is a file that was read in place.

        Raises:
            OperationUnavailableError: If the dataset is not in the workspace.
            SyncError: If the dataset is being synchronized.
        """
        self._own(name).delete(name)
        if name in self.hub.names():
            self.hub.unregister(name)

    def _sync(self) -> SyncManager:
        if self.sync_manager is None:
            raise OperationUnavailableError("no SyncManager was given to the backend")
        return self.sync_manager

    def sync_history(self, dataset: str, limit: int = 20) -> list[SyncRun]:
        """Return the latest sync runs of ``dataset``, newest first.

        Raises:
            OperationUnavailableError: Without a ``SyncManager``.
            UnknownDatasetError: If no dataset has that name.
        """
        manager = self._sync()
        return manager.history(self.dataset(dataset).name, limit)

    def sync(self, dataset: str, mode: str = "incremental") -> SyncRun:
        """Synchronize ``dataset`` once (``incremental`` or ``full``).

        A source or index failure is recorded in the run, not raised.

        Raises:
            OperationUnavailableError: Without a ``SyncManager``.
            UnknownDatasetError: If no dataset has that name.
            SyncError: If the dataset is already being synchronized.
        """
        manager = self._sync()
        return manager.run(self.dataset(dataset).name, mode)

    def _enrichment(self) -> SqliteEnrichmentStore:
        if self.enrichment_store is None:
            raise OperationUnavailableError("no enrichment store was given to the backend")
        return self.enrichment_store

    def enrichment_status(self) -> list[QueueStatus]:
        """Return the state of every enrichment queue.

        Raises:
            OperationUnavailableError: Without an enrichment store.
        """
        return self._enrichment().status()

    def set_enrichment_paused(self, index_id: str, kind: str, paused: bool) -> None:
        """Pause or resume the enrichment queue ``index_id`` / ``kind``.

        Raises:
            OperationUnavailableError: Without an enrichment store.
        """
        store = self._enrichment()
        (store.pause if paused else store.resume)(index_id, kind)

    def _destination(self, name: str) -> LocalDestination:
        if self.backup_root is None:
            raise OperationUnavailableError("no backup directory was given to the backend")
        self._target(name)  # unknown names stop here, before any path is built
        root = self.backup_root.resolve()
        path = (root / name).resolve()
        if path == root or root not in path.parents:
            raise OperationUnavailableError(f"unsafe index name for a backup path: {name!r}")
        return LocalDestination(path)

    def backups(self, name: str) -> list[BackupManifest]:
        """Return the backups of index ``name``, oldest first.

        Raises:
            OperationUnavailableError: Without a backup directory.
            UnknownIndexError: If no index has that name.
        """
        return list_backups(self._destination(name))

    def backup(self, name: str) -> BackupManifest:
        """Back up index ``name`` (with its application state for a ``SearchApplication``).

        Raises:
            OperationUnavailableError: Without a backup directory.
            UnknownIndexError: If no index has that name.
            BackupError: On any backup failure.
        """
        destination = self._destination(name)
        target = self._target(name)
        if isinstance(target, Index):
            return backup_index(target, destination)
        return target.backup(destination)

    def verify_backup(self, name: str, backup_id: str) -> BackupManifest:
        """Check backup ``backup_id`` of index ``name`` end to end, without restoring it.

        Raises:
            OperationUnavailableError: Without a backup directory.
            UnknownIndexError: If no index has that name.
            BackupError: If the backup is missing or damaged.
        """
        return verify_backup(self._destination(name), backup_id)

    def close(self) -> None:
        """Close the searchers kept by the hub."""
        self.hub.close()
