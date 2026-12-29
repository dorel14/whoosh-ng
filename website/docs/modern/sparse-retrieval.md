---
title: "Sparse Retrieval (SPLADE)"
sidebar_position: 61
---

# Sparse Retrieval (SPLADE)

Module: `whoosh_modern.sparse`
Version: 1.0.0

Learned sparse models such as SPLADE turn a text into a sparse vector: a few
dozen vocabulary terms, each with a weight, including related terms that do not
appear in the text ("kitten" also activates "cat"). Whoosh-NG indexes these
vectors in the regular inverted index, so sparse search needs no vector store:

- `SPARSE` is a field that takes a `{term: weight}` vector and stores each
  weight as the posting weight;
- `SparseQuery` scores a document by the dot product of the query vector and
  the document vector over their shared terms;
- `LibEmbeddingSparseEncoder` turns text into vectors with a
  [libembedding-ng](https://pypi.org/project/libembedding-ng/) sparse model
  (SPLADE++, OpenSearch multilingual, BGE-M3 sparse).

## Minimal example: hand-made vectors

```python
from whoosh.fields import ID, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.sparse import SPARSE, SparseQuery

schema = Schema(id=ID(stored=True), terms=SPARSE())
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(id="a", terms={"cat": 1.2, "pet": 0.4})
    w.add_document(id="b", terms={"dog": 1.1, "pet": 0.9})

with ix.searcher() as s:
    for hit in s.search(SparseQuery("terms", {"pet": 1.0, "cat": 0.5})):
        print(hit["id"], round(hit.score, 3))  # weights are stored as float32
# a 1.0   (0.4 * 1.0 + 1.2 * 0.5)
# b 0.9   (0.9 * 1.0)
```

## Intermediate example: SPLADE with libembedding-ng

Install the extra: `pip install "whoosh-ng[libembedding]"`. The model
(`prithivida/Splade_PP_en_v1`, about 530 MB) downloads on first use.

```python
import os

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh_modern.sparse import SPARSE, LibEmbeddingSparseEncoder, SparseQuery

encoder = LibEmbeddingSparseEncoder(top_terms=128)  # keep the 128 heaviest terms
texts = {
    "1": "The cat sleeps on the sofa all afternoon.",
    "2": "Stock markets fell sharply after the announcement.",
}

schema = Schema(id=ID(stored=True), body=TEXT(stored=True), splade=SPARSE())
os.makedirs("indexdir", exist_ok=True)
ix = create_in("indexdir", schema)
with ix.writer() as w:
    for (doc_id, text), vector in zip(texts.items(), encoder.encode(list(texts.values()))):
        w.add_document(id=doc_id, body=text, splade=vector)

query_vector = encoder.encode_query(["a kitten napping"])[0]
with ix.searcher() as s:
    print(s.search(SparseQuery("splade", query_vector, top_terms=32))[0]["body"])
# The cat sleeps on the sofa all afternoon.
```

Terms are the model's vocabulary indices as strings (`"4937"`), so index and
query with the same model. Use `encode()` for documents and `encode_query()` for
queries: they only differ for asymmetric models, described below.

## Choose a model

| Model | Languages | Size | Queries |
|---|---|---|---|
| `prithivida/Splade_PP_en_v1` (default) | English | 532 MB | run the model |
| `dorel14/Splade_PP_en_v1-int8` | English | 206 MB | run the model |
| `dorel14/opensearch-neural-sparse-encoding-multilingual-v1-int8` | 15, including French | 503 MB | no model run |
| `BAAI/bge-m3` | 100+ | 2.3 GB | run the model |

- On a CPU, the INT8 SPLADE++ encodes about 2.5 times faster than the default model, with the same quality on SciFact.
- The OpenSearch model is asymmetric: documents go through the model, while a query is its own tokens weighted by an IDF table. `encode_query()` therefore costs almost nothing. Encoding queries with `encode()` is slower and gives worse results: nDCG@10 0.495 instead of 0.549 on French Alloprof.
- `prune_ratio=0.1` drops, in each document, the terms lighter than 10 % of the heaviest one. With the OpenSearch model this halves the terms per document for 0.1 point of nDCG@10. Queries are not pruned.

```python
encoder = LibEmbeddingSparseEncoder(
    "dorel14/opensearch-neural-sparse-encoding-multilingual-v1-int8",
    prune_ratio=0.1,
)
document_vectors = encoder.encode(["Le chat dort sur le canapé."])
query_vector = encoder.encode_query(["où dort le chat ?"])[0]
```

These figures are libembedding-ng's own measurements.

:::warning Rebuild indexes made with `BAAI/bge-m3`
Before libembedding-ng 2.5, the sparse weights of `BAAI/bge-m3` were unrelated to the text. Whoosh-NG now requires 2.6: encode the documents again and rebuild the index. The `model` check cannot detect this, because the model name is the same.
:::

## Advanced: hybrid lexical + sparse search

`SparseQuery` keeps its dot-product scoring whatever weighting the searcher
uses, so it combines with BM25 queries:

```python
from whoosh.qparser import QueryParser
from whoosh.query import Or

with ix.searcher() as s:
    lexical = QueryParser("body", ix.schema).parse("kitten napping")
    sparse = SparseQuery("splade", query_vector, top_terms=32, boost=0.5)
    hits = s.search(Or([lexical, sparse]))
```

Tune the `boost` of each side: BM25 and SPLADE scores are on different scales.
For rank fusion instead of score addition, see the hybrid search (RRF) in
`whoosh_modern.searching.hybrid`.

## Advanced: fusion with BM25 and dense vectors

`HybridSearcher` fuses a third list ranked by sparse dot product. Build it
with `sparse_field=` and pass the query's sparse vector to `search()`:

```python
from whoosh_modern.searching.hybrid import HybridSearcher

hybrid = HybridSearcher(searcher, provider, sparse_field="splade")
results = hybrid.search(
    "kitten napping",
    query_vector=dense_vector,        # optional
    sparse_vector=splade_vector,      # dict, (indices, weights)...
    sparse_k=50,                      # sparse candidates (default: vector_k)
    sparse_top_terms=32,              # bound the query cost
    method="rrf",
)
```

- With `method="rrf"`, the sparse list counts like the others:
  `1 / (rrf_k + rank)`.
- With `method="weighted"`, the min-max normalized sparse score is added with
  `sparse_weight` (default 0.5):
  `alpha * bm25 + (1 - alpha) * vector + sparse_weight * sparse`.
- `filter=` and `mask=` also restrict the sparse list.
- `hybrid.explain(...)` reports the `sparse` stage (dot product and rank) and
  the `sparse_part` of the fused score.

## Refuse vectors from another model

Documents and queries must be encoded by the same model: two models sharing a vocabulary, or the FP32 and INT8 files of one model, produce different weights and nothing in the postings tells them apart. Declare the encoder on the field:

```python
encoder = LibEmbeddingSparseEncoder("prithivida/Splade_PP_en_v1", top_terms=128)
schema = Schema(id=ID(stored=True), splade=SPARSE(model=encoder.model_id))
```

The identifier is saved with the schema. `LibEmbeddingSparseEncoder` tags the vectors it returns with its `model_id` (the model name, or the `model_id=` you pass for your own file), and indexing or querying with another one raises `SparseModelMismatchError`, before anything is written or deleted. To change model, rebuild the index.

Plain `{term: weight}` dictionaries carry no identifier and are not checked, nor are fields declared without `model`, or segments copied with `add_reader()`. With your own encoder, return `EncodedSparse(weights, "my-model")`, or pass `SparseQuery(..., model_id="my-model")`. Converting a vector with `dict()` drops the identifier.

## Accepted vector formats

Any of these can be indexed or queried (`to_sparse_dict` normalises them):

- a mapping `{term: weight}`; integer keys become strings;
- an `(indices, values)` pair;
- an object with `indices` and `values` attributes, such as
  `libembedding.SparseEmbedding` or `fastembed.SparseEmbedding`.

Weights must be finite. Zero and negative weights are dropped; duplicate terms
are summed.

## Options

| Parameter | Where | Effect |
|---|---|---|
| `top_terms` | `SPARSE`, `SparseQuery`, encoder | Keep only the heaviest terms: smaller index, faster queries |
| `field_boost` | `SPARSE` | Multiply every weight of the field |
| `stored` | `SPARSE` | Store the vector with the document |
| `model` | `SPARSE` | Refuse vectors from another encoder |
| `boost` | `SparseQuery` | Multiply the score of the whole query |
| `min_weight` | encoder | Drop terms lighter than this weight |
| `prune_ratio` | encoder | In documents, drop terms lighter than this fraction of the heaviest one |

The query parser hands a `SPARSE` field one word at a time
(`terms:pet` gives `SparseQuery("terms", {"pet": 1.0})`). Build a
`SparseQuery` directly to search with a full vector.

## Benchmark

Measured on BEIR SciFact (5,183 documents, 300 test queries with judgments),
with `prithivida/Splade_PP_en_v1` run through libembedding-ng, as ONNX and as
GGUF. Documents are title plus text. BM25 is Whoosh-NG's default scoring on an
OR of the analyzed query terms; the fusions use `HybridSearcher` with
`alpha=0.5` and `sparse_weight=0.5`. Every system returns 100 results.

| System | nDCG@10 | MRR@10 | recall@100 | p50 / p95 latency (ms), ONNX | p50 / p95 latency (ms), GGUF |
|---|---|---|---|---|---|
| BM25 | 0.650 | 0.617 | 0.876 | 24 / 69 | 20 / 36 |
| SPLADE++ alone | 0.709 | 0.681 | 0.924 | 156 / 251 | 197 / 292 |
| BM25 + SPLADE++ (RRF) | 0.698 | 0.669 | 0.920 | 194 / 346 | 216 / 300 |
| BM25 + SPLADE++ (weighted) | 0.703 | 0.674 | 0.917 | 193 / 318 | 216 / 309 |

Relevance is the same for both runtimes (the differences are below 0.001).
SPLADE++ adds about 6 nDCG@10 points over BM25 and 5 recall@100 points. The
fusions do not beat SPLADE alone on SciFact. Fusion usually pays off on
corpora with many exact identifiers, which SciFact lacks.

| | ONNX | GGUF |
|---|---|---|
| Document encoding | 1.55 docs/s (3,336 s) | 0.98 docs/s (5,310 s) |
| Indexing (encoding excluded) | 26 s | 12 s |
| Terms per document | 205 | 208 |

Latencies include encoding the query with SPLADE (about 130 to 190 ms of the
SPLADE rows). The hardware is one 8-thread Intel laptop CPU (no GPU) running
other programs, so read throughput and latency as orders of magnitude, not as
a reference. Published BEIR SciFact nDCG@10 is about 0.665 to 0.69 for BM25
and about 0.70 for SPLADE++. SPLADE++ matches it (0.709). Our BM25 is a bit
lower (0.650), probably because of the analyzer (stop words removed, stemming
off) and the title joined to the text instead of a separate boosted field.

Reproduce (the cached dataset is read from `~/.cache/libembedding`; allow
about two hours on a CPU):

```bash
python -m benchmark.sparse_scifact_benchmark --model both \
    --output benchmark/results/sparse_scifact.json
# quick check
python -m benchmark.sparse_scifact_benchmark --model onnx --limit-docs 300
```
