---
title: "Multi-Index Search"
sidebar_position: 265
---

# Multi-Index Search

`MultiIndexSearcher` (`whoosh_modern.searching.multi`) runs one query on several indexes, each with its own schema and analyzers, and merges the hits into one ranked list. A target is a Whoosh `Index` or a [`SearchApplication`](search-application.md).

```python
from whoosh_modern.searching.multi import MultiIndexSearcher

multi = MultiIndexSearcher({"products": products_ix, "docs": docs_ix, "tickets": tickets_app})
results = multi.search("iphone", limit=20, weights={"products": 2.0})

for hit in results:
    print(hit.index, hit.rank, hit.score, hit.raw_score, hit.fields)

results.counts   # {"products": 120, "docs": 45, "tickets": 3}: matches per index
results.total    # 168
```

## Query

- A query **string** is parsed separately for each index, over all its `TEXT` fields. `fields={"docs": ["title"]}` restricts the fields for one index.
- A **query object** (`Term("name", "iphone")`) is used as is. An index without that field returns no hits for it; this is not an error.
- `indexes=["products", "docs"]` searches a subset.

## Fusion

BM25 scores of different indexes are not comparable, because idf and average field lengths differ from one index to another. `fusion=` chooses how hits are merged:

| `fusion` | Score | When |
|---|---|---|
| `"rrf"` (default) | `weight / (rrf_k + rank)`, with the rank counted from 1 inside each index | Any mix of indexes, no tuning |
| `"minmax"` | Scores of each index scaled to `[0, 1]`, times the weight | When score gaps matter |
| `"raw"` | Raw score times the weight | Only for indexes built alike |

`weights={"products": 2.0}` favours an index (default 1.0). `rrf_k` (default 60) is set on the constructor. Ties are broken by index name, then rank inside the index.

`limit` caps the fused list (None for all). `per_index_limit` sets how many hits each index contributes (default `limit`).

## Results

Each `MultiHit` has `index`, `docnum`, `score` (fused), `raw_score`, `rank` (global, from 0), `index_rank` and `fields` (a copy of the stored fields, readable after the searchers close). `MultiResults` is iterable and has `counts`, `total`, `errors`, `fusion` and `to_dict()` (JSON-ready).

## Errors and parallelism

- By default (`on_error="collect"`), an index that fails does not stop the search. Its exception is stored in `results.errors[name]`, and the other indexes are still returned. `on_error="raise"` re-raises the exception.
- `parallel=True` searches the indexes at the same time, one thread each. The results are the same as a sequential run.

## Default fields of a query string

`SearchApplication.search()` and `HybridSearcher.search()` now search a query string in every `TEXT` field of the schema, as `MultiIndexSearcher` does. Before, they searched only the first field in alphabetical order. The helpers live in `whoosh_modern.searching.parsing`:
- `default_search_fields(schema)` returns the `TEXT` fields, or every indexed field when there is none.
- `parse_query(query, schema, fields=None)` parses a string over those fields and returns query objects unchanged.
