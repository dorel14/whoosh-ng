---
title: "Relevance Evaluation"
sidebar_position: 62
---

# Relevance Evaluation

Measure how good a search is instead of guessing. Give `evaluate()` a search function, a set of queries and relevance judgments (which documents answer each query). It returns precision, recall, MRR, MAP and nDCG, plus the search latency. `compare()` runs several systems on the same queries, for example BM25, hybrid and hybrid with a reranker. Use it before and after changing an analyzer, a fusion weight or a reranker.

> **Module:** `whoosh_modern.evaluation`

The module has no optional dependency. The search function is yours: the module only calls it with a query text and reads the document ids it returns.

## Metrics

`k` cuts every ranking. A document is relevant when its grade is above 0. Repeated ids in a ranking are counted once (a repeat earns nothing). Ids are compared as text.

| Metric | Definition |
|---|---|
| `precision` | Relevant documents in the top `k`, divided by `k`. |
| `recall` | Relevant documents in the top `k`, divided by all the relevant documents of the query. |
| `mrr` | Reciprocal rank (`1 / rank`, rank counted from 1) of the first relevant document in the top `k`; 0.0 if none. |
| `map` | Average precision over the top `k`: sum of the precisions at each relevant rank, divided by `min(k, number of relevant documents)`. |
| `ndcg` | Normalized discounted cumulative gain with graded relevance: gain `2**grade - 1`, discount `log2(rank + 1)`, divided by the DCG of the ideal ranking. |

Each metric also exists as a function taking `(ranked, judgment, k=10)`: `precision_at_k`, `recall_at_k`, `reciprocal_rank`, `average_precision`, `ndcg_at_k`. They raise `ValueError` when `k` is below 1. `recall`, `map` and `ndcg` return 0.0 when nothing is relevant. The tuple `METRICS` lists the names in report order: `precision`, `recall`, `mrr`, `map`, `ndcg`.

A judgment is either a collection of relevant ids (grade 1 each) or a mapping id -> grade. Grades only matter for `ndcg`; the other metrics just test "grade above 0".

## API

| Name | Behaviour |
|---|---|
| `evaluate(search, queries, judgments, *, k=10)` | Runs `search(text)` on every judged query. `queries` maps query id -> text, `judgments` maps query id -> judgment. Returns an `EvaluationReport`. Queries with no judgment, or with no relevant document, are not run and are listed in `skipped`. |
| `compare(systems, queries, judgments, *, k=10)` | `systems` maps name -> search function. Returns name -> `EvaluationReport`, in `systems` order. |
| `format_comparison(reports)` | Text table, one row per system: the five mean metrics, then mean and p95 latency in ms. |
| `load_qrels(path)` | Reads a TREC qrels file into query id -> doc id -> grade. |
| `load_queries(path)` | Reads queries into query id -> text: a `.jsonl` file is BEIR (`_id`, `text`), any other file is TSV `id<TAB>text`. Blank lines are skipped; a malformed line raises `ValueError` with its line number. |
| `paired_comparison(a, b, metric="ndcg", *, samples=1000, seed=0, confidence=0.95)` | Compares two reports query by query, see below. |

### EvaluationReport

| Member | Behaviour |
|---|---|
| `k` | The cutoff used. |
| `queries` | List of `QueryResult` (`query_id`, `ranked`, `metrics`, `latency_ms`), in query order. |
| `skipped` | Ids of the queries without any relevant document. |
| `means` | Metric name -> mean over the evaluated queries (0.0 if there are none). |
| `latency` | `mean`, `p50`, `p95` and `max` search time in milliseconds (percentiles use linear interpolation). |
| `to_dict()` | Plain data (`k`, `means`, `latency`, `skipped`, `queries`), ready for `json.dumps`. |
| `EvaluationReport.from_dict(data)` | Class method, the exact inverse of `to_dict()` (`means` and `latency` are derived and ignored). |
| `str(report)` | Mean metrics on one line, latency on the next. |

## Progress

`evaluate(..., progress=callback)` calls `callback(done, total)` after each query, skipped ones included (`total` is `len(queries)`). Use it to drive a progress bar.

## Paired comparison

`paired_comparison(a, b, metric="ndcg")` tells whether report `b` really beats report `a`, or only by chance. On the queries evaluated in both reports it returns a frozen `PairedComparison`: `metric`, `queries` (number of common queries), `mean_delta` (mean of `b - a`), `ci_low` / `ci_high` (bootstrap percentile interval of that mean), `p_value` (two-sided paired randomization test: signs of the deltas are flipped at random, `p = (extreme + 1) / (samples + 1)`), `wins`, `ties`, `losses` (from the point of view of `b`), `deltas` (query id -> delta) and `to_dict()`. The result is reproducible for a given `seed`. It raises `ValueError` for an unknown metric, reports with different `k`, no common query, `samples` below 1 or `confidence` outside `(0, 1)`.

```python
reports = compare(systems, queries, judgments, k=10)
result = paired_comparison(reports["bm25"], reports["hybrid"], "ndcg")
print(f"{result.mean_delta:+.3f} [{result.ci_low:+.3f}, {result.ci_high:+.3f}] p={result.p_value:.3f}")
```

## Example: two systems on a tiny index

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import OrGroup, QueryParser
from whoosh_modern.evaluation import compare, format_comparison

schema = Schema(id=ID(stored=True), body=TEXT)
ix = RamStorage().create_index(schema)
docs = {
    "d1": "docker deploy containers",
    "d2": "deploy python packages",
    "d3": "docker compose files",
    "d4": "python packaging guide",
}
with ix.writer() as writer:
    for doc_id, body in docs.items():
        writer.add_document(id=doc_id, body=body)

queries = {"q1": "docker deploy", "q2": "python packaging"}
judgments = {"q1": {"d1": 2, "d3": 1}, "q2": {"d4": 2, "d2": 1}}  # id -> grade

with ix.searcher() as searcher:
    parser = QueryParser("body", schema, group=OrGroup)

    def bm25(text):
        return [hit["id"] for hit in searcher.search(parser.parse(text))]

    def reversed_bm25(text):
        return list(reversed(bm25(text)))

    reports = compare({"bm25": bm25, "reversed": reversed_bm25}, queries, judgments, k=3)

print(format_comparison(reports))
print(reports["bm25"].to_dict()["means"])
```

## Comparing BM25, hybrid and hybrid + reranker

`HybridSearcher.search()` returns `HybridResult` objects with a `doc_id`; the search function you give to `evaluate()` only has to return the ids. Build one searcher without a reranker and one with (see [Reranking](./reranking.md) for the index and provider setup). `embed` stands for your embedding function, and `provider` for a populated vector provider.

```python
from whoosh_modern.evaluation import compare, format_comparison, load_qrels
from whoosh_modern.reranking import LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher

judgments = load_qrels("qrels.txt")
queries = {"q1": "docker deploy", "q2": "python packaging"}

with ix.searcher() as searcher, LibEmbeddingReranker() as reranker:
    hybrid = HybridSearcher(searcher, provider, id_field="id")
    reranked = HybridSearcher(
        searcher, provider, id_field="id", reranker=reranker, rerank_field="content"
    )

    systems = {
        "bm25": lambda q: [hit["id"] for hit in searcher.search(parser.parse(q), limit=10)],
        "hybrid": lambda q: [r.doc_id for r in hybrid.search(q, embed(q), limit=10)],
        "hybrid+rerank": lambda q: [
            r.doc_id for r in reranked.search(q, embed(q), limit=10, rerank_top_n=30, vector_k=30)
        ],
    }
    print(format_comparison(compare(systems, queries, judgments, k=10)))
```

The latency columns show what each stage costs: a reranker usually raises nDCG and also raises `ms mean` and `ms p95`.

## Qrels format

`load_qrels()` reads the TREC format, one judgment per line, four whitespace-separated columns: `query_id iteration doc_id grade`. The iteration column is ignored (it is conventionally `0`). Blank lines and lines starting with `#` are skipped.

```text
# query_id iteration doc_id grade
q1 0 d1 2
q1 0 d3 1
q2 0 d4 2
q2 0 d2 1
```

- A line without exactly four columns, or with a grade that is not a number, raises `ValueError` naming the file and the line number.
- Query ids in the qrels must match the keys of the `queries` mapping.
- Documents not listed for a query count as not relevant (grade 0).

## See Also

- [Reranking](./reranking.md) — Re-score fused results with a cross-encoder
- [Vector Search](./vector.md) — Vector providers and hybrid search
