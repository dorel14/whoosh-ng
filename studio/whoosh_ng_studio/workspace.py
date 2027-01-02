"""Workspace of Search Studio: the directory where it creates datasets and indexes.

Everything goes through the engine: the connector registry finds who reads a
file, ``whoosh_modern.discovery`` describes its fields, a ``Dataset`` keeps the
mapping and a ``SyncManager`` fills the index. This module only decides where
things are stored::

    workspace/
      datasets/      one JSON definition per dataset
      indexes/NAME/  the index of dataset NAME, one directory per version
      files/         uploaded files, one directory each
      codes/         descriptions of the codes of the company, one JSON file each
      jobs/  checkpoints/  state of the synchronizations
"""

from __future__ import annotations

import contextlib
import re
import shutil
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from whoosh.index import Index, create_in, exists_in, open_dir
from whoosh_modern.analysis.structured import DefinitionStore
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.contract import close_source
from whoosh_modern.data_sources.errors import NoUsableKeyError
from whoosh_modern.data_sources.registry import ConnectorInfo, get_registry
from whoosh_modern.data_sources.rest import RESTProbe
from whoosh_modern.data_sources.sql_table import source_tables
from whoosh_modern.datasets import (
    Dataset,
    DatasetError,
    FileDatasetStore,
    SourceRef,
)
from whoosh_modern.datasets.propose import (
    EmptySourceError,
    SourcePreview,
    api_ref,
    file_ref,
    preview_source,
    table_ref,
)
from whoosh_modern.sync import FileJobStore, RunStatus, SyncCounters, SyncManager, SyncRun
from whoosh_ng_studio.evaluate import resolve_eval_path

__all__ = [
    "DatasetCreationError",
    "Workspace",
]

_TABLE = "sql_table"
_API = "rest"


class DatasetCreationError(RuntimeError):
    """The indexing of a new or changed dataset failed: nothing of it was kept."""


class Workspace:
    """Create datasets from files, tables or web APIs, change, delete and index them.

    Args:
        directory: Where everything is stored; created if needed.
        source_roots: Directories whose files may be indexed in place; with
            none, only uploaded files are.
        connections: Databases whose tables may be indexed, by name: a
            SQLAlchemy URL without any password in clear (``env:ERP_URL``,
            ``postgresql://app:${env:DB_PASSWORD}@db/shop``). Users choose
            among these names; they never type a URL or a query.
        apis: Web APIs whose documents may be indexed, by name: the base
            ``url``, and ``auth`` as for the ``rest`` connector, with
            references only (``{"type": "bearer", "token": "env:TOKEN"}``).
            Users type a path under this URL; they never choose the server.
        max_upload: Largest file accepted from the browser, in bytes.
    """

    def __init__(
        self,
        directory: str | Path,
        *,
        source_roots: Iterable[str | Path] = (),
        connections: Mapping[str, str] | None = None,
        apis: Mapping[str, Mapping[str, Any]] | None = None,
        max_upload: int = 500 * 1024 * 1024,
    ) -> None:
        self.connections = dict(connections or {})
        for url in self.connections.values():
            SourceRef(_TABLE, {"connection": url})  # refuse a password now, not at the first use
        self.apis = {name: dict(api) for name, api in (apis or {}).items()}
        for api in self.apis.values():
            SourceRef(_API, api)
            if urlsplit(api["url"]).scheme not in ("http", "https"):
                raise ValueError("the URL of an API must start with http:// or https://")
        self.directory = Path(directory).resolve()
        self.source_roots = tuple(Path(root) for root in source_roots)
        self.max_upload = max_upload
        self.codes = DefinitionStore(self.directory / "codes")
        self.codes.load()  # before the datasets, whose fields name them
        self.datasets = FileDatasetStore(self.directory / "datasets")
        self._open: dict[Path, Index] = {}
        self.sync = SyncManager(
            self.datasets,
            self._index,
            FileJobStore(self.directory / "jobs"),
            FileCheckpointStore(self.directory / "checkpoints"),
        )

    def _index_dir(self, dataset: Dataset) -> Path:
        """Return where the index of this very version of ``dataset`` is.

        A change builds its index next to the current one: the definition saved
        afterwards is what switches from one to the other. The creation date
        keeps a dataset apart from a deleted one of the same name, whose files
        may still be open (Windows then refuses to delete them).
        """
        build = f"{dataset.version}-{re.sub(r'[^0-9]', '', dataset.created)}"
        return self.directory / "indexes" / dataset.name / build  # the name is a checked slug

    def _index(self, dataset: Dataset) -> Index:
        """Return the index of ``dataset``, created on first use."""
        path = self._index_dir(dataset)
        if path not in self._open:
            if exists_in(path):
                self._open[path] = open_dir(path)
            else:
                path.mkdir(parents=True, exist_ok=True)
                self._open[path] = create_in(path, dataset.build_schema())
        return self._open[path]

    def indexes(self) -> Iterator[tuple[str, Index]]:
        """Yield the name and the index of each dataset already indexed."""
        for dataset in self.datasets.list():
            if exists_in(self._index_dir(dataset)):
                yield dataset.name, self._index(dataset)

    def code_users(self, name: str) -> list[str]:
        """Return the datasets that have a field read as the code ``name``."""
        return [
            dataset.name
            for dataset in self.datasets.list()
            if any(field.analyzer == name for field in dataset.mapping.fields)
        ]

    # -- files ---------------------------------------------------------------------

    @staticmethod
    def file_connectors() -> list[ConnectorInfo]:
        """Return the connectors that read a file."""
        return [info for info in get_registry().connectors() if info.suffixes]

    def upload_path(self, filename: str) -> Path:
        """Return where to save an uploaded file: a new directory of the workspace.

        Only the last part of ``filename`` is used, without special characters.

        Raises:
            ValueError: If no connector reads such a file.
        """
        name = re.sub(r"[^\w.\-]+", "_", re.split(r"[\\/]", filename)[-1]).lstrip(".")
        self._check_type(name)
        return self.directory / "files" / uuid.uuid4().hex[:12] / name

    def server_path(self, raw: str) -> Path:
        """Return the file ``raw`` names, if it lies inside one of ``source_roots``.

        Raises:
            ValueError: If it does not, or is not a file.
        """
        return resolve_eval_path(raw, self.source_roots)

    def uploaded(self, path: Path) -> bool:
        """Tell whether ``path`` was uploaded, and so belongs to this workspace."""
        return path.parent.parent == self.directory / "files"

    def discard(self, path: Path) -> None:
        """Delete an uploaded file that no dataset uses; any other file is left alone."""
        used = {d.source_ref.options.get("path") for d in self.datasets.list()}
        if self.uploaded(path) and str(path) not in used:
            shutil.rmtree(path.parent, ignore_errors=True)

    # -- sources -------------------------------------------------------------------

    @staticmethod
    def _check_type(name: str) -> None:
        if get_registry().for_file(name) is None:
            known = sorted(s for i in Workspace.file_connectors() for s in i.suffixes)
            raise ValueError(f"type de fichier inconnu : {name} (acceptés : {', '.join(known)})")

    def source_ref(self, path: Path, **settings: Any) -> SourceRef:
        """Return the reference that reads ``path`` (see ``file_ref`` of the engine).

        Raises:
            ValueError: If no connector reads such a file.
        """
        self._check_type(path.name)
        return file_ref(path, **settings)

    def tables(self, connection: str) -> list[tuple[str | None, str]]:
        """List the ``(schema, table)`` pairs of ``connection``, by its name.

        Raises:
            KeyError: If no connection has that name.
            DataSourceError: If the database cannot be read.
        """
        return list(source_tables(self.connections[connection]))

    def table_ref(self, connection: str, table: str, schema: str | None = None) -> SourceRef:
        """Return the reference that reads a table of ``connection``, by its name.

        Raises:
            KeyError: If no connection has that name.
        """
        return table_ref(self.connections[connection], table, schema)

    def api_ref(self, api: str, path: str, **settings: Any) -> SourceRef:
        """Return the reference that reads ``path`` of ``api``, by its name.

        Args:
            api: Name of the API.
            path: Path under the URL of the API, with its query string if any.
            **settings: Options of the ``rest`` connector (``pagination``,
                ``document_path``...); ``None`` is left out.

        Raises:
            KeyError: If no API has that name.
            ValueError: If ``path`` leaves the URL of the API.
        """
        known = self.apis[api]
        try:
            return api_ref(known, path, **settings)
        except DatasetError:
            raise
        except ValueError:
            raise ValueError(
                "donnez un chemin sous l'adresse de l'API, comme « produits?actif=1 »"
            ) from None

    def probe(self, ref: SourceRef) -> RESTProbe:
        """Look at the first response of an API.

        Raises:
            DataSourceError: If the request fails.
        """
        source = self.sync.open_source(ref)
        try:
            return source.probe()  # type: ignore[no-any-return]
        finally:
            close_source(source)

    def preview(self, ref: SourceRef) -> SourcePreview:
        """Read a sample of ``ref`` and propose a mapping.

        Raises:
            ValueError: If the source holds no row.
            Exception: Whatever the connector raises on an unreadable source.
        """
        try:
            return preview_source(ref)
        except EmptySourceError:
            raise ValueError("aucune ligne de données") from None

    # -- creation ------------------------------------------------------------------

    def create(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None = None
    ) -> tuple[Index, SyncRun]:
        """Save ``dataset`` and index its source.

        Args:
            dataset: A new dataset, whose ``validate()`` finds no issue.
            progress: Called with the counters after each batch of rows.

        Returns:
            The index and the run, which may hold rejected rows.

        Raises:
            DatasetError: If the dataset is not valid or its name is taken.
            DatasetCreationError: If the source or the index failed, or if
                every row was rejected. Nothing is kept then.
        """
        dataset.build_schema()  # refuse a bad mapping before writing anything
        saved = self.datasets.save(replace(dataset, version=0))
        try:
            return self._fill(saved, progress)
        except BaseException:
            self.delete(saved.name)
            raise

    def _fill(
        self, dataset: Dataset, progress: Callable[[SyncCounters], None] | None
    ) -> tuple[Index, SyncRun]:
        """Index the whole source of ``dataset`` into a new index.

        Raises:
            DatasetCreationError: If the source or the index failed, or if
                every row was rejected.
        """
        run = self.sync.run(dataset, "full", progress=progress)
        if run.status is RunStatus.FAILED or not run.counters.created:
            reason = "; ".join(run.error_samples[:3]) or "aucune ligne indexée"
            if reason.startswith(NoUsableKeyError.__name__):
                reason = (
                    "l'identifiant choisi ne convient pas à toute la table : des lignes ont "
                    "la même valeur, ou une valeur vide. Ajoutez ou changez une colonne."
                )
            raise DatasetCreationError(reason)
        return self._index(dataset), run

    # -- changes -------------------------------------------------------------------

    def update(
        self,
        dataset: Dataset,
        progress: Callable[[SyncCounters], None] | None = None,
        *,
        switch: Callable[[Index], None] | None = None,
    ) -> SyncRun:
        """Replace the stored definition of ``dataset`` and index its source again.

        The current index answers until the new one is complete, then goes
        away, with the uploaded file that the dataset no longer reads.

        Args:
            dataset: The changed dataset, carrying the version that was read.
            progress: Called with the counters after each batch of rows.
            switch: Called with the new index before the old one is deleted.

        Returns:
            The run, which may hold rejected rows.

        Raises:
            DatasetError: If the dataset is not valid, unknown, or changed
                since it was read.
            DatasetCreationError: If the indexing failed. The dataset and its
                index are then as before.
            SyncError: If the dataset is being synchronized.
        """
        dataset.build_schema()
        current = self.datasets.get(dataset.name)
        if current is None:
            raise DatasetError(f"le dataset « {dataset.name} » n'existe plus")
        if current.version != dataset.version:
            raise DatasetError("le dataset a changé entre-temps : rechargez la page")
        new = replace(dataset, version=current.version + 1, created=current.created)
        self._drop(self._index_dir(new))  # left by a change that was interrupted
        try:
            index, run = self._fill(new, progress)
            self.datasets.save(replace(new, version=current.version))
        except BaseException:
            self._drop(self._index_dir(new))
            raise
        if switch is not None:
            switch(index)
        self._drop(self._index_dir(current))
        self._discard_source(current)
        return run

    def delete(self, name: str) -> None:
        """Delete dataset ``name``, its index, its history and its uploaded file.

        A file of ``source_roots`` is left alone.

        Raises:
            SyncError: If the dataset is being synchronized.
        """
        found = self.datasets.get(name)
        self.sync.delete_dataset(name)
        if found is not None:
            self._drop(self._index_dir(found))
            self._discard_source(found)

    def _discard_source(self, dataset: Dataset) -> None:
        path = dataset.source_ref.options.get("path")
        if path:
            self.discard(Path(path))

    def _drop(self, path: Path) -> None:
        """Delete one index, and the directory of its dataset once empty."""
        index = self._open.pop(path, None)
        if index is not None:
            index.close()
        shutil.rmtree(path, ignore_errors=True)
        with contextlib.suppress(OSError):  # it holds another version
            path.parent.rmdir()
