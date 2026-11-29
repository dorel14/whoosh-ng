"""Deterministic micro-benchmarks gating performance regressions in CI."""

from __future__ import annotations

from conftest import build_index, make_schema

from whoosh import qparser
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term


def test_index_commit(benchmark, docs):
    """Index 2000 docs into RAM and commit."""
    benchmark.pedantic(build_index, args=(docs,), rounds=5, iterations=1)


def test_term_search(benchmark, searcher):
    """Single term query."""
    q = Term("body", "w7")
    res = benchmark(lambda: searcher.search(q, limit=None))
    assert len(res) > 0


def test_phrase_search(benchmark, searcher):
    """Phrase query."""
    q = qparser.QueryParser("body", searcher.schema).parse('"alpha beta gamma"')
    res = benchmark(lambda: searcher.search(q, limit=10))
    assert res.scored_length() == 10


def test_bm25f_multifield_top10(benchmark, searcher):
    """Multi-field BM25F top 10."""
    parser = qparser.MultifieldParser(["title", "body"], searcher.schema)
    q = parser.parse("w1 w2 w3")
    res = benchmark(lambda: searcher.search(q, limit=10))
    assert res.scored_length() == 10


def test_sorted_numeric(benchmark, searcher):
    """Sorted search on a sortable NUMERIC field."""
    q = Term("body", "w7")
    res = benchmark(lambda: searcher.search(q, limit=10, sortedby="price"))
    assert res.scored_length() == 10


def test_merge_optimize(benchmark, docs):
    """Optimize an index made of several segments."""

    def setup():
        ix = RamStorage().create_index(make_schema())
        for start in range(0, 600, 200):
            w = ix.writer()
            for d in docs[start : start + 200]:
                w.add_document(**d)
            w.commit(merge=False)
        return (ix,), {}

    def run(ix):
        ix.optimize()

    benchmark.pedantic(run, setup=setup, rounds=5, iterations=1)
