---
title: "Aggregations"
sidebar_position: 66
---

# Aggregations

`aggregate()` computes metrics (min, max, average, sum, count, stats,
distinct count) and buckets (terms, ranges, histograms, date histograms) over
every document matching a query. Buckets can nest sub-aggregations. Use it for
dashboards and analytics on top of a search; for plain counts with drill-down
filters see [Facets](facets.md).

> **Module:** `whoosh_modern.searching.aggregations`

## `aggregate(searcher, query, aggs)`

| Argument | Behaviour |
|---|---|
| `searcher` | A Whoosh `Searcher` |
| `query` | A query string (parsed against every `TEXT` field) or a `Query` |
| `aggs` | Mapping name -> aggregation spec |

It returns a dict name -> result. Every spec is a frozen dataclass.

| Spec | Parameters | Result |
|---|---|---|
| `Metric(field, op)` | `op` in `METRICS`: `min`, `max`, `avg`, `sum`, `count`, `stats`, `cardinality` | `{"value": ...}` (`None` when no document has a value) |
| `Metric(field, "stats")` | | `{"count", "min", "max", "avg", "sum"}` (`count` is 0 and the rest `None` when empty) |
| `Terms(field, size=10, aggs={})` | `size=None` keeps all buckets | `{"buckets": [...]}`, most frequent first (ties by key as text) |
| `Range(field, ranges, aggs={})` | `ranges`: tuple of `(from, to)`, `from <= value < to`, `None` leaves a side open | `{"buckets": [...]}` in the order given |
| `Histogram(field, interval, aggs={})` | `interval` > 0 | `{"buckets": [...]}` keyed by lower bound, ascending |
| `DateHistogram(field, interval, aggs={})` | see below | `{"buckets": [...]}` keyed by start datetime, ascending |

`count` counts the documents that have a value; `cardinality` counts distinct
values.

```python
import datetime as dt

from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.searching.aggregations import (
    DateHistogram, Histogram, Metric, Range, Terms, aggregate,
)

schema = Schema(
    sku=ID(stored=True, unique=True),
    name=TEXT(stored=True),
    brand=KEYWORD(stored=True),
    price=NUMERIC(int, sortable=True),
    rating=NUMERIC(float, sortable=True),
    added=DATETIME(sortable=True),
)
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(sku="p1", name="laptop pro", brand="acme", price=900,
                   rating=4.5, added=dt.datetime(2024, 1, 5))
    w.add_document(sku="p2", name="laptop air", brand="acme", price=450,
                   rating=4.0, added=dt.datetime(2024, 1, 20))
    w.add_document(sku="p3", name="laptop gamer", brand="zeta", price=1500,
                   added=dt.datetime(2024, 3, 1))
    w.add_document(sku="p4", name="laptop bag", brand="zeta", price=40,
                   rating=3.0, added=dt.datetime(2025, 6, 1))

with ix.searcher() as s:
    out = aggregate(s, "laptop", {
        "price": Metric("price", "stats"),
        "brands": Terms("brand", aggs={"avg": Metric("price", "avg")}),
        "bands": Range("price", ((None, 100), (100, 1000), (1000, None))),
        "h": Histogram("price", 500),
        "per_year": DateHistogram("added", "year"),
    })

out["price"]   # {"count": 4, "min": 40, "max": 1500, "avg": 722.5, "sum": 2890}
out["brands"]["buckets"][0]
# {"key": "acme", "doc_count": 2, "avg": {"value": 675.0}}
```

## From JSON

`aggregations_from_dict(spec)` builds the specs from plain data, in an
Elasticsearch-like shape: each name maps to one type and its parameters, plus
an optional `aggs` for the sub-aggregations of a bucket aggregation.

```python
from whoosh_modern.searching.aggregations import (
    aggregate, aggregations_from_dict, to_json,
)

aggs = aggregations_from_dict({
    "avg_price": {"avg": {"field": "price"}},
    "brands": {"terms": {"field": "brand", "size": 5},
               "aggs": {"top": {"max": {"field": "price"}}}},
    "bands": {"range": {"field": "price", "ranges": [[None, 100], {"from": 100}]}},
    "steps": {"histogram": {"field": "price", "interval": 500}},
    "months": {"date_histogram": {"field": "added", "interval": "month"}},
})
with ix.searcher() as s:
    out = to_json(aggregate(s, "laptop", aggs))
```

| Type | Parameters |
|---|---|
| `min`, `max`, `avg`, `sum`, `count`, `stats`, `cardinality` | `field` |
| `terms` | `field`, `size` (default `10`, `null` keeps all) |
| `range` | `field`, `ranges`: list of `[from, to]` or `{"from", "to"}`; `null` leaves a side open |
| `histogram` | `field`, `interval` (number) |
| `date_histogram` | `field`, `interval`: calendar unit (`day`, `week`, `month`, `quarter`, `year`) or a number of seconds |

- Range bounds given as ISO date strings become datetimes.
- Only `terms`, `range`, `histogram` and `date_histogram` accept `aggs`.
- A malformed entry (not an object, zero or several types, missing `field`,
  unknown type, bad `size`, `interval` or `ranges`) raises `ValueError`
  naming the aggregation.

`to_json(value)` converts a result into JSON-ready data: datetimes and dates
become ISO strings, tuples become lists, keys become text, and non-finite
floats become `None`. `FacetedResults.to_dict()` applies it for you.

## Bucket results

Each bucket is `{"key": ..., "doc_count": n, <name>: <sub-result>, ...}`: the
sub-aggregations given in `aggs` appear under their own names, computed over
the documents of that bucket only. Sub-aggregations can be buckets too:

```python
aggregate(s, "laptop", {
    "brands": Terms("brand", aggs={"years": DateHistogram("added", "year")}),
})
```

`Range` buckets also carry `"from"` and `"to"` (the bounds as given, `None` if
open). Their key is `"start..end"` with `*` for an open side, for example
`"*..100"`, `"100..1000"`, `"1000..*"`. Date bounds are written in ISO format.

With `Histogram("price", 500)` a value of 900 falls in the bucket keyed `500`
(`floor(value / interval) * interval`).

## Date intervals

`DateHistogram.interval` is one of:

| Value | Bucket start |
|---|---|
| `"day"` | Midnight of the day |
| `"week"` | Midnight of the Monday of the week |
| `"month"` | First day of the month |
| `"quarter"` | First day of January, April, July or October |
| `"year"` | 1 January |
| `timedelta` | Fixed-width buckets counted from 1970-01-01 (must be positive) |

## Field requirements

- Numbers and dates are read from the field's column: declare the field with
  `sortable=True`. `stored=True` also works as a slower fallback (read from
  the stored fields).
- `Terms` on a text, keyword or ID field reads the postings, so any indexed
  field works. A multi-valued keyword (`tags="new sale"`) puts the document in
  one bucket per term. `Terms` on a numeric field reads its column.
- Documents without a value are skipped, not counted as 0: they are absent
  from `count`, `avg`, `min`, `max`, the buckets and the stats.
- `min`, `max`, `count` and `cardinality` also work on dates. `sum` and `avg`
  on dates raise `ValueError`.

## Errors

| Error | Cause |
|---|---|
| `ValueError` | Unknown field; field with neither a column nor `stored=True` where values are needed; `sum`/`avg` on dates; invalid spec (`op` not in `METRICS`, `interval <= 0`, unknown calendar interval, non-positive `timedelta`) |
| `TypeError` | An aggregation that is not a `Metric`, `Terms`, `Range`, `Histogram` or `DateHistogram` (for example the string `"min"`) |

## Performance

On 100,000 documents, five aggregations (stats, avg, terms with a nested avg,
histogram, month date histogram) took about 750 ms over all documents and
350 ms over a query matching about 33,000 of them (single machine,
indicative). Columns are loaded once per field and shared by all aggregations
of a call.

## Core fix: sortable numeric fields

Aggregations rely on sortable numeric columns, and two defects there are
fixed: `NUMERIC(float, sortable=True)` used to raise `struct.error` on the
first document, and an explicit `default` on a sortable integer field (for
example `default=-1`) was not converted. Both now work.
