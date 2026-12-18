---
title: "Facets"
sidebar_position: 65
---

# Facets

Whoosh-NG provides a modern `FacetManager` that auto-discovers facetable
fields from a Whoosh `Schema` and supports manual overrides. All facets
produced are genuine core `FacetType` instances usable directly as
`groupedby=` arguments in `searcher.search()`.

> **Module:** `whoosh_modern.facets`
> **Version:** 3.0.0

## Quickstart

```python
from whoosh.fields import Schema, TEXT, NUMERIC, DATETIME
from whoosh_modern.facets import FacetManager

schema = Schema(
    title=TEXT(stored=True),
    category=TEXT(sortable=True),
    price=NUMERIC(),
    published=DATETIME(),
)

manager = FacetManager(schema)
facets = manager.get_facets()

# Use directly in search
with ix.searcher() as searcher:
    results = searcher.search("query", groupedby=facets)
```

## Auto-discovery rules

`FacetManager` inspects each field type and proposes a default facet:

| Whoosh field type | Facet produced |
|-------------------|----------------|
| `TEXT`, `KEYWORD`, `BOOLEAN`, `ID` | `TermsFacet` |
| `NUMERIC` | `RangeFacet` |
| `DATETIME` | `DateRangeFacet` |

Defaults:
- `TermsFacet` uses `limit=100`
- `RangeFacet` spans `0` to `1000` with `gap=100`
- `DateRangeFacet` spans `1970-01-01` to `2100-01-01` with `gap=365 days`

## TermsFacet

`TermsFacet` is a thin subclass of core `whoosh.sorting.FieldFacet` that
accepts the legacy `limit` and `name` keyword arguments for backward
compatibility.

```python
from whoosh_modern.facets import TermsFacet

facet = TermsFacet("category", limit=50, name="Category")
```

## Manual overrides

```python
manager.set_manual_override("price", {
    "type": "range",
    "start": 0,
    "end": 1000,
    "gap": 100,
})

manager.set_manual_override("category", {
    "type": "terms",
    "limit": 50,
})
```

Manual overrides take precedence over auto-discovered facets.

## Inspection

```python
manager.is_facetable("category")          # True
config = manager.get_facet_config("category")  # {"type": "terms", "limit": 50}
all_configs = manager.get_all_facet_configs()
stats = manager.get_facet_stats()
# {
#   "total_fields": 4,
#   "auto_discovered_facets": 2,
#   "manual_overrides": 1,
#   "total_facets_configured": 3,
#   "facet_fields": ["category", "price", ...]
# }
```

## Constructor config and configured fields

The `config` mapping passed to `FacetManager(schema, config=...)` is applied
as manual overrides (it used to be ignored):

```python
import datetime as dt

manager = FacetManager(
    schema,
    config={
        "published": {
            "type": "date_range",
            "start": dt.datetime(2024, 1, 1),
            "end": dt.datetime(2026, 1, 1),
            "gap": dt.timedelta(days=366),
        }
    },
)
```

When facets are built from a `WhooshNGConfig` (`FacetEngine`), the configured
field type decides the facet type: numeric fields give `range`, datetime
fields give `date_range`, and every other type gives `terms`.

## Faceted search

`faceted_search` runs a query, narrows it with the selected facet values
(drill-down) and counts the values of each requested facet over **every**
matching document, not only the hits returned.

> **Module:** `whoosh_modern.searching.faceted`

The examples use these documents (`sku`, `name`, `brand`, `kind`, `price`):

| sku | name | brand | kind | price |
|-----|------|-------|------|-------|
| p1 | laptop pro | acme | pc | 900 |
| p2 | laptop air | acme | pc | 450 |
| p3 | laptop gamer | zeta | pc | 1500 |
| p4 | laptop bag | zeta | bag | 40 |
| p5 | phone case | acme | case | 15 |

```python
from whoosh_modern.searching.faceted import faceted_search

with ix.searcher() as searcher:
    res = faceted_search(
        searcher, "laptop", facets=["brand", "kind"], limit=1
    )
    len(res.hits)   # 1: only the top `limit` hits
    res.total       # 4: documents matching the query and every filter
    res.facets
    # {"brand": {"acme": 2, "zeta": 2}, "kind": {"pc": 3, "bag": 1}}
```

| Parameter | Behaviour |
|-----------|-----------|
| `searcher` | A Whoosh `Searcher`. |
| `query` | A query string (parsed against every `TEXT` field) or a `Query`. |
| `facets` | Facet names (schema fields, or facets configured in `facet_manager`) or a mapping name -> core facet object. Default `()`. |
| `filters` | Facet name -> selected value, or list of values. Default `None`. |
| `facet_manager` | Optional `FacetManager` resolving facet names. |
| `disjunctive` | Default `True`, see below. |
| `limit` | Maximum number of hits, default `10`; `None` for all. Counts always cover every match. |
| `aggs` | Optional aggregations (name -> object, see [Aggregations](aggregations.md)), computed over the documents matching the query **and every filter**. Default `None`. |
| `**kwargs` | Passed on to `Searcher.search` (`sortedby`, `terms`...). |

With `SearchApplication` (after `build()`), `app.faceted_search(query, ...)`
takes the same arguments except `searcher` and `facet_manager`. Names are
resolved with `app.facet_manager`, built on first use: fields marked
`faceted` in the configuration use their configured facet, the others use the
facet auto-discovered from their type.

```python
res = app.faceted_search("laptop", facets=["brand"], filters={"brand": "zeta"})
res.facets  # {"brand": {"acme": 2, "zeta": 2}}
```

### Filters

A filter value is a field term for a field facet, or a bucket key for a range
facet. A range bucket can be given as the tuple `(0, 100)` or as its JSON key
`"0..100"` (the form `to_dict()` and the HTTP API return). A list of values for
one filter is ORed; different filters are ANDed.
A filter on a name that is not in `facets` filters on that field without
counting it.

```python
from whoosh import sorting

with ix.searcher() as searcher:
    # Single value
    res = faceted_search(searcher, "laptop", facets=["brand"], filters={"kind": "pc"})
    res.facets["brand"]   # {"acme": 2, "zeta": 1}
    res.filters           # {"kind": ["pc"]}

    # Several values: pc OR bag
    res = faceted_search(searcher, "laptop", facets=["brand"], filters={"kind": ["pc", "bag"]})
    res.total             # 4

    # Range bucket: the key is the (start, end) tuple
    price = sorting.RangeFacet("price", 0, 2000, 500)
    res = faceted_search(searcher, "laptop", facets={"price": price})
    res.facets["price"]   # {(0, 500): 2, (500, 1000): 1, (1500, 2000): 1}
    res = faceted_search(
        searcher,
        "laptop",
        facets={"price": price, "brand": sorting.FieldFacet("brand")},
        filters={"price": (0, 500)},
    )
    res.facets["brand"]   # {"acme": 1, "zeta": 1}
```

### Disjunctive counting

By default (`disjunctive=True`) a filtered facet is counted without its own
filter, so its other values stay selectable (like a shop's "brand" list).
The other facets are counted within all the filters. With
`disjunctive=False`, every facet is counted within all the filters.

```python
faceted_search(searcher, "laptop", facets=["kind"], filters={"kind": "pc"})
# facets["kind"] == {"pc": 3, "bag": 1}

faceted_search(
    searcher, "laptop", facets=["kind"], filters={"kind": "pc"}, disjunctive=False
)
# facets["kind"] == {"pc": 3}
```

### Results

`FacetedResults` holds:

- `hits`: the top `limit` hits, best first.
- `total`: documents matching the query and every filter.
- `results`: the Whoosh `Results` of the filtered query.
- `facets`: facet name -> value -> count. Values are ordered by count
  descending, then by value; range facets are keyed by `(start, end)`.
- `filters`: the applied filters, as name -> list of values.
- `aggregations`: results of `aggs`, name -> result (`{}` when none were asked).

`to_dict()` returns JSON-ready data with `total`, `hits` (`docnum`, `score`,
`fields`), `facets`, `filters` and `aggregations`. Range keys `(start, end)` become
`"start..end"` and dates use ISO format (aggregation results go through
`to_json`, see [Aggregations](aggregations.md#from-json)).

```python
import json

data = res.to_dict()
json.dumps(data)
```

### Aggregations next to the facets

```python
from whoosh_modern.searching.aggregations import aggregations_from_dict

aggs = aggregations_from_dict({"price": {"stats": {"field": "price"}}})
with ix.searcher() as searcher:
    res = faceted_search(
        searcher, "laptop", facets=["brand"], filters={"brand": "zeta"}, aggs=aggs
    )
    res.facets["brand"]            # {"acme": 2, "zeta": 2} (disjunctive)
    res.aggregations["price"]      # stats of the 2 zeta laptops
```

Aggregations always follow the query and **all** filters, whatever
`disjunctive` is. A full walk-through is in the
[e-commerce example](../examples/ecommerce-search.md).

### Errors

- `ValueError`: a facet or filter name is neither a configured facet nor a
  schema field, or a range filter value is not a bucket of its facet.
- `TypeError`: `groupedby` is passed (`faceted_search` counts its facets
  itself).

## See Also

- [Storage Providers](/modern/storage-providers) — Persisting faceted indexes
- [Provider Integration](/modern/provider-integration) — Full pipeline guide
