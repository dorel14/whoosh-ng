"""Metric and bucket aggregations over the documents matching a query.

:func:`aggregate` computes, over every document a query matches, metrics
(``min``, ``max``, ``avg``, ``sum``, ``count``, ``stats``, ``cardinality``)
and buckets (``Terms``, ``Range``, ``Histogram``, ``DateHistogram``), which
can nest sub-aggregations::

    from whoosh_modern.searching.aggregations import (
        DateHistogram, Metric, Terms, aggregate,
    )

    with ix.searcher() as searcher:
        out = aggregate(searcher, "laptop", {
            "price": Metric("price", "stats"),
            "brands": Terms("brand", aggs={"avg_price": Metric("price", "avg")}),
            "per_month": DateHistogram("added", "month"),
        })
    out["brands"]["buckets"][0]  # {"key": "acme", "doc_count": 2, "avg_price": 675.0}

Numbers and dates are read from the field's column, so the field needs
``sortable=True`` (or ``stored=True``, read more slowly from the stored
fields). ``Terms`` reads text fields from their postings, so any indexed
text, keyword or ID field works, multi-valued keywords included.
"""

from __future__ import annotations

import datetime as _dt
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from whoosh.fields import NUMERIC
from whoosh_modern.searching.parsing import parse_query

__all__ = [
    "METRICS",
    "DateHistogram",
    "Histogram",
    "Metric",
    "Range",
    "Terms",
    "aggregate",
    "aggregations_from_dict",
    "to_json",
]

#: Accepted ``Metric.op`` values.
METRICS = ("min", "max", "avg", "sum", "count", "stats", "cardinality")

#: Calendar intervals accepted by :class:`DateHistogram`.
_CALENDAR = ("day", "week", "month", "quarter", "year")


@dataclass(frozen=True)
class Metric:
    """A single-value metric (or ``stats``) over a field's values.

    Attributes:
        field: Field name.
        op: One of :data:`METRICS`. ``count`` counts the documents that have
            a value; ``cardinality`` counts distinct values; ``stats``
            returns ``count``, ``min``, ``max``, ``avg`` and ``sum``.
    """

    field: str
    op: str

    def __post_init__(self) -> None:
        if self.op not in METRICS:
            raise ValueError(f"op must be one of {METRICS}, got {self.op!r}")


@dataclass(frozen=True)
class Terms:
    """One bucket per field value, most frequent first.

    Attributes:
        field: Field name. Text fields are read from their postings (a
            multi-valued keyword puts a document in several buckets);
            numeric fields from their column.
        size: Maximum number of buckets; None for all.
        aggs: Sub-aggregations computed in each bucket.
    """

    field: str
    size: int | None = 10
    aggs: Mapping[str, Any] = dc_field(default_factory=dict)


@dataclass(frozen=True)
class Range:
    """One bucket per ``(from, to)`` range: ``from <= value < to``.

    Attributes:
        field: Numeric or date field name.
        ranges: The ranges; ``None`` leaves a side open.
        aggs: Sub-aggregations computed in each bucket.
    """

    field: str
    ranges: tuple[tuple[Any, Any], ...]
    aggs: Mapping[str, Any] = dc_field(default_factory=dict)


@dataclass(frozen=True)
class Histogram:
    """Fixed-width numeric buckets keyed by their lower bound.

    Attributes:
        field: Numeric field name.
        interval: Bucket width (> 0).
        aggs: Sub-aggregations computed in each bucket.
    """

    field: str
    interval: float
    aggs: Mapping[str, Any] = dc_field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.interval > 0:
            raise ValueError("interval must be > 0")


@dataclass(frozen=True)
class DateHistogram:
    """Date buckets keyed by their start, in ascending order.

    Attributes:
        field: Date field name.
        interval: ``"day"``, ``"week"`` (starting Monday), ``"month"``,
            ``"quarter"``, ``"year"``, or a ``timedelta`` (fixed buckets
            counted from 1970-01-01).
        aggs: Sub-aggregations computed in each bucket.
    """

    field: str
    interval: str | _dt.timedelta
    aggs: Mapping[str, Any] = dc_field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.interval, _dt.timedelta):
            if self.interval <= _dt.timedelta(0):
                raise ValueError("interval must be a positive timedelta")
        elif self.interval not in _CALENDAR:
            raise ValueError(f"interval must be a timedelta or one of {_CALENDAR}")


def aggregate(
    searcher: Any,
    query: Any,
    aggs: Mapping[str, Any],
    *,
    filter: Any = None,  # noqa: A002 (same name as Searcher.search)
    mask: Any = None,
) -> dict[str, Any]:
    """Compute aggregations over every document matching ``query``.

    Args:
        searcher: A Whoosh ``Searcher``.
        query: A query string (parsed against every ``TEXT`` field) or a
            ``Query``.
        aggs: Name -> :class:`Metric`, :class:`Terms`, :class:`Range`,
            :class:`Histogram` or :class:`DateHistogram`.
        filter: Only aggregate these documents (a query, a docnum set or
            results), as ``Searcher.search(filter=...)``.
        mask: Leave these documents out, as ``Searcher.search(mask=...)``.

    Returns:
        Name -> result. A metric gives ``{"value": ...}`` (``None`` when no
        document has a value), ``stats`` gives its five numbers, a bucket
        aggregation gives ``{"buckets": [{"key", "doc_count", ...}]}`` with
        the sub-aggregation results in each bucket.

    Raises:
        ValueError: If a field is unknown, or neither sortable nor stored
            where a value column is needed.
        TypeError: If an aggregation is not one of the classes above.
    """
    q = parse_query(query, searcher.schema)
    data = _Data(searcher, q)
    docs: Iterable[int] = data.docs
    allow = searcher._filter_to_comb(filter)  # pyright: ignore[reportPrivateUsage]
    restrict = searcher._filter_to_comb(mask)  # pyright: ignore[reportPrivateUsage]
    if allow is not None:
        docs = [d for d in docs if d in allow]
    if restrict is not None:
        docs = [d for d in docs if d not in restrict]
    return _run(data, aggs, docs)


class _Data:
    """Matching documents and lazily loaded field values."""

    def __init__(self, searcher: Any, q: Any) -> None:
        self.searcher = searcher
        self.schema = searcher.schema
        self.docs: frozenset[int] = frozenset(searcher.docs_for_query(q))
        self._values: dict[str, dict[int, Any]] = {}
        self._terms: dict[str, dict[Any, set[int]]] = {}

    def field(self, name: str) -> Any:
        if name not in self.schema:
            raise ValueError(f"unknown field {name!r}")
        return self.schema[name]

    def values(self, name: str) -> dict[int, Any]:
        """Docnum -> value of the matching documents that have one."""
        if name not in self._values:
            self._values[name] = self._load_values(name)
        return self._values[name]

    def _load_values(self, name: str) -> dict[int, Any]:
        fieldobj = self.field(name)
        values: dict[int, Any] = {}
        for sub, offset in self.searcher.leaf_searchers():
            reader = sub.reader()
            count = reader.doc_count_all()
            local = [d - offset for d in self.docs if offset <= d < offset + count]
            if not local:
                continue
            if fieldobj.column_type is not None and reader.has_column(name):
                column = reader.column_reader(name, translate=False)
                missing = _missing_test(fieldobj)
                for d in local:
                    raw = column[d]
                    if not missing(raw):
                        values[d + offset] = fieldobj.from_column_value(raw)
            elif fieldobj.stored:
                for d in local:
                    value = reader.stored_fields(d).get(name)
                    if value is not None:
                        values[d + offset] = value
            elif fieldobj.column_type is None:
                raise ValueError(f"field {name!r} needs sortable=True or stored=True")
        return values

    def terms(self, name: str) -> dict[Any, set[int]]:
        """Term -> matching docnums, read from the postings of a text field."""
        if name not in self._terms:
            fieldobj = self.field(name)
            buckets: dict[Any, set[int]] = {}
            for sub, offset in self.searcher.leaf_searchers():
                reader = sub.reader()
                if name not in reader.indexed_field_names():
                    continue
                for text in reader.lexicon(name):
                    hits = {
                        d + offset
                        for d in reader.postings(name, text).all_ids()
                        if d + offset in self.docs
                    }
                    if hits:
                        key = fieldobj.from_bytes(text)
                        buckets.setdefault(key, set()).update(hits)
            self._terms[name] = buckets
        return self._terms[name]


def _missing_test(fieldobj: Any) -> Callable[[Any], bool]:
    """Return a test for the column value of a document without a value."""
    if isinstance(fieldobj, NUMERIC):
        default = fieldobj.column_type.default_value() if fieldobj.column_type else None

        def numeric_missing(raw: Any) -> bool:
            return raw == default or (isinstance(raw, float) and math.isnan(raw))

        return numeric_missing
    return lambda raw: raw in (b"", "", None)


def _run(data: _Data, aggs: Mapping[str, Any], docs: Iterable[int]) -> dict[str, Any]:
    docset = docs if isinstance(docs, frozenset | set) else set(docs)
    return {name: _one(data, agg, docset) for name, agg in aggs.items()}


def _one(data: _Data, agg: Any, docs: set[int] | frozenset[int]) -> Any:
    if isinstance(agg, Metric):
        return _metric(agg, data, docs)
    if isinstance(agg, Terms):
        return {"buckets": _terms(agg, data, docs)}
    if isinstance(agg, Range):
        return {"buckets": _ranges(agg, data, docs)}
    if isinstance(agg, Histogram | DateHistogram):
        return {"buckets": _histogram(agg, data, docs)}
    raise TypeError(f"not an aggregation: {agg!r}")


def _metric(agg: Metric, data: _Data, docs: set[int] | frozenset[int]) -> dict[str, Any]:
    values = data.values(agg.field)
    found = [values[d] for d in docs if d in values]
    if agg.op == "count":
        return {"value": len(found)}
    if agg.op == "cardinality":
        return {"value": len(set(found))}
    if agg.op == "stats":
        if not found:
            return {"count": 0, "min": None, "max": None, "avg": None, "sum": None}
        total = _sum(found)
        return {
            "count": len(found),
            "min": min(found),
            "max": max(found),
            "avg": _avg(found, total),
            "sum": total,
        }
    if not found:
        return {"value": None}
    if agg.op == "min":
        return {"value": min(found)}
    if agg.op == "max":
        return {"value": max(found)}
    total = _sum(found)
    return {"value": total if agg.op == "sum" else _avg(found, total)}


def _sum(values: list[Any]) -> Any:
    if isinstance(values[0], _dt.datetime):
        raise ValueError("sum and avg need numbers, not dates")
    return sum(values)


def _avg(values: list[Any], total: Any) -> float:
    return total / len(values)


def _bucket(data: _Data, key: Any, members: set[int], aggs: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"key": key, "doc_count": len(members)}
    out.update(_run(data, aggs, members))
    return out


def _terms(agg: Terms, data: _Data, docs: set[int] | frozenset[int]) -> list[dict[str, Any]]:
    if isinstance(data.field(agg.field), NUMERIC):
        groups: dict[Any, set[int]] = {}
        for d, value in data.values(agg.field).items():
            if d in docs:
                groups.setdefault(value, set()).add(d)
    else:
        groups = {key: members & docs for key, members in data.terms(agg.field).items()}
    ordered = sorted(
        ((key, members) for key, members in groups.items() if members),
        key=lambda item: (-len(item[1]), str(item[0])),
    )
    if agg.size is not None:
        ordered = ordered[: agg.size]
    return [_bucket(data, key, members, agg.aggs) for key, members in ordered]


def _ranges(agg: Range, data: _Data, docs: set[int] | frozenset[int]) -> list[dict[str, Any]]:
    values = data.values(agg.field)
    buckets = []
    for start, end in agg.ranges:
        members = {
            d
            for d in docs
            if d in values
            and (start is None or values[d] >= start)
            and (end is None or values[d] < end)
        }
        bucket = _bucket(data, f"{_text(start)}..{_text(end)}", members, agg.aggs)
        bucket["from"], bucket["to"] = start, end
        buckets.append(bucket)
    return buckets


def _histogram(
    agg: Histogram | DateHistogram, data: _Data, docs: set[int] | frozenset[int]
) -> list[dict[str, Any]]:
    values = data.values(agg.field)
    keyfn = _histogram_key(agg)
    groups: dict[Any, set[int]] = {}
    for d in docs:
        if d in values:
            groups.setdefault(keyfn(values[d]), set()).add(d)
    return [_bucket(data, key, groups[key], agg.aggs) for key in sorted(groups)]


def _histogram_key(agg: Histogram | DateHistogram) -> Callable[[Any], Any]:
    if isinstance(agg, Histogram):
        width = agg.interval
        return lambda value: math.floor(value / width) * width
    interval = agg.interval
    if isinstance(interval, _dt.timedelta):
        epoch = _dt.datetime(1970, 1, 1)
        return lambda value: epoch + interval * ((value - epoch) // interval)
    return _CALENDAR_KEYS[interval]


def _day(value: _dt.datetime) -> _dt.datetime:
    return _dt.datetime(value.year, value.month, value.day)


_CALENDAR_KEYS: dict[str, Callable[[_dt.datetime], _dt.datetime]] = {
    "day": _day,
    "week": lambda v: _day(v) - _dt.timedelta(days=v.weekday()),
    "month": lambda v: _dt.datetime(v.year, v.month, 1),
    "quarter": lambda v: _dt.datetime(v.year, 3 * ((v.month - 1) // 3) + 1, 1),
    "year": lambda v: _dt.datetime(v.year, 1, 1),
}


def _text(value: Any) -> str:
    if value is None:
        return "*"
    if isinstance(value, _dt.datetime | _dt.date):
        return value.isoformat()
    return str(value)


def aggregations_from_dict(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Build aggregations from plain data (for example a JSON request body).

    Each name maps to one aggregation type and its parameters, plus an
    optional ``aggs`` entry for sub-aggregations of a bucket aggregation::

        {
            "avg_price": {"avg": {"field": "price"}},
            "brands": {"terms": {"field": "brand", "size": 5},
                       "aggs": {"top": {"max": {"field": "price"}}}},
            "prices": {"range": {"field": "price",
                                 "ranges": [[null, 100], {"from": 100}]}},
            "sizes": {"histogram": {"field": "price", "interval": 50}},
            "months": {"date_histogram": {"field": "added", "interval": "month"}},
        }

    Range bounds that are ISO date strings become datetimes. A
    ``date_histogram`` interval is a calendar unit or a number of seconds.

    Args:
        spec: Name -> aggregation description.

    Returns:
        Name -> aggregation object, ready for :func:`aggregate`.

    Raises:
        ValueError: If an entry is malformed or names an unknown type.
    """
    return {name: _from_dict(name, body) for name, body in spec.items()}


_BUCKET_TYPES = ("terms", "range", "histogram", "date_histogram")


def _from_dict(name: str, body: Any) -> Any:
    if not isinstance(body, Mapping):
        raise ValueError(f"aggregation {name!r} must be an object")
    kinds = [key for key in body if key != "aggs"]
    if len(kinds) != 1:
        raise ValueError(f"aggregation {name!r} needs exactly one type, got {kinds}")
    kind = kinds[0]
    params = body[kind]
    if not isinstance(params, Mapping) or not isinstance(params.get("field"), str):
        raise ValueError(f"aggregation {name!r}: {kind} needs a 'field'")
    sub = body.get("aggs", {})
    if sub is None:
        sub = {}
    if sub and kind not in _BUCKET_TYPES:
        raise ValueError(f"aggregation {name!r}: a {kind} metric cannot have sub-aggregations")
    if not isinstance(sub, Mapping):
        raise ValueError(f"aggregation {name!r}: 'aggs' must be an object")
    children = aggregations_from_dict(sub)
    fieldname = params["field"]
    try:
        if kind in METRICS:
            return Metric(fieldname, kind)
        if kind == "terms":
            size = params.get("size", 10)
            if size is not None and (
                isinstance(size, bool) or not isinstance(size, int) or size < 1
            ):
                raise ValueError("size must be a positive integer or null")
            return Terms(fieldname, size=size, aggs=children)
        if kind == "range":
            return Range(fieldname, _ranges_from(params.get("ranges")), aggs=children)
        if kind == "histogram":
            interval = params.get("interval")
            if isinstance(interval, bool) or not isinstance(interval, int | float):
                raise ValueError("interval must be a number")
            if not math.isfinite(interval):
                raise ValueError("interval must be finite")
            return Histogram(fieldname, interval, aggs=children)
        if kind == "date_histogram":
            interval = params.get("interval")
            if isinstance(interval, int | float) and not isinstance(interval, bool):
                interval = _dt.timedelta(seconds=interval)
            if not isinstance(interval, str | _dt.timedelta):
                raise ValueError("interval must be a calendar unit or a number of seconds")
            return DateHistogram(fieldname, interval, aggs=children)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"aggregation {name!r}: {exc}") from None
    raise ValueError(f"aggregation {name!r}: unknown type {kind!r}")


def _ranges_from(ranges: Any) -> tuple[tuple[Any, Any], ...]:
    if not isinstance(ranges, list | tuple) or not ranges:
        raise ValueError("ranges must be a non-empty list")
    out = []
    for item in ranges:
        if isinstance(item, Mapping):
            start, end = item.get("from"), item.get("to")
        elif isinstance(item, list | tuple) and len(item) == 2:
            start, end = item
        else:
            raise ValueError(f"bad range {item!r}: use [from, to] or {{'from', 'to'}}")
        out.append((_bound(start), _bound(end)))
    return tuple(out)


def _bound(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return _dt.datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(f"bad range bound {value!r}: not a number or ISO date") from None
    return value


def to_json(value: Any) -> Any:
    """Return aggregation results as JSON-ready data (dates as ISO text).

    Args:
        value: The result of :func:`aggregate`, or a part of it.

    Returns:
        The same structure with datetimes converted to ISO strings.
    """
    if isinstance(value, Mapping):
        return {str(key): to_json(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [to_json(item) for item in value]
    if isinstance(value, _dt.datetime | _dt.date):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value
