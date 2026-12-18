"""Parse a query string against the searchable fields of a schema.

A bare query string has no field prefix, so it must be searched in some
default fields. :func:`default_search_fields` picks every ``TEXT`` field of
the schema (falling back to every indexed field), and :func:`parse_query`
parses the string over them with a ``MultifieldParser``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from whoosh.fields import TEXT, Schema
from whoosh.qparser import MultifieldParser, OrGroup

__all__ = ["default_search_fields", "parse_query"]


def default_search_fields(schema: Schema) -> list[str]:
    """Return the fields a bare query string is searched in.

    Args:
        schema: The index schema.

    Returns:
        The ``TEXT`` fields, in alphabetical order; when there are none, every
        indexed field.
    """
    names = list(schema.names())
    text_fields = [name for name in names if isinstance(schema[name], TEXT)]
    if text_fields:
        return text_fields
    return [name for name in names if schema[name].indexed]


def parse_query(
    query: Any,
    schema: Schema,
    fields: Sequence[str] | None = None,
    *,
    group: Literal["and", "or"] = "and",
) -> Any:
    """Parse ``query`` when it is a string; return query objects unchanged.

    Args:
        query: A query string or a ``whoosh.query.Query``.
        schema: The schema of the index searched.
        fields: Fields searched by unprefixed terms; default
            :func:`default_search_fields`.
        group: How the terms of the string combine: ``"and"`` (default, every
            term must match) or ``"or"`` (any term matches; more matching
            terms score higher).

    Returns:
        A ``whoosh.query.Query``.

    Raises:
        ValueError: If ``group`` is neither ``"and"`` nor ``"or"``, or if
            ``fields`` is an empty sequence.
    """
    if group not in ("and", "or"):
        raise ValueError(f"group must be 'and' or 'or', got {group!r}")
    if fields is not None and not list(fields):
        raise ValueError("fields must not be empty (use None for the default fields)")
    if not isinstance(query, str):
        return query
    names = list(fields) if fields else default_search_fields(schema)
    kwargs: dict[str, Any] = {"group": OrGroup} if group == "or" else {}
    return MultifieldParser(names or ["content"], schema, **kwargs).parse(query)
