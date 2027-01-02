"""Schema discovery engine: ``analyze`` documents or a data source.

The engine is connector independent: it reads dictionaries, either from any
iterable or from the ``iter_documents()`` of a data source, and builds a
:class:`~whoosh_modern.discovery.report.SchemaReport` from a bounded sample.
When the source can introspect its schema (``table_info()``, as
:class:`~whoosh_modern.data_sources.sql_table.SQLTableSource` does), the
declared type, nullability and keys are merged in as ``GUARANTEED`` facts.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from itertools import islice
from typing import Any, cast

from whoosh.fields import Schema
from whoosh_modern.analysis.structured.detect import detect_identifier
from whoosh_modern.data_sources.sql_introspection import ColumnInfo, TableInfo
from whoosh_modern.discovery.keys import find_keys
from whoosh_modern.discovery.report import FieldReport, Provenance, SchemaReport
from whoosh_modern.schema_discovery import SchemaDiscovery, schema_fingerprint

__all__ = ["DEFAULT_SAMPLE_SIZE", "analyze"]

DEFAULT_SAMPLE_SIZE = 1000
"""Rows read by default; independent from ``DataSourceConfig.sample_size``."""

MAX_DISTINCT = 10_000
"""Per-field cap on tracked distinct values (bounds memory)."""

MAX_EXAMPLES = 3
MAX_EXAMPLE_LENGTH = 40
_SCHEMA_ROWS = 100  # rows kept to build the suggested Whoosh schema
_LOGICAL_LENGTH = 2000  # of a value kept for this
_LOGICAL_VALUES = 200  # distinct values kept to recognize a type of identifier
_KEY_ROWS = 1000  # rows kept to look for a key of several fields
_TEXT_MEAN_LENGTH = 30  # mean length from which a string is free text

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}(:?\d{2})?)?$"
)

_SQL_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("INT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "MEDIUMINT", "SERIAL", "BIGSERIAL"),
        "int",
    ),
    (("FLOAT", "DOUBLE", "REAL", "DECIMAL", "NUMERIC", "NUMBER", "MONEY"), "float"),
    (("BOOL", "BOOLEAN"), "bool"),
    (("DATE",), "date"),
    (("TIMESTAMP", "DATETIME", "TIMESTAMPTZ"), "datetime"),
    (("CHAR", "VARCHAR", "NVARCHAR", "TEXT", "STRING", "CLOB", "UUID", "NCHAR"), "string"),
    (("JSON", "JSONB"), "json"),
    (("BLOB", "BYTEA", "BINARY", "VARBINARY"), "binary"),
)


#: ``NUMERIC(10)``, ``DECIMAL(10, 0)``, ``NUMBER(10,0)``: whole numbers, often the key of a table.
_WHOLE_RE = re.compile(r"(NUMERIC|DECIMAL|NUMBER)\s*\(\s*\d+\s*(,\s*0\s*)?\)")


def _sql_to_normalized(source_type: str | None) -> str | None:
    """Map a declared SQL type (``VARCHAR(50)``) to a normalized type, if known."""
    if not source_type:
        return None
    if _WHOLE_RE.match(source_type.strip().upper()):
        return "int"
    head = re.split(r"[\s(]", source_type.strip().upper(), maxsplit=1)[0]
    for names, normalized in _SQL_TYPES:
        if head in names:
            return normalized
    return None


def _looks_like_id(name: str) -> bool:
    """Name-only heuristic: ``id`` or a name ending with ``id``."""
    return name.lower().endswith("id")


def _kind(value: Any) -> str:
    """Return the normalized kind of one non-null value."""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, Decimal):
        exponent = value.as_tuple().exponent
        return "int" if isinstance(exponent, int) and exponent >= 0 else "float"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, date):
        return "date"
    if isinstance(value, bytes | bytearray | memoryview):
        return "binary"
    if isinstance(value, Mapping | list | tuple | set | frozenset):
        return "json"
    if isinstance(value, str):
        text = value.strip()
        try:
            if _DATE_RE.match(text):
                date.fromisoformat(text)
                return "date"
            if _DATETIME_RE.match(text):
                datetime.fromisoformat(text.replace("Z", "+00:00"))
                return "datetime"
        except ValueError:
            return "string"
    return "string"


def _example(value: Any) -> str:
    """Render a value as a short, redacted example string."""
    if isinstance(value, bytes | bytearray | memoryview):
        return f"<binary {len(value)} bytes>"
    text = str(value)
    if len(text) > MAX_EXAMPLE_LENGTH:
        return text[: MAX_EXAMPLE_LENGTH - 1] + "\u2026"
    return text


@dataclass
class _Stats:
    """Running statistics of one field over the sample."""

    kinds: set[str] = field(default_factory=set)
    nulls: int = 0
    distinct: set[int] = field(default_factory=set)
    bounded: bool = False
    examples: list[str] = field(default_factory=list)
    text_chars: int = 0
    text_count: int = 0
    values: list[str] = field(default_factory=list)  # never part of the report

    def add(self, value: Any) -> None:
        """Account for one non-null value."""
        kind = _kind(value)
        self.kinds.add(kind)
        if kind == "string":
            self.text_chars += len(str(value))  # also a UUID, a time...
            self.text_count += 1
        # Scalars hash directly (no copy of long strings); containers and
        # other values go through repr(), which is always hashable.
        plain = isinstance(value, str | bytes | int | float | bool)
        key = hash((kind, value if plain else repr(value)))
        if key not in self.distinct:
            if len(self.distinct) < MAX_DISTINCT:
                self.distinct.add(key)
                if len(self.examples) < MAX_EXAMPLES:
                    self.examples.append(_example(value))
                if kind in ("string", "int") and len(self.values) < _LOGICAL_VALUES:
                    self.values.append(str(value)[:_LOGICAL_LENGTH])
            else:
                self.bounded = True


def _combine(kinds: set[str]) -> str:
    """Collapse the kinds seen on a field into one normalized type."""
    if not kinds:
        return "null"
    if len(kinds) == 1:
        return next(iter(kinds))
    if kinds == {"int", "float"}:
        return "float"
    if kinds == {"date", "datetime"}:
        return "datetime"
    return "mixed"


def _read(documents: Iterable[Any], limit: int) -> Iterator[Mapping[str, Any]]:
    """Yield at most ``limit`` documents, checking that each is a mapping."""
    for doc in islice(documents, limit):
        if not isinstance(doc, Mapping):
            raise TypeError(f"analyze() needs dict-like documents, got {type(doc).__name__}")
        yield doc


def _suggest(normalized: str, roles: tuple[str, ...], is_id: bool) -> str:
    """Return the suggested Whoosh field class name."""
    if is_id and normalized in ("string", "int"):
        return "ID" if normalized == "string" else "NUMERIC"
    return {
        "int": "NUMERIC",
        "float": "NUMERIC",
        "bool": "BOOLEAN",
        "date": "DATETIME",
        "datetime": "DATETIME",
        "string": "TEXT" if "text" in roles else "KEYWORD",
    }.get(normalized, "STORED")


def analyze(
    source: Any,
    sample_size: int | None = None,
) -> SchemaReport:
    """Analyze documents or a data source into a schema report.

    Args:
        source: An iterable of dicts, or a data source exposing
            ``iter_documents()``. A source that also exposes ``table_info()``
            (SQL tables) contributes its declared types, nullability and keys
            as ``GUARANTEED`` facts; one that exposes ``sample(limit)`` is read
            through it, which needs no key.
        sample_size: Maximum rows to read. Defaults to the source's
            ``options.discovery_sample_size`` when set, else 1000.

    Returns:
        The discovery report.

    Raises:
        ValueError: If ``sample_size`` is lower than 1.
        TypeError: If a document is not a mapping.
    """
    limit: int
    if sample_size is None:
        options = getattr(source, "options", None)
        limit = getattr(options, "discovery_sample_size", None) or DEFAULT_SAMPLE_SIZE
    else:
        limit = sample_size
    if limit < 1:
        raise ValueError("sample_size must be at least 1")

    info: TableInfo | None = None
    if hasattr(source, "iter_documents"):
        name = str(getattr(source, "name", type(source).__name__))
        sample = getattr(source, "sample", None)
        documents: Iterable[Any] = sample(limit) if callable(sample) else source.iter_documents()
        table_info = getattr(source, "table_info", None)
        if callable(table_info):
            info = cast("TableInfo", table_info())
    else:
        name = "documents"
        documents = source

    stats: dict[str, _Stats] = {}
    head: list[Mapping[str, Any]] = []
    kept: list[Mapping[str, Any]] = []
    rows = 0
    try:
        for doc in _read(documents, limit):
            rows += 1
            # Field names are strings in the report: normalise once so a
            # non-string key is counted under the same name it is stored as.
            row = {str(k): v for k, v in doc.items()}
            if len(head) < _SCHEMA_ROWS:
                head.append(row)
            if len(kept) < _KEY_ROWS:
                kept.append(row)
            for key in row:
                if key not in stats:
                    # first seen late: every earlier row lacked it
                    stats[key] = _Stats(nulls=rows - 1)
            for key, st in stats.items():
                value = row.get(key)
                if value is None:
                    st.nulls += 1
                else:
                    st.add(value)
    finally:
        close = getattr(documents, "close", None)
        if callable(close):
            close()

    columns = {c.name: c for c in info.columns} if info is not None else {}
    keys = set(info.single_column_keys()) if info is not None else set()
    ordered = list(columns) + [n for n in stats if n not in columns]
    fields = [
        _field_report(n, stats.get(n) or _Stats(nulls=rows), rows, columns.get(n), n in keys)
        for n in ordered
    ]
    # a table column never seen in the sample (empty table) is still reported

    ids = _order_ids(fields)
    schema = _suggested_schema(head)
    declared = info.row_keys() if info is not None else ()
    return SchemaReport(
        source=name,
        fields=tuple(fields),
        sample_size=limit,
        rows_seen=rows,
        fingerprint=schema_fingerprint(schema),
        id_candidates=ids,
        key_candidates=declared or _sampled_keys(fields, kept),
        declared_keys=len(declared),
    )


def _field_report(
    name: str, st: _Stats, rows: int, column: ColumnInfo | None, is_key: bool
) -> FieldReport:
    """Build the report of one field from its statistics and declaration."""
    prov: dict[str, Provenance] = {}
    sampled = _combine(st.kinds)
    declared = _sql_to_normalized(column.type) if column is not None else None
    normalized, prov["normalized_type"] = sampled, Provenance.ESTIMATED
    if declared is not None and (
        sampled in ("null", declared)
        or declared == "string"
        or (declared, sampled) in (("float", "int"), ("datetime", "date"))
    ):
        normalized, prov["normalized_type"] = declared, Provenance.GUARANTEED

    null_rate = st.nulls / rows if rows else 0.0
    prov["null_rate"] = Provenance.ESTIMATED
    if column is not None:
        nullable, prov["nullable"] = bool(column.nullable), Provenance.GUARANTEED
    else:
        nullable, prov["nullable"] = st.nulls > 0, Provenance.ESTIMATED
    prov["distinct_estimate"] = Provenance.ESTIMATED
    prov["examples"] = Provenance.ESTIMATED
    if column is not None:
        prov["source_type"] = Provenance.GUARANTEED

    non_null = rows - st.nulls
    unique = bool(non_null) and non_null == rows and len(st.distinct) == rows and not st.bounded
    is_text = (
        normalized == "string"
        and st.text_count
        and st.text_chars / st.text_count >= _TEXT_MEAN_LENGTH
    )
    id_ok = normalized in ("string", "int") and not is_text
    if is_key and normalized in ("string", "int"):  # however long: a UUID has 36 characters
        is_id, prov["is_id_candidate"] = True, Provenance.GUARANTEED
    elif unique and id_ok:
        is_id, prov["is_id_candidate"] = True, Provenance.ESTIMATED
    elif id_ok and _looks_like_id(name) and not st.nulls:
        is_id, prov["is_id_candidate"] = True, Provenance.INFERRED
    else:
        is_id, prov["is_id_candidate"] = False, Provenance.ESTIMATED

    roles: list[str] = []
    if is_id:
        roles.append("id")
    if normalized in ("int", "float"):
        roles.append("numeric")
    elif normalized in ("date", "datetime"):
        roles.append("date")
    elif is_text:
        roles.append("text")
    if not set(roles) - {"id"}:
        roles.append("metadata")
    prov["roles"] = Provenance.INFERRED
    prov["suggested_type"] = Provenance.INFERRED
    role_t = tuple(roles)
    logical = detect_identifier(st.values, name) if normalized in ("string", "int") else None
    if logical is not None:
        prov["logical_type"] = Provenance.INFERRED if logical.named else Provenance.ESTIMATED
    return FieldReport(
        name=name,
        source_type=column.type if column is not None else None,
        normalized_type=normalized,
        nullable=nullable,
        null_rate=null_rate,
        distinct_estimate=len(st.distinct),
        distinct_bounded=st.bounded,
        examples=tuple(st.examples),
        roles=role_t,
        is_id_candidate=is_id,
        suggested_type=_suggest(normalized, role_t, is_id),
        provenance=prov,
        logical_type=logical.type if logical else None,
        logical_options=dict(logical.options) if logical else {},
        logical_facet=logical.facet if logical else None,
    )


def _sampled_keys(
    fields: list[FieldReport], rows: list[Mapping[str, Any]]
) -> tuple[tuple[str, ...], ...]:
    """Return the smallest groups of fields unique in ``rows``, likeliest first."""
    usable = [
        f
        for f in fields
        if f.normalized_type in ("string", "int", "date", "datetime")
        and f.roles[:1] != ("text",)
        and not f.null_rate
    ]
    single = [f.name for f in usable if f.is_id_candidate]
    # A date or a quantity may be unique by chance: names that look like an
    # identifier first, dates last, else the order of the source.
    usable.sort(
        key=lambda f: (f.normalized_type in ("date", "datetime"), not _looks_like_id(f.name))
    )
    names = single + [f.name for f in usable if f.name not in single]
    return find_keys(rows, names)


def _order_ids(fields: list[FieldReport]) -> tuple[str, ...]:
    """Order id candidates: guaranteed, then estimated, then inferred."""
    rank = {Provenance.GUARANTEED: 0, Provenance.ESTIMATED: 1, Provenance.INFERRED: 2}
    cands = [f for f in fields if f.is_id_candidate]
    cands.sort(key=lambda f: rank[f.provenance["is_id_candidate"]])  # stable
    return tuple(f.name for f in cands)


def _suggested_schema(head: list[Mapping[str, Any]]) -> Schema:
    """Build the Whoosh schema suggested by the first rows (empty-safe)."""
    if not head:
        return Schema()
    # Names a schema refuses ("_id", "full name") are legal in a source: a mapping renames them.
    legal = [
        {k.lstrip("_").replace(" ", "_") or "field": v for k, v in row.items()} for row in head
    ]
    return SchemaDiscovery.from_sample(legal, sample_size=len(legal))
