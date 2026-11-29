"""Change descriptors for upsert/delete indexing operations.

Defines the ``Change`` operation record consumed by
``BatchIndexWriter.apply_changes`` and the ``ChangeStats`` summary it
returns.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class Change:
    """A single index mutation.

    Attributes:
        op: ``"add"`` (append), ``"update"`` (upsert by unique field) or
            ``"delete"`` (remove by unique field value).
        doc: Document dict, required for ``add`` and ``update``.
        doc_id: Value of the unique field, required for ``delete``.
    """

    op: Literal["add", "update", "delete"]
    doc: dict[str, Any] | None = None
    doc_id: str | None = None


@dataclass(frozen=True)
class ChangeStats:
    """Counts of operations applied by ``apply_changes``.

    Attributes:
        added: Documents appended.
        updated: Documents upserted.
        deleted: Delete operations issued.
    """

    added: int = 0
    updated: int = 0
    deleted: int = 0
