"""From a file, a table or an API to a dataset, without any setting.

Connectors are strict by default. Real files are not: this module holds the
settings that read most of them (separator, encoding, decimal comma, a few
wrong values), describes the fields from a sample and proposes a mapping with
an identifier. Nothing is indexed, and everything proposed can be changed::

    from whoosh_modern.datasets.propose import file_ref, propose_dataset

    dataset = propose_dataset("stock", file_ref("stock.csv"))
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import islice
from typing import Any
from urllib.parse import quote, unquote

from whoosh_modern.data_sources.contract import close_source
from whoosh_modern.data_sources.registry import ConnectorRegistry, get_registry
from whoosh_modern.datasets.dataset import Dataset, DatasetError, SourceRef
from whoosh_modern.datasets.mapping import FieldMapping, MappingSpec, composed_id, is_identifier
from whoosh_modern.discovery import SchemaReport, analyze

__all__ = [
    "SAMPLE_ROWS",
    "EmptySourceError",
    "SourcePreview",
    "api_ref",
    "file_ref",
    "keep_choices",
    "preview_source",
    "propose_dataset",
    "set_role",
    "table_ref",
]

#: Rows read to describe the fields of a source.
SAMPLE_ROWS = 1000
#: Longest time one page of a table may take to read.
STATEMENT_TIMEOUT_MS = 60_000
#: Settings given to a connector that declares them, so that common files read well.
_READING = {
    "delimiter": "auto",
    "encoding": "auto",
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


class EmptySourceError(ValueError):
    """The source can be read, and holds no row."""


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


def file_ref(
    path: str | os.PathLike[str], *, registry: ConnectorRegistry | None = None, **settings: Any
) -> SourceRef:
    """Return the reference that reads a file, with settings that suit most files.

    Args:
        path: The file; its name tells the connector.
        registry: Connector registry; the default one if omitted.
        **settings: Options of the connector that replace the usual ones
            (``delimiter``, ``encoding``, ``date_format``...). ``None`` keeps
            the usual one; options the connector does not declare are left out.

    Raises:
        ValueError: If no connector reads such a file.
    """
    name = os.path.basename(os.fspath(path))
    info = (registry or get_registry()).for_file(name)
    if info is None:
        raise ValueError(f"no connector reads the file {name!r}")
    declared = {param.name for param in info.params}
    options = {**_READING, **{k: v for k, v in settings.items() if v is not None}}
    return SourceRef(
        info.id, {"path": os.fspath(path), **{k: v for k, v in options.items() if k in declared}}
    )


def table_ref(connection: str, table: str, schema: str | None = None, **settings: Any) -> SourceRef:
    """Return the reference that reads a database table, one minute at most per page.

    Args:
        connection: SQLAlchemy URL, without any password in clear.
        table: Table name.
        schema: Schema, if it is not the default one.
        **settings: Other options of the ``sql_table`` connector.

    Raises:
        DatasetError: If ``connection`` holds a password in clear.
    """
    options = {
        "connection": connection,
        "table": table,
        "schema": schema,
        "statement_timeout_ms": STATEMENT_TIMEOUT_MS,
        **settings,
    }
    return SourceRef("sql_table", {k: v for k, v in options.items() if v is not None})


def api_ref(api: Mapping[str, Any], path: str = "", **settings: Any) -> SourceRef:
    """Return the reference that reads ``path`` under the URL of an API.

    Nested objects become fields of their own, unless ``flatten=False``.

    Args:
        api: Options of the ``rest`` connector shared by every path: ``url``,
            and ``auth`` with references only.
        path: Path under this URL, with its query string if any. It cannot
            leave the URL, so it may come from a user.
        **settings: Options for this path (``pagination``,
            ``document_path``...); ``None`` is left out.

    Raises:
        ValueError: If ``path`` leaves the URL of the API.
        DatasetError: If a key is given in clear.
    """
    asked, mark, query = path.strip().partition("?")
    segments = unquote(unquote(asked)).split("/")
    if (
        ".." in segments
        or any(c in unquote(unquote(path)) for c in "\\#\r\n\t")
        or "://" in asked
        or asked.startswith("//")
    ):
        raise ValueError(f"path {path[:80]!r} must stay under the URL of the API")
    asked = quote(asked.lstrip("/"), safe="/%:@!$&'()*+,;=-._~")
    url = api["url"].rstrip("/") + (f"/{asked}" if asked else "")
    query = quote(query, safe="/%:@!$&'()*+,;=-._~?[]")
    options = {"flatten": True, **api, **settings, "url": f"{url}{mark}{query}"}
    return SourceRef("rest", {k: v for k, v in options.items() if v is not None})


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
        analyzer=None if role != "text" or is_identifier(mapping.analyzer) else mapping.analyzer,
        analyzer_options={},
        component="",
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
    known = {f.source: f for f in kept.fields if not f.parts and not f.component}
    known |= {f.source: f for f in kept.fields if f.parts and found.issuperset(f.parts)}
    composed = [f for f in known.values() if f.parts]
    facets = [f for f in kept.fields if f.component and f.source in found]
    taken = {f.target for f in known.values() if f.parts or f.source in found}
    taken |= {f.target for f in facets}
    has_id = any(f.role == "id" for f in known.values() if f.parts or f.source in found)
    fields = []
    for field in proposed.fields:
        if field.parts and has_id:
            continue
        if field.component:
            if field.source not in known:
                facets.append(replace(field, target=_field_name(field.target, taken)))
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
    return MappingSpec((*fields, *facets, *(f for f in composed if f not in fields)))


def preview_source(ref: SourceRef, *, registry: ConnectorRegistry | None = None) -> SourcePreview:
    """Read a sample of ``ref``, describe its fields and propose a mapping.

    The sample leaves out the rows that hold a value of the wrong type: one odd
    value must not turn a column of numbers into text. Indexing keeps these
    rows, without that value, so it may read more rows than ``rows`` holds.

    Args:
        ref: The source, for example from :func:`file_ref`.
        registry: Connector registry; the default one if omitted.

    Raises:
        EmptySourceError: If the source holds no row.
        Exception: Whatever the connector raises on an unreadable source.
    """
    from whoosh_modern.sync.manager import open_source  # the sync package imports datasets

    # A few wrong values must not turn a column of numbers into text: describe the
    # fields without the rows that hold them (the indexing keeps these rows).
    strict = {k: v for k, v in ref.options.items() if k != "on_bad_value"}
    source = open_source(replace(ref, options=strict), registry)
    try:
        read = getattr(source, "sample", None)
        found = read(SAMPLE_ROWS) if callable(read) else source.iter_documents()
        rows = [dict(row) for row in islice(found, SAMPLE_ROWS)]
        # Only a table knows more than its rows: read any other source once.
        report = analyze(source if hasattr(source, "table_info") else rows, SAMPLE_ROWS)
    finally:
        close_source(source)
    if not rows:
        raise EmptySourceError("the source holds no row")
    taken: set[str] = set()
    key = report.key_candidates[0] if report.key_candidates else ()
    fields = [
        replace(
            field
            if is_identifier(field.analyzer)
            else set_role(field, field.role, report.field(field.source).normalized_type),
            required=field.role == "id",
            target=_field_name(field.target, taken),
        )
        for field in MappingSpec.from_report(report, key if len(key) == 1 else ()).fields
    ]
    if len(key) > 1:
        fields.append(composed_id(key, taken))
    return SourcePreview(ref, report, rows, MappingSpec(tuple(fields)))


def propose_dataset(
    name: str, ref: SourceRef, *, registry: ConnectorRegistry | None = None
) -> Dataset:
    """Return a dataset ready to index ``ref``, from what a sample shows.

    Look at its ``mapping`` before indexing: roles and identifier are proposals.

    Args:
        name: Name of the dataset.
        ref: The source, for example from :func:`file_ref`.
        registry: Connector registry; the default one if omitted.

    Raises:
        EmptySourceError: If the source holds no row.
        DatasetError: If nothing identifies the rows of the sample, or if
            ``name`` is not valid.
    """
    found = preview_source(ref, registry=registry)
    ids = [field for field in found.mapping.fields if field.role == "id"]
    if not ids:
        raise DatasetError("no group of fields identifies the rows: choose the identifier")
    if ref.connector == "sql_table" and not found.report.declared_keys:
        columns = list(ids[0].parts or (ids[0].source,))
        ref = replace(ref, options={**ref.options, "key_columns": columns})
    return Dataset(name, ref, ids[0].target, found.mapping)
