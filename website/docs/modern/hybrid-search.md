---
title: "Hybrid Search"
sidebar_position: 61
---

# Hybrid Search

> **Module:** `whoosh_modern.searching.hybrid`, `whoosh_fastapi`

Hybrid search runs a keyword search (BM25) and a vector search side by side, then fuses the two rankings into one. Keywords find exact terms, names and codes; vectors find documents that mean the same thing with other words. Together they cover both cases.

```
query ──► BM25 search ──────┐
                            ├─► fusion (weighted or rrf) ──► [reranker] ──► results
query ──► embedding ──► vector search ┘
```

## From Python

`SearchApplication.hybrid_search()` needs a vector provider. It embeds the query string when an embedding provider is set, or takes your own `query_vector`.

```yaml
vector:
  provider: numpy          # filled with the stored embeddings at build()

embedding:
  provider: fastembed
  model: BAAI/bge-small-en-v1.5
  source_field: content
  target_field: embedding
```

```python
from whoosh_modern import SearchApplication

app = SearchApplication(source=source, storage=storage, config=config)
app.build()

results = app.hybrid_search("python search", limit=5, alpha=0.4, method="weighted")
for r in results:
    print(r.rank, r.doc_id, r.score, r.bm25_score, r.vector_score)
```

`bm25_score` and `vector_score` are `0.0` when that search did not find the document, which is not the same as a real score of zero. `r.channels` tells them apart: it maps each stage that actually scored the document to a `ChannelScore(score, rank)`. Keys: `lexical`, `vector` and `sparse` when that search found the document, `fusion` always (the fused score and rank), and `rerank` when the reranker scored it (`r.score` is then the reranker score, the fused one stays in `channels["fusion"]`). Over HTTP each hit has the same data in `"channels": {"lexical": {"score": 1.82, "rank": 0}, ...}`.

| Option | Meaning |
|---|---|
| `limit` | Number of fused hits. |
| `method` | `"weighted"` (default): `alpha * bm25 + (1 - alpha) * vector` on min-max normalized scores (a list that did not return the document adds 0; when all scores of a list are equal, each counts 1). `"rrf"`: Reciprocal Rank Fusion, `sum(1 / (k + rank))`, which ignores score scales. |
| `alpha` | Weight of the text score in `"weighted"` mode, between 0 (vector only) and 1 (BM25 only). |
| `rrf_k` | Constant `k` of RRF (default 60). |
| `fields`, `group` | Fields searched by the unprefixed terms of the query, and `"and"` / `"or"` combination of the terms. |
| `expand` | Expand the text query, when a `query_expansion` block is configured. The vector search keeps the original query. |
| `query_vector` | Your own query vector instead of the embedding of the query. |

`filter` and `mask` restrict the vector leg too. The vector leg returns the `vector_k` nearest documents among those the `filter` accepts and the `mask` does not exclude, so a very selective filter (one tenant, one conversation) does not need a larger `vector_k`. With a VECTOR column the restriction applies before the nearest neighbours are selected. An external vector provider cannot see the filter: it is asked for more hits until `vector_k` of them pass, or until it has no more documents.

To re-score the best hybrid candidates with a cross-encoder, build a `HybridSearcher` with a `reranker` and use `rerank_top_n` and `rerank_min_score`; see [Reranking](./reranking.md). `SearchApplication(reranker=...)` or a `reranking:` config block does it for `hybrid_search()`: see [Reranking](./reranking.md).

The reranker reads the query as text. When you pass `HybridSearcher.search()` a parsed `Query` object, also pass the user's original text as `rerank_query=`. Without it, the reranker gets the query's terms joined by spaces, which loses stopwords, word order and stemming.

### Explaining the hits

`app.hybrid_search_explained(query, **options)` takes the same arguments and returns `(HybridResult, SearchExplanation)` pairs from a single search pass. Each `SearchExplanation` holds the text (BM25) score and rank, the BM25F score tree, the vector score and rank, the fusion with the share of each list, and the reranker stage when one ran. `to_dict()` gives plain JSON data. To explain one document, use `HybridSearcher.explain()` (see [Vector Search](./vector.md)).

### Paging

`hybrid_search(..., offset=n)` and `hybrid_search_explained(..., offset=n)` skip the first `n` fused hits. Ranks stay global: the first hit of page 2 has rank `n`. For vector search alone, see `SearchApplication.vector_search()` in [SearchApplication](./search-application.md).

Each `HybridResult` also has `docnum`: the document number in the searcher that ran the search, or `None` when the document is not in the lexical index. It lets you look up the document again (stored fields, matched terms) until the index changes.

## Over HTTP

Pass the built application to `create_app()` and the route `POST {prefix}/hybrid-search` appears. Without `application=`, the route does not exist (404) and nothing else changes.

```python
from whoosh_fastapi import create_app

api = create_app(app.index, application=app, auth=require_token)
```

The route has the same `auth`, `max_limit`, `search_timeout` and `metrics` behaviour as `/search`.

### Request

| Field | Type | Default | Notes |
|---|---|---|---|
| `q` | string | required | Not empty, at most 1000 characters. |
| `query_vector` | list of floats | none | Required when the application has no embedding provider. |
| `limit` | int | 10 | Between 1 and `max_limit`. |
| `alpha` | float | 0.5 | Between 0 and 1. |
| `method` | `"weighted"` or `"rrf"` | `"weighted"` | |
| `fields` | list of strings | all TEXT fields | Each must be an indexed field of the schema. |
| `group` | `"and"` or `"or"` | `"and"` | |
| `expand` | bool or null | null | Null follows the configured default. |
| `explain` | bool | false | Attach the full explanation to each hit. |
| `rerank` | bool or null | null | Null reranks when the application has a reranker; `false` skips it; `true` needs one. |
| `rerank_top_n` | int | config `top_n` | Greater than 0. Fused candidates sent to the reranker. |
| `offset` | int | 0 | At least 0. Fused hits to skip; the response echoes it. |
| `rerank_min_score` | float | config `min_score` | Drops the reranked hits scoring below it. |

```bash
curl -X POST http://localhost:8000/api/v1/hybrid-search \
  -H "Content-Type: application/json" \
  -d '{"q": "python search", "limit": 2, "method": "rrf", "explain": true}'
```

### Response

```json
{
  "hits": [
    {
      "id": "doc1",
      "score": 0.0327,
      "rank": 0,
      "bm25_score": 1.82,
      "vector_score": 1.0,
      "channels": {
        "lexical": {"score": 1.82, "rank": 0},
        "vector": {"score": 1.0, "rank": 0},
        "fusion": {"score": 0.0327, "rank": 0}
      },
      "fields": {"id": "doc1", "title": "python search"},
      "explanation": {
        "query": "python search",
        "doc_id": "doc1",
        "score": 0.0327,
        "rank": 0,
        "lexical": {"score": 1.82, "rank": 0},
        "vector": {"score": 1.0, "rank": 0},
        "fusion": {
          "method": "rrf",
          "score": 0.0327,
          "lexical_part": 0.0164,
          "vector_part": 0.0164,
          "params": {"rrf_k": 60}
        },
        "rerank": null,
        "lexical_tree": {"...": "BM25F score tree"}
      }
    }
  ],
  "total": 1,
  "limit": 2,
  "offset": 0,
  "method": "rrf"
}
```

`score` is the fused score and `rank` is 0-based. A hit found by one list only has a score of 0 and no rank (`null`) in the explanation of the other list. With `"weighted"`, `fusion` also gives `lexical_norm`, `vector_norm`, and in `params` the `alpha` and the score ranges used for normalization. `rerank` is `null` unless a reranker ran; with one, it shows whether the hit was reranked, its fused rank and score, and the final reranker score. See [Reranking](./reranking.md).

### Errors

Errors use the shape `{"error": {"code": ..., "message": ...}}`, except validation errors (FastAPI's `{"detail": ...}`).

| Status | Code | Cause |
|---|---|---|
| 422 | (detail) | Empty `q`, bad `method`, `rerank_top_n` of 0 or less, non-boolean `rerank`, `alpha` outside `[0, 1]`, bad `group`, `limit` outside `1..max_limit`, empty `query_vector` or `fields`, unknown or non-indexed field. |
| 400 | `vector_search_unavailable` | The application has no vector provider. |
| 400 | `rerank_unavailable` | `rerank` is true and the application has no reranker. |
| 400 | `query_vector_required` | No `query_vector`, and the application has no embedding provider. |
| 400 | `invalid_request` | The search rejected the request, such as a `query_vector` of the wrong size. |
| 400 | `query_too_costly` | `create_app(..., query_limits=QueryLimits())` is set and the query goes over a limit. |
| 503 | `index_unavailable` | The application is not built. |
| 504 | `search_timeout` | The search took longer than `search_timeout`. The text search stops at the deadline (it also gets checked after the query embedding), so the worker does not run on; the vector search and an embedding already started run to their end. |
| 500 | `internal_error` | Unexpected error (logged, never returned). |

## BM25 vs hybrid

Whether hybrid beats BM25 depends on the data and the embedding model, so measure it on your own queries with [Relevance Evaluation](./evaluation.md). A measured example is in `benchmark/results/sparse_scifact.json`: BEIR SciFact, BM25 against SPLADE and the fusion of both (a sparse learned model, not a dense one; see [Sparse retrieval](./sparse-retrieval.md)). Reproduce it with `benchmark/sparse_scifact_benchmark.py`. The dense BM25 + vector comparison script is `benchmark/hybrid_search_benchmark.py`.

## See also

- [Vector Search](./vector.md): vector providers and `HybridSearcher`
- [Reranking](./reranking.md): re-score the fused candidates
- [Search Application](./search-application.md): the application that owns the providers
- [FastAPI example](/examples/fastapi-search): the other routes of the HTTP app
