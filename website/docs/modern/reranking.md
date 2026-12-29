---
title: "Reranking"
sidebar_position: 61
---

# Reranking

Module: `whoosh_modern.reranking`
Version: 4.0.0

Whoosh-NG can re-score search results with a reranker. This guide explains what reranking does, how to install the default reranker, and how to plug it into hybrid search. It also shows how to write your own reranker.

## What Is Reranking?

A search runs in two stages:

1. **First stage (retrieval).** BM25 keyword search, or hybrid BM25 + vector search, quickly finds a list of candidate documents. It is fast, but it looks at query and document separately.
2. **Second stage (reranking).** A reranker reads the query and each candidate document together and gives each pair a relevance score. It understands meaning better, so the order it produces is usually more accurate.

```
Query ──► First stage (BM25 / hybrid) ──► top N candidates ──► Reranker ──► best results
```

Reranking is slower than the first stage, because the model runs once per candidate. Use it on a few dozen candidates, not on the whole index. A typical setup retrieves 20 to 50 candidates and returns the best 5 or 10.

Use reranking when:

- the first-stage results contain the right answer, but not at the top;
- queries are phrased in natural language and the wording of the documents differs from the query;
- you can accept some extra latency per query.

Skip it when you need the lowest possible latency, or when the first-stage ranking is already good enough.

## Installation

The default reranker uses the `libembedding-ng` package (import name `libembedding`). It runs on the CPU and does not need PyTorch. Install it with the `libembedding` extra:

```bash
pip install whoosh-ng[libembedding]
```

The model `BAAI/bge-reranker-base` is downloaded on first use and cached. Nothing is loaded at import time.

## Quick Start

`LibEmbeddingReranker` scores a list of strings against a query. `rerank()` returns the best matches first:

```python
from whoosh_modern.reranking import LibEmbeddingReranker

docs = [
    "Sourdough bread needs a long, slow fermentation to develop flavour.",
    "Quick weeknight pasta with garlic, olive oil and chilli.",
    "How to proof yeast dough in a warm kitchen.",
]

with LibEmbeddingReranker() as reranker:
    results = reranker.rerank("how do I make bread rise", docs, top_k=2)

print(results)
# [(0, -2.3195...), (2, -2.7309...)]   <- (input_index, score), highest score first
for index, score in results:
    print(f"{score:.4f}", docs[index])
# -2.3195 Sourdough bread needs a long, slow fermentation to develop flavour.
# -2.7310 How to proof yeast dough in a warm kitchen.
```

`rerank()` returns a list of `(input_index, score)` tuples:

- `input_index` is the position of the document in the list you passed in, so you can map results back to your own data.
- `score` is a float. Higher means more relevant. The values from the default model are raw model outputs, so they can be negative; compare them only within one call.
- The list is sorted by descending score. Ties keep the input order.
- `top_k` limits the output to the best `k` results. `None` (the default) keeps all of them.
- An empty document list returns `[]` without loading the model.

The `with` block closes the model when you are done. You can also call `reranker.close()` yourself.

## Reranking Hybrid Search Results

Reranking is most useful after hybrid search. `HybridSearcher` fuses BM25 and vector results; the reranker then re-scores the top fused candidates.

First, build an index. Each document needs an `id` field and a stored `content` TEXT field. The reranker reads the text from `content`:

```python
import os

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.vector.numpy_provider import NumpyProvider

os.makedirs("recipes_index", exist_ok=True)
schema = fields.Schema(
    id=fields.ID(stored=True, unique=True),
    content=fields.TEXT(stored=True),
)
ix = create_in("recipes_index", schema)

articles = {
    "a1": "Sourdough bread needs a long, slow fermentation to develop flavour.",
    "a2": "Quick weeknight pasta with garlic, olive oil and chilli.",
    "a3": "How to proof yeast dough in a warm kitchen for a soft bread crumb.",
    "a4": "Baking bread at home: flour, water, salt and patience.",
    "a5": "Ten minute salad dressings for summer lunches.",
}
with ix.writer() as writer:
    for doc_id, text in articles.items():
        writer.add_document(id=doc_id, content=text)

# Vectors come from your embedding model; these values are placeholders.
vectors = {
    "a1": [0.9, 0.1, 0.0],
    "a2": [0.0, 0.2, 0.9],
    "a3": [0.8, 0.3, 0.1],
    "a4": [0.7, 0.2, 0.2],
    "a5": [0.1, 0.9, 0.1],
}
provider = NumpyProvider()
provider.add(list(vectors.items()))
```

Then create the searcher with a reranker and run a search:

```python
from whoosh_modern.reranking import LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher

with ix.searcher() as searcher, LibEmbeddingReranker() as reranker:
    hs = HybridSearcher(
        searcher,
        provider,
        id_field="id",
        reranker=reranker,
        rerank_field="content",
    )
    results = hs.search(
        "warm bread kitchen",
        query_vector=[1.0, 0.0, 0.0],  # embedding of the query
        limit=5,
        rerank_top_n=20,
        vector_k=20,
    )
    for r in results:
        print(r.rank, r.doc_id, round(r.score, 3), r.fields["content"])
```

### How the Candidate Count Works

- Fusion fetches `max(limit, rerank_top_n)` candidates from BM25. With `rerank_top_n=None` (the default), the reranker sees `limit` candidates.
- `vector_k` is not widened automatically. Set it to at least `rerank_top_n` if you want the vector side to contribute as many candidates as the reranker sees.
- Candidates without text in `rerank_field` are not sent to the reranker. They stay after the reranked results, in their fused order.
- The final list is cut to `limit`.

### What Changes in the Results

- `score` is replaced by the reranker score for the reranked results. The scale is the reranker's, not the fused score's.
- `rank` is recomputed: `0` is the best result, then `1`, and so on.
- `bm25_score` and `vector_score` keep their values from the first stage. Use them to see why a document was found.

Set `rerank_top_n` to the number of candidates you want the reranker to read. Results beyond it are not reranked.

### Dropping Weak Candidates

Pass `rerank_min_score=<float>` to `search()` or `explain()` to drop the reranked candidates whose reranker score is below that value. Candidates that were not reranked (no text in `rerank_field`, or beyond `rerank_top_n`) are kept. The reranker score scale depends on the model, so pick the threshold by looking at real scores.

```python
results = hybrid.search("bread", vector, limit=10, rerank_top_n=30, rerank_min_score=0.0)
```

`HybridSearcher.search()` and `explain()` also take `group="or"` and `fields=[...]` for string queries (default: `"and"` over every `TEXT` field).

## Reranking from `SearchApplication`

`SearchApplication` accepts any `BaseReranker` and applies it in `hybrid_search()` and `hybrid_search_explained()`:

```python
from whoosh_modern import SearchApplication
from whoosh_modern.reranking import LibEmbeddingReranker

app = SearchApplication(
    source=source,
    storage=storage,
    vector_provider=vector_provider,
    embedding_provider=embedder,
    reranker=LibEmbeddingReranker("BAAI/bge-reranker-base"),
    rerank_field="content",   # stored field given to the reranker (default "content")
)
app.build()

app.hybrid_search("bread", limit=10, rerank_top_n=30, rerank_min_score=0.0)
app.hybrid_search("bread", rerank=False)   # skip the reranker for this call
print(app.reranker)                        # read-only property
```

`rerank=True` raises `ValueError` when the application has no reranker. The `SearchExplanation` of each hit carries the rerank stage (`explanation.rerank`: reranked or not, fused rank and score, final score).

### The `reranking:` config block

With `ConfigEngine`, a `reranking` block builds the reranker (needs `pip install whoosh-ng[libembedding]`; the build raises an `ImportError` naming that extra otherwise). The model loads on the first search.

```yaml
reranking:
  provider: libembedding          # only provider for now
  model: BAAI/bge-reranker-base
  batch_size: 16                  # optional
  max_length: 512                 # optional
  quantization: int8              # optional, forwarded to libembedding
  threads: 0                      # optional, 0 = usable physical cores
  backend: llamacpp               # optional
  field: content                  # stored field given to the reranker
  top_n: 30                       # default rerank_top_n
  min_score: 0.0                  # default rerank_min_score
  cache: true                     # CachingReranker, backend of the `cache:` block (memory if none)
  chunk:                          # ChunkedReranker for long documents
    max_words: 256
    overlap: 32
    aggregate: max                # max | mean
```

Unknown keys and out-of-range values are rejected by the configuration validation. A call can override `top_n` and `min_score` with `rerank_top_n=` and `rerank_min_score=`. When both `cache` and `chunk` are set, the window scores are cached.

Over HTTP, `POST /hybrid-search` takes `rerank`, `rerank_top_n` and `rerank_min_score`; see [Hybrid Search](./hybrid-search.md).

## Writing Your Own Reranker

Subclass `BaseReranker` and implement `score()`. It receives the query and a sequence of document texts, and must return one float per document, in the same order as the input. Higher means more relevant.

`rerank()`, `top_k`, sorting and the context manager come from the base class. You only write `score()`.

This toy reranker counts how many distinct query words appear in each document:

```python
import re
from collections.abc import Sequence

from whoosh_modern.reranking import BaseReranker


class KeywordOverlapReranker(BaseReranker):
    """Score = number of distinct query words found in the document."""

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        query_words = set(re.findall(r"\w+", query.lower()))
        scores = []
        for doc in documents:
            doc_words = set(re.findall(r"\w+", doc.lower()))
            scores.append(float(len(query_words & doc_words)))
        return scores


with KeywordOverlapReranker() as reranker:
    docs = [
        "Quick weeknight pasta with garlic and chilli.",
        "Sourdough bread needs slow fermentation and a warm kitchen.",
        "Bread flour versus pastry flour: which one for bread?",
    ]
    print(reranker.rerank("warm bread kitchen", docs))
    # [(1, 3.0), (2, 1.0), (0, 0.0)]
    print(reranker.rerank("warm bread kitchen", docs, top_k=1))
    # [(1, 3.0)]
```

Rules for `score()`:

- Return exactly `len(documents)` values. `rerank()` raises `ValueError` otherwise.
- Return floats. Higher is more relevant.
- Do not change the order of the input; the base class maps scores back to input indexes.

If your reranker holds resources such as a model or a connection, override `close()` to release them. `close()` is a no-op by default. Using the reranker in a `with` block calls `close()` on exit.

Pass your reranker to `HybridSearcher` exactly like `LibEmbeddingReranker`:

```python
hs = HybridSearcher(searcher, provider, id_field="id", reranker=KeywordOverlapReranker())
```

## Batching

`LibEmbeddingReranker.score()` sends all documents to the model in one native `rerank` call, never one call per document. The model batches them internally: the `batch_size` argument (default 256) is forwarded to `libembedding.Reranker`. Scores from one batched call match single-document calls (tolerance 1e-4), so batching never changes the ranking.

## Caching Scores Across Workers

`libembedding` has a native `cache_size` option, but that cache lives inside one process. `CachingReranker` wraps any reranker and stores each `(query, document)` score in a `CacheBackend`. Use it to share scores between worker processes (with `RedisCacheBackend`) or to expire them with a TTL.

```python
from whoosh_modern.cache.memory import MemoryCacheBackend
from whoosh_modern.reranking import CachingReranker, LibEmbeddingReranker

reranker = CachingReranker(
    LibEmbeddingReranker(),
    MemoryCacheBackend(),
    namespace="rerank:bge-base:",  # include the model name
    ttl=3600,
)
```

The key is the namespace plus `sha256(query + "\0" + document)`. Scores are looked up in one batch (`get_many` when the backend has it). Only the misses go to the wrapped reranker, in a single call, and are then stored. Scores come back in input order. `close()` closes the wrapped reranker, not the backend.

## Long Documents

Cross-encoders cut their input at a fixed length, so a relevant passage at the end of a long document can be missed. `ChunkedReranker` splits each document into overlapping word windows, scores all windows of all documents in one call to the wrapped reranker, and combines the window scores per document.

```python
from whoosh_modern.reranking import ChunkedReranker, LibEmbeddingReranker

reranker = ChunkedReranker(LibEmbeddingReranker(), max_words=256, overlap=32, aggregate="max")
```

- `max_words` is the window size in words. `overlap` is the number of words two windows share and must be lower than `max_words`.
- `aggregate="max"` keeps the best window, which suits "one passage answers the query". `"mean"` averages the windows.
- Documents with at most `max_words` words are scored unchanged.
- It costs one model pass per window, so keep `rerank_top_n` small.

Combine both wrappers when needed: `CachingReranker(ChunkedReranker(...), ...)` caches whole-document scores.

## Thread Pools: Not Needed

We measured whether splitting a batch across threads speeds things up. With `BAAI/bge-reranker-base` on an 8-CPU machine, 50 documents of about 200 words took 22.1 to 23.5 s in one call, 22.8 to 27.0 s split in 2 chunks on a `ThreadPoolExecutor`, and 22.5 to 24.0 s split in 4 chunks. The native call already uses the CPU threads (`threads`), so a Python thread pool gives no gain and no such option exists. To use more CPU, raise `threads`; to scale out, run several processes and share scores with `CachingReranker`.

## Performance Tips

- **Keep `rerank_top_n` small.** Each candidate costs one model pass. Start with 20 to 50 and measure before going higher.
- **Use `cache_size`.** `LibEmbeddingReranker` forwards extra keyword arguments to `libembedding.Reranker`, including `cache_size`. Set it when the same query and document pairs are scored more than once.
- **Tune `threads` and `batch_size`.** `threads` sets the number of CPU threads used for inference. `batch_size` sets how many pairs are processed per batch. Leave them at their defaults unless you measure a gain. Since libembedding-ng 2.2 (required by whoosh-ng), the default `threads=0` uses the usable physical cores; with 2.1 it ran on one thread, twice as slow on 2 vCPUs.
- **Pick a small model on a CPU-only machine.** A 568M-parameter cross-encoder such as `BAAI/bge-reranker-v2-m3` takes about 5 s for 20 short passages on 2 vCPUs. For multilingual reranking on a small CPU, use `Horizon-Labs/multilingual-reranker-small` or `Alibaba-NLP/gte-multilingual-reranker-base` (see the table below); for English, `jinaai/jina-reranker-v1-turbo-en-quantized` took 179 ms on the same machine.

```python
reranker = LibEmbeddingReranker(threads=4, batch_size=64, cache_size=1000)
```

These two multilingual rerankers of the libembedding-ng registry are equivalent in quality; choose by load time, size and languages:

| | `Horizon-Labs/multilingual-reranker-small` | `Alibaba-NLP/gte-multilingual-reranker-base` |
|---|---|---|
| Quality (nDCG@10, SciFact) | 0.7370 | 0.7380 |
| 20 short French passages | 1.0 to 1.1 s | 1.1 to 1.2 s |
| 20 long abstracts | 5.0 s | 5.6 s |
| Load time | 3.5 s | 1.5 s |
| File size | 268 MB | 325 MB |
| Languages | 40+ | 70+ |

The default length is 512 tokens per pair: at 384, nDCG falls to 0.7319 because 30 % of the SciFact documents are cut.

For short passages under a tight latency, `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (14 languages, 119 MB) is faster: libembedding-ng measured 213 ms for 20 French passages of about 90 characters on 2 cores, against 535 ms for `gte`. Prefer `gte` for long or specialised texts: on French Alloprof, nDCG@10 is 0.414 against 0.470.

Since libembedding-ng 2.3.1, dynamic INT8 rerankers (`gte`, mMiniLM, quantized Jina) score several pairs at once on the CPU, with identical scores: 298 to 226 ms for 20 short passages with `gte` on 2 vCPUs. A call with a single document is slower, because it runs on one thread.

- **Run offline with a pre-downloaded model.** On machines without internet access, download the model once and then use `offline=True`. Point `cache_dir` at the folder that holds the model:

```python
reranker = LibEmbeddingReranker(cache_dir="/opt/models/libembedding", offline=True)
```

- **Choose the model deliberately.** The default is `BAAI/bge-reranker-base`. Pass another model name as the first argument to `LibEmbeddingReranker` if you have one that fits your language or latency budget.

## See Also

- [Vector Search](./vector.md) — Vector providers and hybrid search
- [Hybrid Search](./hybrid-search.md) — The `/hybrid-search` endpoint and per-hit explanations
- [Embeddings](./embeddings.md) — Embedding providers and models
- [Relevance Evaluation](./evaluation.md) — Measure nDCG, MRR and latency with and without a reranker
