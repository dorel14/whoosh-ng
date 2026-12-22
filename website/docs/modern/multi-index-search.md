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

## Filters

`filter` keeps only the documents that match it, and `mask` leaves out the documents that match it. Each one takes either a single query, applied to every index, or a mapping of index name to query, so each index gets its own filter:

```python
from whoosh.query import Term

results = searcher.search(
    "iphone",
    filter={"products": Term("in_stock", "yes")},  # docs is not filtered
    mask={"docs": Term("status", "draft")},
)
```

An index missing from the mapping is not filtered. An unknown index name raises `KeyError`. A single query is applied as is: an index without its field returns no hits.

## Results

Each `MultiHit` has `index`, `docnum`, `score` (fused), `raw_score`, `rank` (global, from 0), `index_rank` and `fields` (a copy of the stored fields, readable after the searchers close). `MultiResults` is iterable and has `counts`, `total`, `errors`, `fusion` and `to_dict()` (JSON-ready).

## Errors and parallelism

- By default (`on_error="collect"`), an index that fails does not stop the search. Its exception is stored in `results.errors[name]`, and the other indexes are still returned. `on_error="raise"` re-raises the exception.
- `parallel=True` searches the indexes at the same time, one thread each. The results are the same as a sequential run.

## Explanations and facets

```python
results = multi.search("iphone", explain=True, facets=["brand"])
print(results[0].explanation)   # how its index computed raw_score
print(results.facets)           # {"brand": {"acme": 3, "zeta": 1}}
```

- `explain=True` attaches to each hit the [score explanation](../core/searching.md#explaining-a-score) of its raw score, computed in its own index. The explanation explains `raw_score`, not the fused score. It costs one extra matcher walk per hit, so leave it off in production queries.
- `facets` counts the values of each field over **every** matching document, not only the hits returned. The counts of all indexes are summed. An index without the field is left out of that field's counts. Values are sorted by count, then by value.
- `to_dict()` includes the facets and, when present, each hit's explanation.

## Default fields of a query string

`SearchApplication.search()` and `HybridSearcher.search()` now search a query string in every `TEXT` field of the schema, as `MultiIndexSearcher` does. Before, they searched only the first field in alphabetical order. The helpers live in `whoosh_modern.searching.parsing`:
- `default_search_fields(schema)` returns the `TEXT` fields, or every indexed field when there is none.
- `parse_query(query, schema, fields=None)` parses a string over those fields and returns query objects unchanged.

## Search Hub

`SearchHub` (`whoosh_modern.searching.hub`) keeps indexes under names, each with a default weight, and groups them into collections.

```python
from whoosh_modern.searching.hub import SearchHub

hub = SearchHub()
hub.register("products", products_ix, weight=2.0)
hub.register("tickets", tickets_app)
hub.auto_discover("indexes/")          # one index per subdirectory, named after it
hub.create_collection("crm", ["customers", "orders", "tickets"])

hub.search("john doe", collection="crm")
hub.search("iphone", indexes=["products", "docs"], weights={"docs": 3.0})
hub.search("iphone")                    # every registered index
```

- `register(name, target, weight=1.0, replace=False)`, `unregister(name)` (also removes the index from its collections), `names()`, `get(name)`, `weight(name)`.
- The hub keeps one open searcher per index and thread, refreshed when the index changes, and one thread pool for `parallel` searches. `close()` releases them when you are done with the hub (it stays usable: a later search opens them again).
- `create_collection(name, members, replace=False)`, `delete_collection(name)`, `collections()`.
- `auto_discover(directory, weight=1.0)` opens every subdirectory that holds an index and registers it under the subdirectory name. Names already registered are skipped, and so is an index that fails to open (the error is logged). Index files use pickle: only point it at directories you control.
- `search()` takes either `collection` or `indexes`, not both; without them it searches every index. `weights` override the registered defaults, and the other arguments (`fusion`, `per_index_limit`, `fields`, `parallel`, `on_error`, `explain`, `facets`) are passed on to `MultiIndexSearcher.search`.
- Unknown names raise `KeyError`.

## HTTP API

`whoosh_fastapi.create_hub_app` serves a hub over HTTP (extra `api`):

```python
import uvicorn
from whoosh_fastapi import create_hub_app

app = create_hub_app(hub, auth=require_api_key, max_limit=100, search_timeout=10.0)
uvicorn.run(app)
```

| Route | Description |
|---|---|
| `GET /api/v1/health` | `{"status": "ok"}`, no auth. |
| `GET /api/v1/indexes` | `{"indexes": {name: weight}, "collections": {name: [members]}}`. |
| `POST /api/v1/multi-search` | Body: `q`, `limit`, `fusion`, `indexes` or `collection`, `weights`, `per_index_limit`, `explain`, `facets`. Response: `hits`, `total`, `counts`, `errors`, `facets`, `fusion`. |

```bash
curl -X POST localhost:8000/api/v1/multi-search \
  -H 'Content-Type: application/json' \
  -d '{"q": "iphone", "collection": "catalog", "facets": ["brand"], "limit": 20}'
```

- `auth` is a FastAPI dependency applied to every route except `/health`, as in `create_app`.
- `limit` and `per_index_limit` must be between 1 and `max_limit`; a query longer than 1000 characters, or an unknown `fusion`, gives HTTP 422.
- Errors use the shape `{"error": {"code", "message"}}`: 404 `unknown_index` (unknown index or collection), 400 `invalid_request` (`collection` with `indexes`, negative weight), 504 `search_timeout`.
- An index that fails does not fail the request. `errors` gives its error code (`invalid_query`, `index_unavailable`, `index_locked`, `internal_error`); details go to the server log only.
- On timeout, the search thread is not interrupted: it finishes in the background.
