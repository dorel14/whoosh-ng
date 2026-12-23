"""Describe an index: its fields, its statistics and its documents, page by page.

Plain data for tools that show an index (Search Studio, admin pages)::

    from whoosh_modern.introspection import browse, describe_schema, index_stats

    for info in describe_schema(ix.schema):
        print(info.name, info.type, info.stored, info.kind)
    stats = index_stats(ix, top_terms=5)
    page = browse(ix, offset=0, limit=20)

Everything here reads the index; nothing writes or recomputes a score.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Any, Literal

from whoosh.fields import BOOLEAN, NUMERIC, FieldType, Schema
from whoosh.index import Index

__all__ = [
    "DocumentPage",
    "FieldInfo",
    "FieldStats",
    "IndexStats",
    "browse",
    "describe_schema",
    "index_stats",
]

FieldKind = Literal["text", "numeric", "boolean", "vector", "sparse", "stored", "other"]

#: Largest page :func:`browse` returns.
MAX_PAGE = 1000


@dataclass(frozen=True)
class FieldInfo:
    """How one schema field is indexed and stored.

    Attributes:
        name: Field name (``"title"``, or ``"tag_*"`` for a dynamic field).
        type: Field type class name (``"TEXT"``, ``"NUMERIC"``, ``"VECTOR"``...).
        kind: Broad family: ``text``, ``numeric`` (also dates), ``boolean``,
            ``vector`` (dense), ``sparse``, ``stored`` (stored only) or ``other``.
        indexed: Searchable.
        stored: Returned with the hits.
        unique: Unique key, used by ``update_document``.
        sortable: Has a column, so it can sort and facet fast.
        scorable: Field lengths are kept, so BM25 can score it.
        analyzer: Analyzer class name, or ``None``.
        dynamic: Glob field (``"tag_*"``).
        dimension: Dimension of a dense vector field, when declared.
    """

    name: str
    type: str
    kind: FieldKind
    indexed: bool
    stored: bool
    unique: bool
    sortable: bool
    scorable: bool
    analyzer: str | None = None
    dynamic: bool = False
    dimension: int | None = None


@dataclass(frozen=True)
class FieldStats:
    """Term statistics of one text field.

    Attributes:
        name: Field name.
        distinct_terms: Number of distinct indexed terms.
        total_terms: Number of indexed terms over all documents, when the
            field is scorable.
        average_length: ``total_terms`` divided by the live document count.
        top_terms: Most frequent terms, as ``(term, frequency)``.
    """

    name: str
    distinct_terms: int
    total_terms: int | None
    average_length: float | None
    top_terms: list[tuple[str, float]] = field(default_factory=list)


@dataclass(frozen=True)
class IndexStats:
    """Statistics of an index.

    Attributes:
        doc_count: Live documents.
        deleted_count: Deleted documents not merged away yet.
        segment_count: Number of segments.
        fields: Term statistics of the indexed text fields, in schema order.
    """

    doc_count: int
    deleted_count: int
    segment_count: int
    fields: list[FieldStats]


@dataclass(frozen=True)
class DocumentPage:
    """A page of stored documents, in index order.

    Attributes:
        total: Live documents in the index.
        offset: Live documents skipped before this page.
        documents: ``(docnum, stored fields)`` of each document of the page.
    """

    total: int
    offset: int
    documents: list[tuple[int, dict[str, Any]]]


def _kind(fieldtype: FieldType) -> FieldKind:
    name = type(fieldtype).__name__
    if name == "VECTOR":  # by name: whoosh_modern.fields.vector imports numpy
        return "vector"
    if name == "SPARSE":
        return "sparse"
    if isinstance(fieldtype, NUMERIC):
        return "numeric"
    if isinstance(fieldtype, BOOLEAN):
        return "boolean"
    if fieldtype.indexed and fieldtype.analyzer is not None:
        return "text"
    if not fieldtype.indexed and fieldtype.stored:
        return "stored"
    return "other"


def _info(name: str, fieldtype: FieldType, dynamic: bool) -> FieldInfo:
    return FieldInfo(
        name=name,
        type=type(fieldtype).__name__,
        kind=_kind(fieldtype),
        indexed=bool(fieldtype.indexed),
        stored=bool(fieldtype.stored),
        unique=bool(fieldtype.unique),
        sortable=fieldtype.column_type is not None,
        scorable=bool(fieldtype.scorable),
        analyzer=type(fieldtype.analyzer).__name__ if fieldtype.analyzer is not None else None,
        dynamic=dynamic,
        dimension=getattr(fieldtype, "dimension", None),
    )


def describe_schema(schema: Schema) -> list[FieldInfo]:
    """Describe every field of a schema.

    Args:
        schema: The schema, for example ``ix.schema``.

    Returns:
        One :class:`FieldInfo` per field, in schema order, then the dynamic
        (glob) fields.
    """
    infos = [_info(name, fieldtype, False) for name, fieldtype in schema.items()]
    infos += [_info(glob, fieldtype, True) for glob, fieldtype in schema.glob_items()]
    return infos


def index_stats(index: Index, *, top_terms: int = 0) -> IndexStats:
    """Read the statistics of an index.

    Term statistics cover the indexed text fields only: numeric fields index
    several terms per value, so their counts would mislead. Counting terms
    reads the whole term dictionary of each text field.

    Args:
        index: The index.
        top_terms: Most frequent terms to return per text field (0: none).

    Returns:
        The statistics.
    """
    with index.reader() as reader:
        live = reader.doc_count()
        fields = []
        for name, fieldtype in index.schema.items():
            if _kind(fieldtype) != "text" or name.startswith("_"):
                continue
            distinct = 0
            frequent: list[tuple[float, bytes]] = []
            for term, terminfo in reader.iter_field(name):
                distinct += 1
                if top_terms:
                    item = (terminfo.weight(), term)
                    if len(frequent) < top_terms:
                        heapq.heappush(frequent, item)
                    else:
                        heapq.heappushpop(frequent, item)
            total = reader.field_length(name) if fieldtype.scorable else None
            fields.append(
                FieldStats(
                    name=name,
                    distinct_terms=distinct,
                    total_terms=total,
                    average_length=total / live if total is not None and live else None,
                    top_terms=[
                        (fieldtype.from_bytes(term), weight)
                        for weight, term in sorted(frequent, reverse=True)
                    ],
                )
            )
        return IndexStats(
            doc_count=live,
            deleted_count=reader.doc_count_all() - live,
            segment_count=len(reader.segments() or []),
            fields=fields,
        )


def browse(index: Index, *, offset: int = 0, limit: int = 20) -> DocumentPage:
    """Return a page of stored documents, in index order (deleted ones skipped).

    Reaching a page walks the document numbers before it, without reading
    their stored fields.

    Args:
        index: The index.
        offset: Live documents to skip.
        limit: Page size, from 1 to :data:`MAX_PAGE`.

    Returns:
        The page.

    Raises:
        ValueError: If ``offset`` is negative or ``limit`` is out of range.
    """
    if offset < 0:
        raise ValueError("offset must not be negative")
    if not 1 <= limit <= MAX_PAGE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE}")
    with index.reader() as reader:
        documents = []
        for position, docnum in enumerate(reader.all_doc_ids()):
            if position >= offset + limit:
                break
            if position >= offset:
                documents.append((docnum, reader.stored_fields(docnum)))
        return DocumentPage(total=reader.doc_count(), offset=offset, documents=documents)
