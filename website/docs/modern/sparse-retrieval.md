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
  (SPLADE++, BGE-M3 sparse).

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

query_vector = encoder.encode(["a kitten napping"])[0]
with ix.searcher() as s:
    print(s.search(SparseQuery("splade", query_vector, top_terms=32))[0]["body"])
# The cat sleeps on the sofa all afternoon.
```

Terms are the model's vocabulary indices as strings (`"4937"`), so index and
query with the same model.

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
| `boost` | `SparseQuery` | Multiply the score of the whole query |
| `min_weight` | encoder | Drop terms lighter than this weight |

The query parser hands a `SPARSE` field one word at a time
(`terms:pet` gives `SparseQuery("terms", {"pet": 1.0})`). Build a
`SparseQuery` directly to search with a full vector.
