---
title: "Relevance Benchmarks"
sidebar_position: 63
---

# Relevance Benchmarks

Does hybrid search beat BM25? This page gives measured numbers on one public dataset, with the method, the hardware and the limits. Everything is reproducible with one command.

> **Module:** `whoosh_modern.searching.hybrid` (script: `benchmark/hybrid_scifact_benchmark.py`)

## Results

Dataset: BEIR SciFact, 5,183 documents (title + abstract), 300 test queries with real relevance judgments. Metrics come from [`whoosh_modern.evaluation`](evaluation.md). The confidence interval is a paired bootstrap (10,000 resamples of the queries) on the nDCG@10 difference with BM25. Win / tie / loss count the queries where a method's nDCG@10 is higher, equal or lower than BM25's.

| Method | nDCG@10 | Delta vs BM25 (95% CI) | MRR@10 | Recall@100 | Win / tie / loss | p50 / p95 latency (ms) |
|---|---|---|---|---|---|---|
| BM25 | 0.650 | reference | 0.617 | 0.876 | reference | 18 / 32 |
| Dense (bge-small-en-v1.5) | 0.708 | +0.058 (+0.022 to +0.095) | 0.677 | 0.947 | 83 / 167 / 50 | 8 / 11 |
| Hybrid RRF | 0.696 | +0.047 (+0.024 to +0.070) | 0.663 | 0.965 | 75 / 197 / 28 | 33 / 55 |
| Hybrid weighted | **0.717** | +0.067 (+0.043 to +0.091) | **0.690** | 0.947 | 77 / 204 / 19 | 36 / 57 |
| Hybrid weighted + rerank (bge-reranker-base, top 50) | 0.714 | +0.064 (+0.034 to +0.096) | 0.680 | 0.947 | 78 / 186 / 36 | 26,279 / 35,885 |
| SPLADE++ (ONNX), sparse only | 0.709 | not computed | 0.681 | 0.924 | not computed | 156 / 251 |
| BM25 + SPLADE weighted (best SPLADE fusion) | 0.703 | not computed | 0.674 | 0.917 | not computed | 193 / 318 |

Cost of indexing, on the same machine:

| Step | Dense (bge-small-en-v1.5) | SPLADE++ (ONNX) |
|---|---|---|
| Encoding the 5,183 documents | 460 s (11 docs/s) | 3,336 s (1.6 docs/s) |
| Writing the Whoosh index | 8 s | 26 s |

Reading the table:

- Hybrid weighted fusion is the best method here: +0.067 nDCG@10 over BM25, and it loses on only 19 queries out of 300. The interval excludes zero.
- Dense alone is nearly as good on nDCG@10 but loses more queries (50). Hybrid weighted keeps BM25's exact matches and adds the semantic ones.
- RRF has the best recall@100 (0.965) but a lower nDCG@10 than weighted fusion on this dataset.
- The cross-encoder reranker brings no gain over weighted fusion on SciFact (0.714 against 0.717), and it costs about 26 seconds per query on this CPU (the same with libembedding-ng and fastembed). Reranking BM25 candidates alone helps more: on a 20-query sample, `bge-reranker-base` raised BM25's nDCG@10 from 0.70 to 0.80. Once hybrid fusion has found the relevant documents, this model has little left to fix. Test a reranker on your own data, and prefer a GPU or a smaller model if latency matters.
- SPLADE rows are copied from `benchmark/results/sparse_scifact.json` (a separate run, same machine and queries, BM25 identical to the figure above). They have no per-query data here, so no interval. See [Sparse retrieval](sparse-retrieval.md).

Latency includes the query encoding and, for the last method, the reranking. Models were loaded before timing starts.

## Method

- Index: one Whoosh index with a stored `TEXT` field (`title + " " + text`) and a `NumpyProvider` holding the document vectors (exact cosine search).
- BM25: OR of the analyzed query terms, depth 100.
- Dense: `BAAI/bge-small-en-v1.5` through `LibEmbeddingProvider` (offline, cached model). Queries carry the BGE instruction prefix, documents do not.
- Hybrid: `HybridSearcher`, `alpha=0.5`, `rrf_k=60`, 100 candidates from each side. No tuning was done on this dataset.
- Reranker: `LibEmbeddingReranker` with `BAAI/bge-reranker-base` on the top 50 fused candidates.
- Metrics and latency: `whoosh_modern.evaluation`, cutoff 100, nDCG@10 and MRR@10 computed from the rankings.

## Reproduce

```bash
python -m benchmark.hybrid_scifact_benchmark \
    --output benchmark/results/hybrid_scifact.json
```

Needs `libembedding-ng`, the cached models and the SciFact files under `~/.cache/libembedding/datasets/beir-scifact/scifact`. Options: `--limit-docs N` for a quick run, `--no-rerank` to skip the slow cross-encoder, `--rerank-top-n`, `--embedding-model`. Raw numbers, including every field above, are in `benchmark/results/hybrid_scifact.json`.

## Hardware

Windows 11, Intel64 Family 6 Model 126 (8 logical CPUs), Python 3.12.10, CPU only (ONNX Runtime), no GPU.

## Caveats

- One dataset. SciFact is claim verification over scientific abstracts: results on product search, support tickets or code will differ. In particular the reranker result should not be generalized.
- Small corpus (5,183 documents). Dense search is exact here; with millions of documents use an ANN provider and expect different latency.
- English only. Nothing was measured on French or other languages.
- Latencies come from a laptop-class CPU with other processes running; compare methods with each other, not with other machines.
- Hybrid parameters (`alpha`, `rrf_k`) are defaults, not tuned. Tuning on a held-out split would likely help every fused method.
