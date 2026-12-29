"""SPLADE vs BM25 relevance benchmark on BEIR SciFact.

Indexes the SciFact corpus (title + text) in one Whoosh index per model with
a BM25 ``TEXT`` field and a SPLADE ``SPARSE`` field, then compares on the
BEIR test queries:

* ``bm25``: lexical search (OR of the analyzed query terms);
* ``splade``: sparse dot product only;
* ``bm25+splade rrf``: Reciprocal Rank Fusion through ``HybridSearcher``;
* ``bm25+splade weighted``: weighted fusion through ``HybridSearcher``.

Reported: nDCG@10, MRR@10, recall@100, indexing time, encoding throughput and
query latency (p50 / p95, SPLADE query encoding included). Documents are
encoded once per model; the ONNX and GGUF runtimes of SPLADE++ can both be
run.

This script is not a test: pytest does not collect it and CI does not run it.

Usage:
    python -m benchmark.sparse_scifact_benchmark --model both \
        --output benchmark/results/sparse_scifact.json
    python -m benchmark.sparse_scifact_benchmark --model onnx --limit-docs 500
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

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh.query import Or, Term
from whoosh_modern.evaluation import (
    EvaluationReport,
    compare,
    format_comparison,
    load_qrels,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.sparse import SPARSE, LibEmbeddingSparseEncoder, SparseQuery

DEFAULT_DATASET = Path.home() / ".cache" / "libembedding" / "datasets" / "beir-scifact" / "scifact"
ONNX_MODEL = "prithivida/Splade_PP_en_v1"
GGUF_MODEL = Path.home() / ".cache" / "libembedding" / "gguf" / "splade-pp-en-v1.gguf"
DEPTH = 100
ENCODE_BATCH = 32

SearchFn = Callable[[str], Iterable[Any]]


def load_corpus(path: Path, limit: int | None = None) -> dict[str, str]:
    """Read a BEIR ``corpus.jsonl`` as ``doc id -> "title text"``.

    Args:
        path: The corpus file.
        limit: Keep only the first ``limit`` documents.

    Returns:
        Document id -> title and text joined by a space.
    """
    docs: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            docs[str(row["_id"])] = f"{row.get('title', '')} {row.get('text', '')}".strip()
            if limit is not None and len(docs) >= limit:
                break
    return docs


def load_queries(path: Path) -> dict[str, str]:
    """Read a BEIR ``queries.jsonl`` as ``query id -> text``.

    Args:
        path: The queries file.

    Returns:
        Query id -> query text.
    """
    with open(path, encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle]
    return {str(row["_id"]): row["text"] for row in rows}


def encode_documents(
    encoder: LibEmbeddingSparseEncoder, texts: Sequence[str]
) -> tuple[list[dict[str, float]], float]:
    """Encode documents in batches.

    Args:
        encoder: The sparse encoder.
        texts: Documents to encode.

    Returns:
        The sparse vectors and the elapsed seconds.
    """
    vectors: list[dict[str, float]] = []
    start = time.perf_counter()
    for offset in range(0, len(texts), ENCODE_BATCH):
        vectors.extend(encoder.encode(texts[offset : offset + ENCODE_BATCH]))
        done = min(offset + ENCODE_BATCH, len(texts))
        if (done // ENCODE_BATCH) % 20 == 0 or done == len(texts):
            elapsed = time.perf_counter() - start
            print(f"  encoded {done}/{len(texts)} ({done / elapsed:.1f} docs/s)", flush=True)
    return vectors, time.perf_counter() - start


def build_index(
    directory: str, docs: dict[str, str], vectors: Sequence[dict[str, float]]
) -> tuple[Any, float]:
    """Create the index with a BM25 and a SPARSE field.

    Args:
        directory: Empty directory of the index.
        docs: Document id -> text.
        vectors: Sparse vectors, in ``docs`` order.

    Returns:
        The index and the indexing time in seconds (encoding excluded).
    """
    schema = Schema(id=ID(stored=True, unique=True), content=TEXT, sparse=SPARSE())
    ix = create_in(directory, schema)
    start = time.perf_counter()
    writer = ix.writer()
    for (doc_id, text), vector in zip(docs.items(), vectors, strict=True):
        writer.add_document(id=doc_id, content=text, sparse=vector)
    writer.commit()
    return ix, time.perf_counter() - start


def make_systems(searcher: Any, encoder: LibEmbeddingSparseEncoder) -> dict[str, SearchFn]:
    """Build the search functions compared.

    Args:
        searcher: Open Whoosh searcher over the benchmark index.
        encoder: Encoder used for the queries.

    Returns:
        System name -> function from query text to ranked document ids.
    """
    analyzer = searcher.schema["content"].analyzer
    hybrid = HybridSearcher(searcher, sparse_field="sparse")

    def lexical(text: str) -> Or:
        terms = {t.text for t in analyzer(text)}
        return Or([Term("content", t) for t in sorted(terms)])

    def bm25(text: str) -> list[str]:
        return [h["id"] for h in searcher.search(lexical(text), limit=DEPTH)]

    def splade(text: str) -> list[str]:
        query = SparseQuery("sparse", encoder.encode_query([text])[0])
        return [h["id"] for h in searcher.search(query, limit=DEPTH)]

    def fused(method: str) -> SearchFn:
        def run(text: str) -> list[str]:
            hits = hybrid.search(
                lexical(text),
                limit=DEPTH,
                method=method,
                alpha=0.5,
                sparse_weight=0.5,
                sparse_vector=encoder.encode_query([text])[0],
                sparse_k=DEPTH,
            )
            return [h.doc_id for h in hits]

        return run

    return {
        "bm25": bm25,
        "splade": splade,
        "bm25+splade rrf": fused("rrf"),
        "bm25+splade weighted": fused("weighted"),
    }


def summarize(
    reports: dict[str, EvaluationReport], judgments: dict[str, dict[str, float]]
) -> dict[str, dict[str, float]]:
    """Compute nDCG@10, MRR@10, recall@100 and latency per system.

    Args:
        reports: System name -> report evaluated at ``k=DEPTH``.
        judgments: Query id -> doc id -> grade.

    Returns:
        System name -> metric name -> value.
    """
    summary: dict[str, dict[str, float]] = {}
    for name, report in reports.items():
        queries = report.queries
        summary[name] = {
            "ndcg@10": statistics.fmean(
                ndcg_at_k(q.ranked, judgments[q.query_id], 10) for q in queries
            ),
            "mrr@10": statistics.fmean(
                reciprocal_rank(q.ranked, judgments[q.query_id], 10) for q in queries
            ),
            "recall@100": statistics.fmean(
                recall_at_k(q.ranked, judgments[q.query_id], DEPTH) for q in queries
            ),
            "queries": float(len(queries)),
            **{f"latency_{key}_ms": value for key, value in report.latency.items()},
        }
    return summary


def run_model(
    label: str,
    model: str,
    docs: dict[str, str],
    queries: dict[str, str],
    judgments: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Encode, index and evaluate with one SPLADE runtime.

    Args:
        label: ``"onnx"`` or ``"gguf"``.
        model: Model name or local ``.gguf`` path.
        docs: Document id -> text.
        queries: Query id -> text.
        judgments: Query id -> doc id -> grade.

    Returns:
        The measurements of this model, ready for JSON.
    """
    print(f"== {label}: {model}", flush=True)
    encoder = LibEmbeddingSparseEncoder(model)
    try:
        encoder.encode(["warm up"])
        vectors, encode_seconds = encode_documents(encoder, list(docs.values()))
        with tempfile.TemporaryDirectory() as directory:
            ix, index_seconds = build_index(directory, docs, vectors)
            try:
                with ix.searcher() as searcher:
                    reports = compare(make_systems(searcher, encoder), queries, judgments, k=DEPTH)
            finally:
                ix.close()
    finally:
        encoder.close()
    terms = [len(v) for v in vectors]
    summary = summarize(reports, judgments)
    print(format_comparison(reports), flush=True)
    return {
        "model": model if label == "onnx" else Path(model).name,
        "docs": len(docs),
        "queries": len(reports["bm25"].queries),
        "encode_seconds": encode_seconds,
        "encode_docs_per_second": len(docs) / encode_seconds,
        "index_seconds": index_seconds,
        "mean_terms_per_doc": statistics.fmean(terms),
        "systems": summary,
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
    parser.add_argument("--model", choices=["onnx", "gguf", "both"], default="both")
    parser.add_argument("--gguf-path", type=Path, default=GGUF_MODEL)
    parser.add_argument("--limit-docs", type=int, default=None, help="index only N documents")
    parser.add_argument("--output", type=Path, default=None, help="JSON results path")
    args = parser.parse_args(argv)

    docs = load_corpus(args.dataset_dir / "corpus.jsonl", args.limit_docs)
    judgments = load_qrels(args.dataset_dir / "qrels" / "test.tsv")
    if args.limit_docs is not None:  # keep only judgments on indexed documents
        judgments = {q: {d: g for d, g in rel.items() if d in docs} for q, rel in judgments.items()}
    all_queries = load_queries(args.dataset_dir / "queries.jsonl")
    queries = {q: all_queries[q] for q in judgments if q in all_queries}
    print(f"{len(docs)} docs, {len(queries)} judged queries", flush=True)

    runs = {"onnx": ONNX_MODEL, "gguf": str(args.gguf_path)}
    labels = ["onnx", "gguf"] if args.model == "both" else [args.model]
    results: dict[str, Any] = {
        "dataset": "BEIR SciFact (test qrels)",
        "depth": DEPTH,
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "python": sys.version.split()[0],
        },
        "models": {},
    }
    for label in labels:
        results["models"][label] = run_model(label, runs[label], docs, queries, judgments)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
