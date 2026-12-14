"""Faceted search: hits plus facet counts, with facet filters (drill-down).

:func:`faceted_search` runs a query, narrows it with the selected facet
values, and counts the values of each requested facet over every matching
document (not only the hits returned). It reuses the core facets
(:class:`~whoosh.sorting.FieldFacet`, :class:`~whoosh.sorting.RangeFacet`,
:class:`~whoosh.sorting.DateRangeFacet`) and the facets configured in a
:class:`~whoosh_modern.facets.FacetManager`::

    from whoosh_modern.searching.faceted import faceted_search

    with ix.searcher() as searcher:
        res = faceted_search(
            searcher,
            "laptop",
            facets=["brand", "price"],
            filters={"brand": ["acme"]},
        )
        res.facets  # {"brand": {"acme": 12, "zeta": 7}, "price": {(0, 100): 4, ...}}

By default the counts are *disjunctive*: the counts of a filtered facet ignore
that facet's own filter, so the other values stay selectable (as in a shop's
"brand" list). Pass ``disjunctive=False`` to count every facet within all the
filters.
"""

from __future__ import annotations

import copy
import datetime as _dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from whoosh import query as wq
from whoosh import sorting
from whoosh_modern.searching.parsing import parse_query

__all__ = ["FacetedResults", "faceted_search", "resolve_facets"]


@dataclass
class FacetedResults:
    """Hits and facet counts of a faceted search.

    Attributes:
        results: The Whoosh ``Results`` of the filtered query. Counting
            facets collects every match, so iterate :attr:`hits` for the top
            ``limit`` hits.
        limit: Maximum number of hits in :attr:`hits`; None for all.
        facets: Facet name -> value -> number of matching documents, most
            frequent value first. Range facets are keyed by ``(start, end)``.
            Documents outside every bucket, or without a value, are not
            counted.
        filters: The filters applied, as facet name -> selected values.
        aggregations: Results of the ``aggs`` passed to
            :func:`faceted_search`, computed over the documents matching
            the query and every filter (see
            :func:`whoosh_modern.searching.aggregations.aggregate`).
    """

    results: Any
    limit: int | None = 10
    facets: dict[str, dict[Any, int]] = field(default_factory=dict)
    filters: dict[str, list[Any]] = field(default_factory=dict)
    aggregations: dict[str, Any] = field(default_factory=dict)

    @property
    def hits(self) -> list[Any]:
        """list: The top ``limit`` hits, best first."""
        return list(self.results[: self.limit])

    @property
    def total(self) -> int:
        """int: Documents matching the query and every filter."""
        return len(self.results)

    def to_dict(self) -> dict[str, Any]:
        """Return the results as JSON-ready data.

        Range keys ``(start, end)`` become ``"start..end"``; dates use ISO
        format.

        Returns:
            A dict with ``total``, ``hits``, ``facets``, ``filters`` and
            ``aggregations``.
        """
        from whoosh_modern.searching.aggregations import to_json

        return {
            "total": self.total,
            "hits": [
                {
                    "docnum": hit.docnum,
                    # With sortedby, the score is the sort key (maybe a date).
                    "score": _json_key(hit.score),
                    "fields": {key: _json_key(value) for key, value in hit.fields().items()},
                }
                for hit in self.hits
            ],
            "facets": {
                name: {_json_key(value): count for value, count in counts.items()}
                for name, counts in self.facets.items()
            },
            "filters": {
                name: [_json_key(value) for value in values]
                for name, values in self.filters.items()
            },
            "aggregations": to_json(self.aggregations),
        }


def resolve_facets(
    schema: Any,
    facets: Sequence[str] | Mapping[str, Any],
    facet_manager: Any | None = None,
) -> dict[str, Any]:
    """Map facet names to core facet objects.

    Args:
        schema: The index schema.
        facets: Facet names, or a mapping name -> core facet object.
        facet_manager: Optional :class:`~whoosh_modern.facets.FacetManager`
            whose configured facets are used for the names it knows.

    Returns:
        Facet name -> core facet object. A name the manager does not know
        becomes a :class:`~whoosh.sorting.FieldFacet` on that field.

    Raises:
        ValueError: If a name is neither a configured facet nor a field of
            the schema.
    """
    if isinstance(facets, Mapping):
        return dict(facets)
    known = facet_manager.get_facets() if facet_manager is not None else {}
    resolved: dict[str, Any] = {}
    for name in dict.fromkeys(facets):
        if name in known:
            resolved[name] = known[name]
        elif name in schema:
            resolved[name] = sorting.FieldFacet(name)
        else:
            raise ValueError(f"unknown facet {name!r}: not a configured facet nor a field")
    return resolved


def faceted_search(
    searcher: Any,
    query: Any,
    *,
    facets: Sequence[str] | Mapping[str, Any] = (),
    filters: Mapping[str, Any] | None = None,
    facet_manager: Any | None = None,
    disjunctive: bool = True,
    limit: int | None = 10,
    aggs: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> FacetedResults:
    """Search with facet filters and return the hits with facet counts.

    Args:
        searcher: A Whoosh ``Searcher``.
        query: A query string (parsed against every ``TEXT`` field) or a
            ``Query``.
        facets: Facets to count: names (fields, or facets configured in
            ``facet_manager``) or a mapping name -> core facet.
        filters: Facet name -> selected value, or list of values (any of
            them matches). A value is a field term for a field facet, or a
            bucket key such as ``(0, 100)`` (or its JSON form ``"0..100"``)
            for a range facet. A filter on a
            name not in ``facets`` is resolved the same way (configured
            facet, else field).
        facet_manager: Optional ``FacetManager`` resolving facet names.
        disjunctive: Count a filtered facet without its own filter, so its
            other values stay selectable. False counts every facet within
            all the filters.
        limit: Maximum number of hits; None for all. Counts always cover
            every matching document.
        aggs: Optional aggregations (name -> aggregation object, see
            :mod:`whoosh_modern.searching.aggregations`) computed over the
            documents matching the query and every filter.
        **kwargs: Passed on to ``Searcher.search`` (``sortedby``, ``terms``...).

    Returns:
        The hits and facet counts.

    Raises:
        ValueError: If a facet or filter names an unknown field, or a filter
            value is not a bucket of its range facet.
    """
    schema = searcher.schema
    q = parse_query(query, schema)
    # Counting needs Count maps, whatever maptype a given facet carries.
    resolved = {
        name: _counting(facet)
        for name, facet in resolve_facets(schema, facets, facet_manager).items()
    }
    selected = {name: _as_list(value) for name, value in (filters or {}).items()}
    filter_only = [name for name in selected if name not in resolved]
    try:
        # Filter-only names resolve like facets, so a range facet of the
        # manager filters on its buckets.
        extra = resolve_facets(schema, filter_only, facet_manager)
    except ValueError as exc:
        raise ValueError(str(exc).replace("unknown facet", "unknown filter")) from None
    filter_queries = {
        name: _filter_query(name, resolved.get(name) or extra[name], values)
        for name, values in selected.items()
    }

    own_filter = [name for name in resolved if disjunctive and name in filter_queries]
    shared = {name: facet for name, facet in resolved.items() if name not in own_filter}
    groupedby = kwargs.pop("groupedby", None)
    if groupedby is not None:
        raise TypeError("faceted_search counts its facets itself: do not pass groupedby")
    results = searcher.search(
        _and(q, filter_queries.values()),
        limit=limit,
        groupedby=shared or None,
        maptype=sorting.Count,
        **kwargs,
    )
    counts: dict[str, dict[Any, int]] = {name: _sorted(results.groups(name)) for name in shared}
    for name in own_filter:
        others = [fq for other, fq in filter_queries.items() if other != name]
        partial = searcher.search(
            _and(q, others),
            limit=1,
            groupedby={name: resolved[name]},
            maptype=sorting.Count,
            # Keep the caller's restrictions so counts cover the same documents.
            **{key: kwargs[key] for key in ("filter", "mask") if key in kwargs},
        )
        counts[name] = _sorted(partial.groups(name))
    ordered = {name: counts[name] for name in resolved}
    aggregations: dict[str, Any] = {}
    if aggs:
        from whoosh_modern.searching.aggregations import aggregate

        restrictions = {key: kwargs[key] for key in ("filter", "mask") if key in kwargs}
        aggregations = aggregate(searcher, _and(q, filter_queries.values()), aggs, **restrictions)
    return FacetedResults(
        results=results,
        limit=limit,
        facets=ordered,
        filters=selected,
        aggregations=aggregations,
    )


def _as_list(value: Any) -> list[Any]:
    """Return a filter value as a list of selected values."""
    if isinstance(value, list | set | frozenset):
        return list(value)
    return [value]


def _counting(facet: Any) -> Any:
    """Return ``facet`` with no maptype of its own, so ``Count`` applies."""
    if getattr(facet, "maptype", None) is None:
        return facet
    facet = copy.copy(facet)
    facet.maptype = None
    return facet


def _filter_query(name: str, facet: Any, values: list[Any]) -> Any:
    """Build the query matching any of ``values`` of ``facet``.

    Raises:
        ValueError: If a value is not a bucket of a range or query facet.
    """
    buckets = getattr(facet, "querydict", None)
    parts = []
    for value in values:
        if buckets is not None:
            key = tuple(value) if isinstance(value, list) else value
            if key not in buckets:
                # A bucket can also be named by its JSON form, e.g. "0..500".
                key = next((k for k in buckets if _json_key(k) == value), key)
            if key not in buckets:
                raise ValueError(f"{value!r} is not a bucket of facet {name!r}")
            parts.append(buckets[key])
        else:
            parts.append(wq.Term(facet.fieldname, value))
    return parts[0] if len(parts) == 1 else wq.Or(parts)


def _and(q: Any, filters: Any) -> Any:
    """Combine the query with the filter queries."""
    extra = list(filters)
    return wq.And([q, *extra]) if extra else q


def _sorted(groups: Mapping[Any, int]) -> dict[Any, int]:
    """Order counts by count, then value.

    Documents outside every bucket (or without a value) are grouped under
    ``None`` by the core facets: they have no value to select, so they are
    left out.
    """
    counts = [(value, count) for value, count in groups.items() if value is not None]
    return dict(sorted(counts, key=lambda item: (-item[1], str(item[0]))))


def _json_key(value: Any) -> Any:
    """Return a facet value usable as a JSON object key or list item."""
    if isinstance(value, tuple) and len(value) == 2:
        return f"{_json_key(value[0])}..{_json_key(value[1])}"
    if isinstance(value, list | tuple):
        return [_json_key(item) for item in value]
    if isinstance(value, _dt.datetime | _dt.date):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)
