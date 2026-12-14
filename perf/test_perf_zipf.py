"""Benchmarks on a Zipf corpus: conjunctions, phrases, indexing, vectors."""

from __future__ import annotations

import random

from conftest import build_index

from whoosh import qparser


def test_zipf_index_commit(benchmark, zipf_docs):
    """Index 6000 Zipf documents into RAM and commit."""
    benchmark.pedantic(build_index, args=(zipf_docs,), rounds=3, iterations=1)


def test_zipf_and_queries(benchmark, zipf_searcher):
    """Two- and three-term conjunctions over frequent terms (skip_to path)."""
    parser = qparser.QueryParser("body", zipf_searcher.schema)
    queries = [parser.parse(q) for q in ("z1 AND z5", "z2 AND z30 AND z7", "z3 AND z100")]

    def run():
        return [zipf_searcher.search(q, limit=10).scored_length() for q in queries]

    assert all(n > 0 for n in benchmark(run))


def test_zipf_phrase_queries(benchmark, zipf_searcher):
    """Phrase queries over frequent terms (position decoding path)."""
    parser = qparser.QueryParser("body", zipf_searcher.schema)
    queries = [parser.parse(q) for q in ('"z0 z1"', '"z1 z0"', '"z0 z2"')]

    def run():
        return [len(zipf_searcher.search(q, limit=10)) for q in queries]

    assert all(n > 0 for n in benchmark(run))


def test_zipf_or_top10(benchmark, zipf_searcher):
    """Four-term disjunction, top 10 (block-max quality path)."""
    q = qparser.QueryParser("body", zipf_searcher.schema, group=qparser.OrGroup).parse(
        "z10 z20 z40 z80"
    )
    res = benchmark(lambda: zipf_searcher.search(q, limit=10))
    assert res.scored_length() == 10


def test_numpy_vector_add_one_by_one(benchmark):
    """Add 5000 vectors one call at a time, then search once."""
    np = __import__("pytest").importorskip("numpy")
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    rng = random.Random(3)
    vecs = np.asarray([[rng.random() for _ in range(64)] for _ in range(5000)], dtype=np.float32)

    def run():
        p = NumpyProvider()
        for i, v in enumerate(vecs):
            p.add([(str(i), v)])
        return p.search(vecs[0], k=5)

    hits = benchmark.pedantic(run, rounds=3, iterations=1)
    assert hits[0].doc_id == "0"
