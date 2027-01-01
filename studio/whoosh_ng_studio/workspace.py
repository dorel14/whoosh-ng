"""Workspace of Search Studio: the directory where it creates datasets and indexes.

Everything goes through the engine: the connector registry finds who reads a
file, ``whoosh_modern.discovery`` describes its fields, a ``Dataset`` keeps the
mapping and a ``SyncManager`` fills the index. This module only decides where
things are stored::

    workspace/
      datasets/      one JSON definition per dataset
      indexes/NAME/  the index of dataset NAME, one directory per version
      files/         uploaded files, one directory each
      jobs/  checkpoints/  state of the synchronizations
"""

from __future__ import annotations

import codecs
import contextlib
import re
import shutil
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from whoosh.index import Index, create_in, exists_in, open_dir
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.contract import close_source
from whoosh_modern.data_sources.errors import NoUsableKeyError
from whoosh_modern.data_sources.registry import ConnectorInfo, get_registry
from whoosh_modern.data_sources.rest import RESTProbe
from whoosh_modern.data_sources.sql_table import source_tables
from whoosh_modern.datasets import (
    Dataset,
    DatasetError,
    FieldMapping,
    FileDatasetStore,
    MappingSpec,
    SourceRef,
)
from whoosh_modern.datasets.mapping import composed_id
from whoosh_modern.discovery import SchemaReport, analyze
from whoosh_modern.sync import FileJobStore, RunStatus, SyncCounters, SyncManager, SyncRun
from whoosh_ng_studio.evaluate import resolve_eval_path

__all__ = [
    "DatasetCreationError",
    "SourcePreview",
    "Workspace",
    "detect_encoding",
    "keep_choices",
    "set_role",
]

#: Rows read to describe the fields of a source.
SAMPLE_ROWS = 1000
_TABLE = "sql_table"
_API = "rest"
#: Longest time one page of a table may take to read.
_STATEMENT_TIMEOUT_MS = 60_000
#: Settings given to a connector that declares them, so that common files read well.
_READING = {
    "delimiter": "auto",
    "decimal_separator": "auto",
    "infer_types": True,
    "null_values": [""],
    "on_bad_value": "keep",
    "type_tolerance": 0.1,
    "discovery_sample_size": 1000,
}
#: Conversion of each role: a value that does not fit is then left out, and counted.
_CONVERT = {
    "numeric": "float",
    "date": "datetime",
    "boolean": "bool",
    "text": "str",
    "keyword": "str",
}


class DatasetCreationError(RuntimeError):
    """The indexing of a new or changed dataset failed: nothing of it was kept."""


@dataclass(frozen=True)
class SourcePreview:
    """What a source holds, before any dataset uses it.

    Attributes:
        source_ref: The connector and the options that read it.
        report: The fields, described from a sample.
        rows: The rows of the sample.
        mapping: A first proposal: one entry per field of ``report``.
    """

    source_ref: SourceRef
    report: SchemaReport
    rows: list[dict[str, Any]]
    mapping: MappingSpec


def detect_encoding(path: Path) -> str:
    """Return the encoding of a text file: its BOM, else UTF-8, else Windows-1252."""
    with path.open("rb") as file:
        chunk = file.read(1 << 20)
        if chunk.startswith(codecs.BOM_UTF8):
            return "utf-8-sig"
        if chunk.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return "utf-16"
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while chunk:
                decoder.decode(chunk)
                chunk = file.read(1 << 20)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    return "utf-8"


def set_role(mapping: FieldMapping, role: str, kind: str) -> FieldMapping:
    """Return ``mapping`` with another role, and the conversion that it needs.

    Args:
        mapping: The mapping to change.
        role: One of ``whoosh_modern.datasets.mapping.ROLES``.
        kind: Type of the field in the report (``FieldReport.normalized_type``).
    """
    options: dict[str, Any] = {}
    if role == "id":
        options = {"unique": True}
    elif role == "keyword":
        options = {"commas": True, "lowercase": False}  # a facet shows the value as written
    elif role == "numeric":
        options = {"numtype": "int" if kind == "int" else "float", "sortable": True}
    elif role == "date":
        options = {"sortable": True}
    convert = "int" if role == "numeric" and kind == "int" else _CONVERT.get(role)
    return replace(
        mapping,
        role=role,
        convert=convert,
        options=options,
        required=role == "id",
        analyzer=mapping.analyzer if role == "text" else None,
    )


def _field_name(name: str, taken: set[str]) -> str:
    """Return a valid, unused index field name close to ``name``."""
    base = re.sub(r"\W+", "_", name).strip("_") or "field"
    found, number = base, 2
    while found in taken:
        found, number = f"{base}_{number}", number + 1
    taken.add(found)
    return found


def keep_choices(proposed: MappingSpec, kept: MappingSpec) -> MappingSpec:
    """Return ``proposed`` with the choices of ``kept`` for the source fields they share.

    Args:
        proposed: The mapping proposed for a source, maybe a newer one.
        kept: The mapping of a dataset.
    """
    found = {field.source for field in proposed.fields if not field.parts}
    known = {f.source: f for f in kept.fields if not f.parts or found.issuperset(f.parts)}
    composed = [f for f in known.values() if f.parts]
    taken = {f.target for f in known.values() if f.parts or f.source in found}
    has_id = any(f.role == "id" for f in known.values() if f.parts or f.source in found)
    fields = []
    for field in proposed.fields:
        if field.parts and has_id:
            continue
        old = known.get(field.source)
        if old is None:
            if field.role == "id" and has_id:
                field = set_role(field, "keyword", "string")
            field = replace(field, target=_field_name(field.target, taken))
        elif old.options.get("numtype") == "int" and field.options.get("numtype") == "float":
            # The file now holds decimals: an integer field would lose them.
            old = replace(old, convert="float", options={**old.options, "numtype": "float"})
        fields.append(old or field)
    return MappingSpec((*fields, *(f for f in composed if f not in fields)))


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
        self._connector(name)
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

    @staticmethod
    def _connector(name: str) -> ConnectorInfo:
        info = get_registry().for_file(name)
        if info is None:
            known = sorted(s for i in Workspace.file_connectors() for s in i.suffixes)
            raise ValueError(f"type de fichier inconnu : {name} (acceptés : {', '.join(known)})")
        return info

    # -- sources -------------------------------------------------------------------

    def source_ref(self, path: Path, **settings: Any) -> SourceRef:
        """Return the reference that reads ``path``, with settings that suit most files.

        Args:
            path: The file.
            **settings: Options of the connector that replace the usual ones
                (``delimiter``, ``encoding``, ``date_format``...). ``None`` and
                options the connector does not declare are left out.

        Raises:
            ValueError: If no connector reads such a file.
        """
        info = self._connector(path.name)
        declared = {param.name for param in info.params}
        options = {**_READING, "encoding": None, **settings}
        if "encoding" in declared and options["encoding"] is None:
            options["encoding"] = detect_encoding(path)
        kept = {k: v for k, v in options.items() if k in declared and v is not None}
        return SourceRef(info.id, {"path": str(path), **kept})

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
        options = {
            "connection": self.connections[connection],
            "table": table,
            "schema": schema,
            "statement_timeout_ms": _STATEMENT_TIMEOUT_MS,
        }
        return SourceRef(_TABLE, {k: v for k, v in options.items() if v is not None})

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
        asked, mark, query = path.strip().partition("?")
        segments = unquote(unquote(asked)).split("/")
        if (
            ".." in segments
            or any(c in unquote(unquote(path)) for c in "\\#\r\n\t")
            or "://" in asked
            or asked.startswith("//")
        ):
            raise ValueError("donnez un chemin sous l'adresse de l'API, comme « produits?actif=1 »")
        asked = quote(asked.lstrip("/"), safe="/%:@!$&'()*+,;=-._~")
        url = known["url"].rstrip("/") + (f"/{asked}" if asked else "")
        query = quote(query, safe="/%:@!$&'()*+,;=-._~?[]")
        options = {**known, **settings, "url": f"{url}{mark}{query}", "flatten": True}
        return SourceRef(_API, {k: v for k, v in options.items() if v is not None})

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
        # A few wrong values must not turn a column of numbers into text: describe the
        # fields without the rows that hold them (the indexing keeps these rows).
        strict = {k: v for k, v in ref.options.items() if k != "on_bad_value"}
        source = self.sync.open_source(replace(ref, options=strict))
        try:
            read = getattr(source, "sample", None)
            found = read(SAMPLE_ROWS) if callable(read) else source.iter_documents()
            rows = [dict(row) for row in islice(found, SAMPLE_ROWS)]
            # Only a table knows more than its rows: read any other source once.
            report = analyze(source if hasattr(source, "table_info") else rows, SAMPLE_ROWS)
        finally:
            close_source(source)
        if not rows:
            raise ValueError("aucune ligne de données")
        taken: set[str] = set()
        key = report.key_candidates[0] if report.key_candidates else ()
        fields = [
            replace(
                set_role(field, field.role, report.field(field.source).normalized_type),
                target=_field_name(field.source, taken),
            )
            for field in MappingSpec.from_report(report, key if len(key) == 1 else ()).fields
        ]
        if len(key) > 1:
            fields.append(composed_id(key, taken))
        return SourcePreview(ref, report, rows, MappingSpec(tuple(fields)))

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
