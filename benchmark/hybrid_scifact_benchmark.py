"""Hybrid vs BM25 relevance benchmark on BEIR SciFact.

Indexes the SciFact corpus (title + text) in one Whoosh index with a BM25
``TEXT`` field and a dense vector provider, then compares on the BEIR test
queries:

* ``bm25``: lexical search (OR of the analyzed query terms);
* ``dense``: exact cosine search over the document embeddings;
* ``hybrid rrf`` and ``hybrid weighted``: fusion through ``HybridSearcher``;
* ``hybrid weighted + rerank``: weighted fusion, then a cross-encoder
  reranks the top candidates.

Reported: nDCG@10, MRR@10, recall@100, indexing and encoding time, query
latency (p50 / p95, query encoding and reranking included), per-query
win / tie / loss against BM25 and a paired bootstrap 95 % confidence
interval of the nDCG@10 difference against BM25. The best SPLADE fusion of
``sparse_scifact.json`` is copied into the summary (not re-run).

This script is not a test: pytest does not collect it and CI does not run it.

Usage:
    python -m benchmark.hybrid_scifact_benchmark \
        --output benchmark/results/hybrid_scifact.json
    python -m benchmark.hybrid_scifact_benchmark --limit-docs 500 --no-rerank

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from benchmark.sparse_scifact_benchmark import (
    DEFAULT_DATASET,
    DEPTH,
    load_corpus,
    load_queries,
)
from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh.query import Or, Term
from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider
from whoosh_modern.evaluation import (
    EvaluationReport,
    compare,
    format_comparison,
    load_qrels,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)
from whoosh_modern.reranking.libembedding_reranker import LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.vector.numpy_provider import NumpyProvider

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "BAAI/bge-reranker-base"
# BGE retrieval models expect this instruction on queries (not on documents).
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
DEFAULT_SPARSE_RESULTS = Path(__file__).parent / "results" / "sparse_scifact.json"
ENCODE_BATCH = 64
BOOTSTRAP_SAMPLES = 10_000
TIE_EPSILON = 1e-9

SearchFn = Callable[[str], Iterable[Any]]


def encode_documents(
    provider: LibEmbeddingProvider, texts: Sequence[str]
) -> tuple[list[list[float]], float]:
    """Encode documents in batches.

    Args:
        provider: The embedding provider.
        texts: Documents to encode.

    Returns:
        The vectors and the elapsed seconds.
    """
    vectors: list[list[float]] = []
    start = time.perf_counter()
    for offset in range(0, len(texts), ENCODE_BATCH):
        vectors.extend(provider.embed_batch(list(texts[offset : offset + ENCODE_BATCH])))
        done = min(offset + ENCODE_BATCH, len(texts))
        if (done // ENCODE_BATCH) % 10 == 0 or done == len(texts):
            elapsed = time.perf_counter() - start
            print(f"  encoded {done}/{len(texts)} ({done / elapsed:.1f} docs/s)", flush=True)
    return vectors, time.perf_counter() - start


def build_index(
    directory: str, docs: dict[str, str], vectors: Sequence[Sequence[float]]
) -> tuple[Any, NumpyProvider, float]:
    """Create the Whoosh index and fill the vector provider.

    Args:
        directory: Empty directory of the index.
        docs: Document id -> text.
        vectors: Embeddings, in ``docs`` order.

    Returns:
        The index, the vector provider and the indexing time in seconds
        (encoding excluded).
    """
    schema = Schema(id=ID(stored=True, unique=True), content=TEXT(stored=True))
    ix = create_in(directory, schema)
    provider = NumpyProvider()
    start = time.perf_counter()
    writer = ix.writer()
    for doc_id, text in docs.items():
        writer.add_document(id=doc_id, content=text)
    writer.commit()
    provider.add(zip(docs.keys(), vectors, strict=True))
    return ix, provider, time.perf_counter() - start


def make_systems(
    searcher: Any,
    provider: NumpyProvider,
    encoder: LibEmbeddingProvider,
    reranker: LibEmbeddingReranker | None,
    rerank_top_n: int,
) -> dict[str, SearchFn]:
    """Build the search functions compared.

    Args:
        searcher: Open Whoosh searcher over the benchmark index.
        provider: Vector provider holding the document embeddings.
        encoder: Encoder used for the queries.
        reranker: Cross-encoder, or ``None`` to skip the reranked system.
        rerank_top_n: Number of fused candidates sent to the reranker.

    Returns:
        System name -> function from query text to ranked document ids.
    """
    analyzer = searcher.schema["content"].analyzer
    hybrid = HybridSearcher(searcher, vector_provider=provider)
    reranked = (
        HybridSearcher(searcher, vector_provider=provider, reranker=reranker)
        if reranker is not None
        else None
    )

    def lexical(text: str) -> Or:
        terms = {t.text for t in analyzer(text)}
        return Or([Term("content", t) for t in sorted(terms)])

    def query_vector(text: str) -> list[float]:
        return encoder.embed(QUERY_PREFIX + text)

    def bm25(text: str) -> list[str]:
        return [h["id"] for h in searcher.search(lexical(text), limit=DEPTH)]

    def dense(text: str) -> list[str]:
        return [h.doc_id for h in provider.search(query_vector(text), k=DEPTH)]

    def fused(engine: HybridSearcher, method: str, **extra: Any) -> SearchFn:
        def run(text: str) -> list[str]:
            hits = engine.search(
                lexical(text),
                query_vector=query_vector(text),
                limit=DEPTH,
                method=method,
                alpha=0.5,
                vector_k=DEPTH,
                rerank_query=text,  # the cross-encoder reads the raw query text
                **extra,
            )
            return [h.doc_id for h in hits]

        return run

    systems: dict[str, SearchFn] = {
        "bm25": bm25,
        "dense": dense,
        "hybrid rrf": fused(hybrid, "rrf"),
        "hybrid weighted": fused(hybrid, "weighted"),
    }
    if reranked is not None:
        systems["hybrid weighted + rerank"] = fused(reranked, "weighted", rerank_top_n=rerank_top_n)
    return systems


def per_query_ndcg(
    report: EvaluationReport, judgments: dict[str, dict[str, float]]
) -> dict[str, float]:
    """Return query id -> nDCG@10 of a report.

    Args:
        report: Evaluation report.
        judgments: Query id -> doc id -> grade.

    Returns:
        Query id -> nDCG@10.
    """
    return {q.query_id: ndcg_at_k(q.ranked, judgments[q.query_id], 10) for q in report.queries}


def paired_bootstrap(
    base: Sequence[float],
    other: Sequence[float],
    *,
    samples: int = BOOTSTRAP_SAMPLES,
    seed: int = 0,
) -> dict[str, float]:
    """Paired bootstrap of the mean difference ``other - base``.

    Queries are resampled with replacement; each resample compares the two
    systems on the same queries.

    Args:
        base: Per-query scores of the reference system.
        other: Per-query scores of the compared system, same query order.
        samples: Number of bootstrap resamples.
        seed: Seed of the random generator.

    Returns:
        ``delta`` (mean difference), ``ci_low`` and ``ci_high`` (95 % interval),
        and the share of resamples with a non-positive difference
        (``p_not_better``, one-sided).
    """
    diff = np.asarray(other, dtype=np.float64) - np.asarray(base, dtype=np.float64)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(diff), size=(samples, len(diff)))
    means = diff[picks].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return {
        "delta": float(diff.mean()),
        "ci_low": float(low),
        "ci_high": float(high),
        "p_not_better": float((means <= 0).mean()),
    }


def win_tie_loss(base: Sequence[float], other: Sequence[float]) -> dict[str, int]:
    """Count the queries where ``other`` beats, ties or loses to ``base``.

    Args:
        base: Per-query scores of the reference system.
        other: Per-query scores of the compared system, same query order.

    Returns:
        ``win``, ``tie`` and ``loss`` counts.
    """
    counts = {"win": 0, "tie": 0, "loss": 0}
    for ref, value in zip(base, other, strict=True):
        if abs(value - ref) <= TIE_EPSILON:
            counts["tie"] += 1
        elif value > ref:
            counts["win"] += 1
        else:
            counts["loss"] += 1
    return counts


def summarize(
    reports: dict[str, EvaluationReport], judgments: dict[str, dict[str, float]]
) -> dict[str, dict[str, Any]]:
    """Compute metrics, latency, win/tie/loss and bootstrap CI per system.

    Args:
        reports: System name -> report evaluated at ``k=DEPTH``.
        judgments: Query id -> doc id -> grade.

    Returns:
        System name -> measurements. ``bm25`` is the reference.
    """
    ndcg = {name: per_query_ndcg(report, judgments) for name, report in reports.items()}
    order = list(ndcg["bm25"])
    base = [ndcg["bm25"][q] for q in order]
    summary: dict[str, dict[str, Any]] = {}
    for name, report in reports.items():
        queries = report.queries
        values = [ndcg[name][q] for q in order]
        entry: dict[str, Any] = {
            "ndcg@10": statistics.fmean(values),
            "mrr@10": statistics.fmean(
                reciprocal_rank(q.ranked, judgments[q.query_id], 10) for q in queries
            ),
            "recall@100": statistics.fmean(
                recall_at_k(q.ranked, judgments[q.query_id], DEPTH) for q in queries
            ),
            "queries": len(queries),
            "latency_p50_ms": report.latency["p50"],
            "latency_p95_ms": report.latency["p95"],
            "latency_mean_ms": report.latency["mean"],
        }
        if name != "bm25":
            entry["vs_bm25"] = {
                **win_tie_loss(base, values),
                **paired_bootstrap(base, values),
            }
        summary[name] = entry
    return summary


def load_splade(path: Path) -> dict[str, Any] | None:
    """Read the best SPLADE system from a ``sparse_scifact.json`` file.

    Args:
        path: The sparse benchmark results.

    Returns:
        The SPLADE-only and best-fusion measurements, or ``None`` if the
        file is missing.
    """
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    models = data.get("models") or {}
    run = models.get("onnx") or next(iter(models.values()), None)
    if run is None:
        return None
    systems = {n: s for n, s in run["systems"].items() if n != "bm25"}
    best = max(systems, key=lambda n: systems[n]["ndcg@10"])
    return {
        "source": path.name,
        "model": run["model"],
        "best_system": best,
        "encode_seconds": run["encode_seconds"],
        "index_seconds": run["index_seconds"],
        "systems": systems,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark.

    Args:
        argv: Command line arguments (default ``sys.argv[1:]``).

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--embedding-model", default=EMBEDDING_MODEL)
    parser.add_argument("--rerank-model", default=RERANK_MODEL)
    parser.add_argument("--rerank-top-n", type=int, default=50)
    parser.add_argument("--no-rerank", action="store_true", help="skip the cross-encoder system")
    parser.add_argument("--sparse-results", type=Path, default=DEFAULT_SPARSE_RESULTS)
    parser.add_argument("--limit-docs", type=int, default=None, help="index only N documents")
    parser.add_argument("--output", type=Path, default=None, help="JSON results path")
    args = parser.parse_args(argv)

    docs = load_corpus(args.dataset_dir / "corpus.jsonl", args.limit_docs)
    judgments = load_qrels(args.dataset_dir / "qrels" / "test.tsv")
    if args.limit_docs is not None:  # keep only judgments on indexed documents
        judgments = {q: {d: g for d, g in rel.items() if d in docs} for q, rel in judgments.items()}
        # A query whose relevant documents were all cut has nothing to find.
        judgments = {q: rel for q, rel in judgments.items() if rel}
    all_queries = load_queries(args.dataset_dir / "queries.jsonl")
    queries = {q: all_queries[q] for q in judgments if q in all_queries}
    print(f"{len(docs)} docs, {len(queries)} judged queries", flush=True)

    encoder = LibEmbeddingProvider(args.embedding_model, offline=True)
    reranker = None if args.no_rerank else LibEmbeddingReranker(args.rerank_model)
    try:
        encoder.embed_batch(["warm up"])
        vectors, encode_seconds = encode_documents(encoder, list(docs.values()))
        with tempfile.TemporaryDirectory() as directory:
            ix, provider, index_seconds = build_index(directory, docs, vectors)
            try:
                with ix.searcher() as searcher:
                    if reranker is not None:  # load the cross-encoder outside the timings
                        reranker.score("warm up", ["warm up"])
                    systems = make_systems(searcher, provider, encoder, reranker, args.rerank_top_n)
                    reports = compare(systems, queries, judgments, k=DEPTH)
            finally:
                ix.close()
    finally:
        encoder.close()
        if reranker is not None:
            reranker.close()

    summary = summarize(reports, judgments)
    print(format_comparison(reports), flush=True)
    results: dict[str, Any] = {
        "dataset": "BEIR SciFact (test qrels)",
        "depth": DEPTH,
        "docs": len(docs),
        "queries": len(queries),
        "embedding_model": args.embedding_model,
        "rerank_model": None if args.no_rerank else args.rerank_model,
        "rerank_top_n": args.rerank_top_n,
        "fusion": {"alpha": 0.5, "rrf_k": 60, "vector_k": DEPTH},
        "bootstrap": {"samples": BOOTSTRAP_SAMPLES, "confidence": 0.95, "seed": 0},
        "encode_seconds": encode_seconds,
        "encode_docs_per_second": len(docs) / encode_seconds,
        "index_seconds": index_seconds,
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "python": sys.version.split()[0],
        },
        "systems": summary,
        "splade": load_splade(args.sparse_results),
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
