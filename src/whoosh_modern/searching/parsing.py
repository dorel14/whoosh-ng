"""Parse a query string against the searchable fields of a schema.

A bare query string has no field prefix, so it must be searched in some
default fields. :func:`default_search_fields` picks every ``TEXT`` field of
the schema (falling back to every indexed field), and :func:`parse_query`
parses the string over them with a ``MultifieldParser``.

Queries typed by people (Search Studio, a public search box) can be made
costly on purpose or by accident: ``*ing`` scans every term of a field, and a
long or deeply nested query expands into many clauses. Pass
``limits=QueryLimits()`` to :func:`parse_query`, or call :func:`check_query`,
to refuse them with :class:`QueryTooCostlyError`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from whoosh.fields import TEXT, Schema
from whoosh.qparser import MultifieldParser, OrGroup
from whoosh.query import And, MultiTerm, NullQuery, Or, Term, Wildcard
from whoosh_modern.analysis.structured.base import MAX_LENGTH, StructuredAnalyzer

__all__ = [
    "QueryLimits",
    "QueryTooCostlyError",
    "check_query",
    "default_search_fields",
    "parse_query",
]


class QueryTooCostlyError(ValueError):
    """A query goes beyond the :class:`QueryLimits` of the search."""


@dataclass(frozen=True)
class QueryLimits:
    """Bounds on the cost of a parsed query.

    Attributes:
        max_clauses: Most leaf clauses (terms, phrases, wildcards...).
        max_depth: Deepest nesting of compound clauses (``a AND (b OR c)``
            has depth 3).
        leading_wildcard: Accept a wildcard pattern starting with ``*`` or
            ``?``, which reads every term of the field.
    """

    max_clauses: int = 64
    max_depth: int = 8
    leading_wildcard: bool = False


def _depth(query: Any) -> int:
    children = list(query.children())
    return 1 + max((_depth(child) for child in children), default=0)


def check_query(query: Any, limits: QueryLimits) -> None:
    """Refuse a parsed query that goes beyond ``limits``.

    Args:
        query: A ``whoosh.query.Query``.
        limits: The bounds to enforce.

    Raises:
        QueryTooCostlyError: With a message naming the bound exceeded.
    """
    leaves = [query] if query.is_leaf() else list(query.leaves())
    if len(leaves) > limits.max_clauses:
        raise QueryTooCostlyError(f"query has {len(leaves)} clauses (max {limits.max_clauses})")
    depth = _depth(query)
    if depth > limits.max_depth:
        raise QueryTooCostlyError(f"query nesting depth {depth} (max {limits.max_depth})")
    if not limits.leading_wildcard:
        for leaf in leaves:
            if isinstance(leaf, Wildcard) and str(leaf.text)[:1] in ("*", "?"):
                raise QueryTooCostlyError(f"leading wildcard in {leaf.text!r} is not allowed")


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


def _identifier_queries(text: str, schema: Schema, fields: Sequence[str]) -> list[Any]:
    """Return the queries that find ``text`` as one identifier, in the fields that hold some.

    The query syntax cuts ``06 12 34 56 78`` into five words and sees a prefix
    in ``https://``: a text that is, as a whole, a valid phone number or URL is
    also looked up as such.
    """
    if text.isalnum() or len(text) > MAX_LENGTH:
        return []  # one word: the parser gives it whole to the analyzer
    terms = []
    for name in fields:
        analyzer = getattr(schema[name], "analyzer", None) if name in schema else None
        if isinstance(analyzer, StructuredAnalyzer) and analyzer.validate(text).valid:
            terms.append(And([Term(name, t.text) for t in analyzer(text, mode="query")]))
    return terms


def _without_partial_search(query: Any, schema: Schema) -> Any:
    """Drop the prefixes, wildcards and ranges over sensitive identifiers."""
    private = {
        name
        for name in schema.names()
        if getattr(getattr(schema[name], "analyzer", None), "sensitive", False)
    }
    if not private:
        return query

    def drop(part: Any) -> Any:
        partial = isinstance(part, MultiTerm) and part.field() in private
        return NullQuery if partial else part

    return query.accept(drop).normalize()


def parse_query(
    query: Any,
    schema: Schema,
    fields: Sequence[str] | None = None,
    *,
    group: Literal["and", "or"] = "and",
    limits: QueryLimits | None = None,
) -> Any:
    """Parse ``query`` when it is a string; return query objects unchanged.

    A string that is, as a whole, a valid identifier of a searched field (a
    phone number with its spaces, a URL) also finds this identifier. Prefixes,
    wildcards and ranges find nothing in the fields of sensitive identifiers.

    Args:
        query: A query string or a ``whoosh.query.Query``.
        schema: The schema of the index searched.
        fields: Fields searched by unprefixed terms; default
            :func:`default_search_fields`.
        group: How the terms of the string combine: ``"and"`` (default, every
            term must match) or ``"or"`` (any term matches; more matching
            terms score higher).
        limits: Bounds checked on the parsed query (and on a query object);
            ``None`` checks nothing.

    Returns:
        A ``whoosh.query.Query``.

    Raises:
        ValueError: If ``group`` is neither ``"and"`` nor ``"or"``, or if
            ``fields`` is an empty sequence.
        QueryTooCostlyError: If the query goes beyond ``limits``.
    """
    if group not in ("and", "or"):
        raise ValueError(f"group must be 'and' or 'or', got {group!r}")
    if fields is not None and not list(fields):
        raise ValueError("fields must not be empty (use None for the default fields)")
    if isinstance(query, str):
        names = list(fields) if fields else default_search_fields(schema)
        kwargs: dict[str, Any] = {"group": OrGroup} if group == "or" else {}
        identifiers = _identifier_queries(query, schema, names)
        query = MultifieldParser(names or ["content"], schema, **kwargs).parse(query)
        if identifiers:
            query = Or([*identifiers, query]).normalize()
        query = _without_partial_search(query, schema)
    if limits is not None:
        check_query(query, limits)
    return query
