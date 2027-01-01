"""Find which columns, together, tell the rows of a source apart.

A document needs one identifier. When no single column gives it (order lines,
price lists), :func:`find_keys` looks for the smallest groups of columns whose
values are never empty and never repeated in the rows read. What a sample shows
is a proposal: only a key declared by the source is certain.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations
from typing import Any

__all__ = ["KeyCheck", "check_key", "find_keys"]

#: Columns tried together: 12 columns make 66 pairs and 220 triples.
_MAX_TRIED = 12


class KeyCheck(tuple[int, int]):
    """How well some columns identify rows: ``(empty, repeated)`` row counts."""

    __slots__ = ()

    @property
    def empty(self) -> int:
        """Rows where at least one of the columns is empty."""
        return self[0]

    @property
    def repeated(self) -> int:
        """Rows whose values were already seen in an earlier row."""
        return self[1]

    @property
    def unique(self) -> bool:
        """Whether every row has its own, complete, values."""
        return not self[0] and not self[1]


def check_key(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> KeyCheck:
    """Count the rows that ``columns`` leave without an identifier of their own.

    Values are compared as the text the identifier is made of.

    Args:
        rows: The rows to look at.
        columns: The columns, at least one.
    """
    empty = repeated = 0
    seen: set[tuple[str, ...]] = set()
    for row in rows:
        values = [row.get(name) for name in columns]
        if any(value is None or value == "" for value in values):
            empty += 1
            continue
        key = tuple(map(str, values))
        if key in seen:
            repeated += 1
        seen.add(key)
    return KeyCheck((empty, repeated))


def find_keys(
    rows: Sequence[Mapping[str, Any]], columns: Sequence[str], *, max_columns: int = 3
) -> tuple[tuple[str, ...], ...]:
    """Return the smallest groups of ``columns`` that identify every row.

    Args:
        rows: The rows to look at.
        columns: Columns that may be part of an identifier, the likeliest first.
        max_columns: Most columns in a group.

    Returns:
        The groups of the smallest size that works, in the order of
        ``columns``; empty when none does.
    """
    if not rows:
        return ()
    usable = []
    for name in columns:
        values = [row.get(name) for row in rows]
        constant = len(rows) > 1 and len(set(map(str, values))) == 1
        if not constant and not any(value is None or value == "" for value in values):
            usable.append(name)
    for size in range(1, max_columns + 1):
        found = tuple(
            group
            for group in combinations(usable[:_MAX_TRIED] if size > 1 else usable, size)
            if check_key(rows, group).unique
        )
        if found:
            return found
    return ()
