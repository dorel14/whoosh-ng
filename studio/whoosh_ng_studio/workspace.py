"""Workspace of Search Studio: the directory where it creates datasets and indexes.

Everything goes through the engine: the connector registry finds who reads a
file, ``whoosh_modern.discovery`` describes its fields, a ``Dataset`` keeps the
mapping and a ``SyncManager`` fills the index. This module only decides where
things are stored::

    workspace/
      datasets/      one JSON definition per dataset
      indexes/NAME/  the index of dataset NAME
      files/         uploaded files, one directory each
      jobs/  checkpoints/  state of the synchronizations
"""

from __future__ import annotations

import codecs
import re
import shutil
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Any

from whoosh.index import Index, create_in, exists_in, open_dir
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.contract import close_source
from whoosh_modern.data_sources.registry import ConnectorInfo, get_registry
from whoosh_modern.datasets import (
    Dataset,
    FieldMapping,
    FileDatasetStore,
    MappingSpec,
    SourceRef,
)
from whoosh_modern.discovery import SchemaReport, analyze
from whoosh_modern.sync import FileJobStore, RunStatus, SyncCounters, SyncManager, SyncRun
from whoosh_ng_studio.evaluate import resolve_eval_path

__all__ = ["DatasetCreationError", "SourcePreview", "Workspace", "detect_encoding", "set_role"]

#: Rows read to describe the fields of a source.
SAMPLE_ROWS = 1000
#: Rows shown as a preview.
PREVIEW_ROWS = 5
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
    """The first indexing failed: nothing was kept, the dataset can be created again."""


@dataclass(frozen=True)
class SourcePreview:
    """What a source holds, before any dataset uses it.

    Attributes:
        source_ref: The connector and the options that read it.
        report: The fields, described from a sample.
        rows: The first rows.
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


class Workspace:
    """Create datasets from files, and keep their indexes.

    Args:
        directory: Where everything is stored; created if needed.
        source_roots: Directories whose files may be indexed in place; with
            none, only uploaded files are.
        max_upload: Largest file accepted from the browser, in bytes.
    """

    def __init__(
        self,
        directory: str | Path,
        *,
        source_roots: Iterable[str | Path] = (),
        max_upload: int = 500 * 1024 * 1024,
    ) -> None:
        self.directory = Path(directory).resolve()
        self.source_roots = tuple(Path(root) for root in source_roots)
        self.max_upload = max_upload
        self.datasets = FileDatasetStore(self.directory / "datasets")
        self._open: dict[str, Index] = {}
        self.sync = SyncManager(
            self.datasets,
            self._index,
            FileJobStore(self.directory / "jobs"),
            FileCheckpointStore(self.directory / "checkpoints"),
        )

    def _index_dir(self, name: str) -> Path:
        return self.directory / "indexes" / name  # a dataset name is a checked slug

    def _index(self, dataset: Dataset) -> Index:
        """Return the index of ``dataset``, created on first use."""
        if dataset.name not in self._open:
            path = self._index_dir(dataset.name)
            if exists_in(path):
                self._open[dataset.name] = open_dir(path)
            else:
                path.mkdir(parents=True, exist_ok=True)
                self._open[dataset.name] = create_in(path, dataset.build_schema())
        return self._open[dataset.name]

    def indexes(self) -> Iterator[tuple[str, Index]]:
        """Yield the name and the index of each dataset already indexed."""
        for dataset in self.datasets.list():
            if exists_in(self._index_dir(dataset.name)):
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

    def discard(self, path: Path) -> None:
        """Delete an uploaded file that no dataset uses; any other file is left alone."""
        folder = path.parent
        used = {d.source_ref.options.get("path") for d in self.datasets.list()}
        if folder.parent == self.directory / "files" and str(path) not in used:
            shutil.rmtree(folder, ignore_errors=True)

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
            report = analyze(source, SAMPLE_ROWS)
            rows = list(islice(source.iter_documents(), PREVIEW_ROWS))
        finally:
            close_source(source)
        if not rows:
            raise ValueError("aucune ligne de données")
        taken: set[str] = set()
        fields = [
            replace(
                set_role(field, field.role, report.field(field.source).normalized_type),
                target=_field_name(field.source, taken),
            )
            for field in MappingSpec.from_report(report).fields
        ]
        return SourcePreview(ref, report, [dict(row) for row in rows], MappingSpec(tuple(fields)))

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
            run = self.sync.run(saved, "full", progress=progress)
            if run.status is RunStatus.FAILED or not run.counters.created:
                reason = "; ".join(run.error_samples[:3]) or "aucune ligne indexée"
                raise DatasetCreationError(reason)
            return self._index(saved), run
        except BaseException:
            self._forget(saved.name)
            raise

    def _forget(self, name: str) -> None:
        """Undo a creation that failed."""
        index = self._open.pop(name, None)
        if index is not None:
            index.close()
        shutil.rmtree(self._index_dir(name), ignore_errors=True)
        self.datasets.delete(name)
