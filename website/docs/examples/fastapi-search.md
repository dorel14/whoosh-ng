---
title: "FastAPI Integration"
sidebar_position: 255
---

# FastAPI Integration

A complete, runnable FastAPI service exposing Whoosh‑NG search via HTTP.

## 1. Install

```bash
pip install whoosh-ng[api] fastapi uvicorn
```

## 2. Create the index

```python
# setup_index.py
import json
from whoosh import index
from whoosh.fields import Schema, TEXT, ID

schema = Schema(
    id=ID(stored=True, unique=True),
    title=TEXT(stored=True),
    content=TEXT,
)

ix = index.create_in("docs_index", schema)

with ix.writer() as w:
    for doc in json.load(open("documents.json")):
        w.add_document(
            id=doc["id"],
            title=doc["title"],
            content=doc["content"],
        )
    w.commit()
```

## 3. REST API Service

```python
# main.py
from fastapi import FastAPI, Query
from typing import Optional
from whoosh import index
from whoosh.qparser import QueryParser
from whoosh_fastapi import create_app

ix = index.open_dir("docs_index")

# Option A: Use the helper
app = create_app(ix, prefix="/api/v1")

# Option B: Manual endpoints
# app = FastAPI(title="Document Search API", version="1.0.0")
#
# @app.get("/api/v1/health")
# async def health():
#     return {"status": "ok"}
#
# @app.post("/api/v1/search")
# async def search(q: str = Query(...), limit: int = 10):
#     with ix.searcher() as s:
#         parser = QueryParser("content", ix.schema)
#         results = s.search(parser.parse(q), limit=limit)
#         return {"hits": [dict(h) for h in results], "total": len(results)}
#
# @app.get("/api/v1/documents/{doc_id}")
# async def get_doc(doc_id: str):
#     with ix.searcher() as s:
#         from whoosh.query import Term
#         results = s.search(Term("id", doc_id))
#         if results:
#             return dict(results[0])
#         return {"error": "not found"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

## 4. Run the server

```bash
uvicorn main:app --reload --port 8000
```

## 5. Test the API

```bash
# Health check
curl http://localhost:8000/api/v1/health

# Search
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "python search"}'

# Get document by ID
curl http://localhost:8000/api/v1/documents/doc1
```

### Paging and score explanation

`POST /search` also accepts `offset` (hits to skip, `0` to `10000`, HTTP 422 otherwise; default `0`) and `explain` (default `false`). With `explain: true`, each hit gets an `explanation` key holding `SearchExplanation.to_dict()`: query terms after analysis, the BM25F score tree and the rank. Deep pages cost `offset + limit` hits.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "python search", "limit": 5, "offset": 5, "explain": true}'
```

### Term combination and searched fields

`POST /search` also accepts `group` (`"and"` by default: every term must match; `"or"`: any term matches, more matching terms score higher) and `fields` (fields searched by unprefixed terms; default every `TEXT` field). An invalid `group` or a field absent from the schema returns HTTP 422.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "red shoes", "group": "or", "fields": ["title"]}'
```

## 6. Bulk Indexing Endpoint

```python
# Add to main.py for dynamic indexing
from fastapi import FastAPI
from whoosh.writing import BufferedWriter

@app.post("/api/v1/index")
async def index_docs(docs: list[dict]):
    with BufferedWriter(ix, period=30, limit=50) as w:
        for doc in docs:
            w.add_document(**doc)
    return {"indexed": len(docs)}
```

## 7. Alternative: WhooshFastAPI Class

For more control, use the `WhooshFastAPI` class directly:

```python
from fastapi import FastAPI
from whoosh import index
from whoosh.fields import Schema, TEXT, ID
from whoosh.qparser import QueryParser
from whoosh_fastapi import WhooshFastAPI

app = FastAPI()

schema = Schema(title=TEXT(stored=True), content=TEXT)
ix = index.create_in("indexdir", schema)

api = WhooshFastAPI(ix)
api.register_search_endpoint("/search", "content")
api.register_index_endpoint("/documents", schema)
```

## 6b. Facets and aggregations in the search body

`POST /search` accepts four optional keys. Without any of `facets`, `filters`
or `aggs`, the answer is the plain one, with `facets` and `aggregations` set
to `null`.

| Key | Behaviour |
|---|---|
| `facets` | List of facet names to count: schema fields, or the facet auto-discovered from the field type (numeric fields give ranges of 100 from 0 to 1000) |
| `filters` | Facet name -> selected value or list of values (ORed). A range bucket is named by its key in the response, such as `"0..100"` |
| `disjunctive` | Default `true`: a filtered facet is counted without its own filter |
| `aggs` | Aggregations as JSON, see [Aggregations](../modern/aggregations.md#from-json). Computed over the query and all filters |

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "laptop", "limit": 2, "facets": ["brand"],
       "filters": {"brand": "acme"},
       "aggs": {"price": {"stats": {"field": "price"}}}}'
```

The response adds `facets` (name -> value -> count) and `aggregations`.
`offset` applies to the hits only. An unknown facet or filter name, a filter
that is not a bucket, or an invalid aggregation answers
`400 {"error": {"code": "invalid_facets", "message": ...}}`. See the
[e-commerce example](ecommerce-search.md) for a complete case.

## 6c. Sorting and query limits

`POST /search` accepts `sort`, a list such as `[{"field": "price", "reverse": false}]`. Only sortable fields are allowed (422 otherwise). It works with facets too.

`create_app(..., query_limits=None)`: off by default. Pass `QueryLimits()` (see [SearchApplication](../modern/search-application.md)) and `/search` (plain and faceted) and `/hybrid-search` answer `400 {"error": {"code": "query_too_costly", ...}}` for a query that goes over a limit, such as a leading wildcard.

```python
from whoosh_fastapi import create_app
from whoosh_modern.searching.parsing import QueryLimits

api = create_app(ix, query_limits=QueryLimits())
```

## Key points

- `create_app()` from `whoosh_fastapi` provides `/health`, `/search`, `/autocomplete`, and `/suggest` endpoints.
- All blocking calls run off the event loop via `run_sync`.
- Each worker thread keeps one open searcher (`whoosh.searching.thread_local.ThreadLocalSearchers`, exposed as `app.state.searchers`), refreshed when the index changes and closed at shutdown. Searchers are not thread-safe, so they are never shared between threads. On Windows, call `app.state.searchers.close()` before deleting the index directory if the app is not shut down; after `close()` the app can no longer search (`RuntimeError`).
- Use `BufferedWriter` for high-throughput indexing via POST.
- `create_app(index, application=app)` also mounts `POST /hybrid-search` (BM25 + vector fusion with per-hit explanation); see [Hybrid Search](/modern/hybrid-search).
- `WhooshFastAPI` class offers per-endpoint registration for custom integrations.

## WebSocket autocomplete

Pass an ``AutocompleteProvider`` to ``create_app`` to enable the WebSocket
autocomplete endpoint. The client sends JSON messages with a ``q`` key and
receives ``{"suggestions": [...]}`` responses over a persistent connection.

```python
from whoosh_modern.autocomplete import EdgeNgramAutocomplete
from whoosh_fastapi import create_app

autocomplete = EdgeNgramAutocomplete(ix)
app = create_app(ix, prefix="/api/v1", autocomplete=autocomplete)
```

Client example using JavaScript:

```javascript
const ws = new WebSocket("ws://localhost:8000/api/v1/autocomplete/ws");
ws.onmessage = (event) => console.log(JSON.parse(event.data));
ws.send(JSON.stringify({ q: "pyth" }));
// {"suggestions": ["python", "pythagorean"]}

// Custom limit
ws.send(JSON.stringify({ q: "pyth", limit: 5 }));
// {"suggestions": ["python", "pythagorean", ...]} // up to 5 suggestions
```

When no autocomplete provider is configured, the endpoint returns an empty
suggestions list instead of raising.

## Security

Neither the REST API nor the admin UI is authenticated by default.

```python
from fastapi import Header, HTTPException
from whoosh_fastapi import create_app
from whoosh_admin import create_admin_app

def require_token(authorization: str = Header(default="")) -> None:
    if authorization != "Bearer s3cret":
        raise HTTPException(status_code=401)

api = create_app(ix, auth=require_token, max_limit=50)       # /health stays open
admin = create_admin_app(ix, auth=require_token, allow_write=False)
```

- `auth`: FastAPI dependency applied to every route (except `/health` for the API). `create_admin_app` emits a `UserWarning` when it is omitted.
- `allow_write`: admin endpoints that mutate state (synonyms) answer `403` unless `allow_write=True`.
- `max_limit` (default 100): `limit` outside `1..max_limit` or a query longer than 1000 characters returns `422`.
- `search_timeout` (default `10.0` s, `None` disables): the search runs in a worker thread under a `TimeLimitCollector`; on expiry the API answers `504` (no partial results).
- Errors on search/suggest use `{"error": {"code", "message"}}`: `400 invalid_query`, `503 index_unavailable` / `index_locked`, `504 search_timeout`, `500 internal_error` (details are logged, never returned).
- Bind to `127.0.0.1` (`uvicorn app:api --host 127.0.0.1`) unless a reverse proxy enforces access control.
