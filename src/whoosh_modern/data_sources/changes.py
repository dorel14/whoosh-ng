"""Change events for change-data-capture (CDC) style synchronisation.

An incremental data source that only yields changed documents cannot tell
an index that a row was deleted. Sources implementing
:class:`ChangeEventDataSource` yield :class:`Change` events instead, each
one either an upsert (the document to add or replace) or a delete (the
identifier of the document to remove).

Example:
    >>> from whoosh_modern.data_sources.changes import Change
    >>> Change.upsert({"id": 1, "title": "Hello"}, doc_id=1).kind
    'upsert'
    >>> Change.delete(2).doc_id
    2
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

__all__ = ["Change", "ChangeEventDataSource", "ChangeKind", "split_soft_deleted"]

ChangeKind = Literal["upsert", "delete"]


@dataclass(frozen=True, slots=True)
class Change:
    """One change reported by a data source.

    Attributes:
        kind: ``"upsert"`` to add or replace a document, ``"delete"`` to
            remove it.
        doc_id: Value of the source's identifier column. Required for
            deletes; optional for upserts.
        document: The full document for upserts. For deletes, the last
            known row when the source has it (a soft-deleted row), else
            ``None``.
    """

    kind: ChangeKind
    doc_id: Any = None
    document: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        """Validate the event.

        Raises:
            ValueError: If ``kind`` is unknown, an upsert has no document
                or a delete has no identifier.
        """
        if self.kind not in ("upsert", "delete"):
            raise ValueError(f"Change.kind must be 'upsert' or 'delete', got {self.kind!r}")
        if self.kind == "upsert" and self.document is None:
            raise ValueError("an upsert Change needs a document")
        if self.kind == "delete" and self.doc_id is None:
            raise ValueError("a delete Change needs a doc_id")

    @classmethod
    def upsert(cls, document: dict[str, Any], doc_id: Any = None) -> Change:
        """Build an upsert event.

        Args:
            document: The document to add or replace.
            doc_id: Optional identifier value.

        Returns:
            The event.
        """
        return cls("upsert", doc_id, document)

    @classmethod
    def delete(cls, doc_id: Any, document: dict[str, Any] | None = None) -> Change:
        """Build a delete event.

        Args:
            doc_id: Identifier of the document to remove.
            document: Optional last known row, used for example to advance
                the sync watermark.

        Returns:
            The event.
        """
        return cls("delete", doc_id, document)


@runtime_checkable
class ChangeEventDataSource(Protocol):
    """Protocol for sources that report upserts and deletions."""

    def iter_change_events(self, since: Any) -> Iterator[Change]:
        """Yield change events that happened after ``since``.

        Args:
            since: Timestamp, sequence number or cursor; semantics depend
                on the source.

        Yields:
            :class:`Change` events in source order.
        """
        ...


def split_soft_deleted(
    row: dict[str, Any],
    deleted_column: str,
    id_field: str | None,
) -> Change:
    """Turn a row with a soft-delete marker into a :class:`Change`.

    A row is deleted when its ``deleted_column`` value is truthy (a flag
    set to ``1``/``True`` or a non-null ``deleted_at`` timestamp).

    Args:
        row: The row as a column-name to value mapping.
        deleted_column: Name of the soft-delete column.
        id_field: Name of the identifier column, needed for deletes.

    Returns:
        A delete event for a soft-deleted row, an upsert otherwise.

    Raises:
        ValueError: If the row is deleted and ``id_field`` is unset or
            missing from the row.
    """
    doc_id = row.get(id_field) if id_field else None
    if row.get(deleted_column):
        if id_field is None or doc_id is None:
            raise ValueError(
                f"row is soft-deleted via {deleted_column!r} but id_field is not set "
                "or missing from the row: cannot emit a delete event"
            )
        return Change.delete(doc_id, row)
    return Change.upsert(row, doc_id)
