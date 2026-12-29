"""End-to-end benchmark suite: indexing, search, vectors, embeddings, hybrid, rerank, sparse.

Run the same script against two source trees to compare them::

    PYTHONPATH=<tree>/src python benchmark/bench_suite.py --json out.json
    python benchmark/bench_suite.py --compare before.json after.json

Every workload records a median time and a checksum of its results, so a
speed-up that changes results shows up as a checksum mismatch. Data is
deterministic (seeded Zipf corpus plus the Reuters sample shipped in
``benchmark/reuters21578.txt.gz``). Model workloads only use models already in
the local cache (``offline=True``); a missing model marks the workload as
``unavailable`` instead of downloading it.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import shutil
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REUTERS = HERE / "reuters21578.txt.gz"

Result = dict[str, Any]


def _digest(value: Any) -> str:
    """Return a short stable hash of ``repr(value)``."""
    return hashlib.sha256(repr(value).encode()).hexdigest()[:12]


def _timed(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    """Run ``fn`` ``repeat`` times and return the median seconds and the last output."""
    times = []
    out = None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t)
    return statistics.median(times), out


# --------------------------------------------------------------------------- data


def zipf_corpus(ndocs: int, vocab: int = 20000, seed: int = 7) -> tuple[list[dict], list[str]]:
    """Build a Zipf-distributed corpus with realistic term frequencies."""
    rng = random.Random(seed)
    words = [f"w{i}" for i in range(vocab)]
    weights = [1.0 / (i + 1) for i in range(vocab)]
    cats = [f"cat{i}" for i in range(20)]
    docs = []
    for i in range(ndocs):
        body = rng.choices(words, weights, k=rng.randint(40, 160))
        docs.append(
            {
                "id": f"d{i}",
                "title": " ".join(body[:6]),
                "content": " ".join(body),
                "cat": rng.choice(cats),
                "price": rng.randint(1, 10000),
            }
        )
    return docs, words


def reuters_corpus(copies: int) -> list[dict]:
    """Load the Reuters sample, repeated ``copies`` times with unique ids."""
    base = []
    with gzip.open(REUTERS, "rt", encoding="latin1") as fh:
        for line in fh:
            if "\t" in line:
                _, text = line.split("\t", 1)
                base.append(text.strip())
    return [
        {"id": f"r{c}_{i}", "title": t[:70], "content": t}
        for c in range(copies)
        for i, t in enumerate(base)
    ]


# ----------------------------------------------------------------------- indexing


def _schema():
    from whoosh import fields

    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        title=fields.TEXT(stored=True),
        content=fields.TEXT(stored=True, phrase=True),
        cat=fields.KEYWORD(stored=True),
        price=fields.NUMERIC(stored=True, sortable=True),
    )


def bench_indexing(docs: list[dict], tmp: Path, res: Result) -> Any:
    """Plain writer, BatchIndexWriter, multi-segment + optimize."""
    from whoosh import index
    from whoosh_modern.indexing import BatchIndexWriter

    def plain():
        d = tempfile.mkdtemp(dir=tmp)
        ix = index.create_in(d, _schema())
        w = ix.writer(limitmb=256)
        for doc in docs:
            w.add_document(**doc)
        w.commit()
        return ix

    secs, ix = _timed(plain, 1)
    res["index.plain_writer"] = {"s": secs, "docs_per_s": len(docs) / secs, "check": ix.doc_count()}

    def batch():
        d = tempfile.mkdtemp(dir=tmp)
        bix = index.create_in(d, _schema())
        bw = BatchIndexWriter(bix, batch_size=5000, limitmb=256)
        for start in range(0, len(docs), 5000):
            bw.add_batch(docs[start : start + 5000])
        bw.close()
        return bix

    secs, bix = _timed(batch, 1)
    res["index.batch_writer"] = {
        "s": secs,
        "docs_per_s": len(docs) / secs,
        "check": bix.doc_count(),
    }

    def multiseg():
        d = tempfile.mkdtemp(dir=tmp)
        mix = index.create_in(d, _schema())
        step = len(docs) // 4
        for start in range(0, len(docs), step):
            w = mix.writer(limitmb=128)
            for doc in docs[start : start + step]:
                w.add_document(**doc)
            w.commit(merge=False)
        t = time.perf_counter()
        mix.optimize()
        return mix, time.perf_counter() - t

    secs, (mix, opt) = _timed(multiseg, 1)
    res["index.multiseg_4_commits"] = {"s": secs - opt, "check": mix.doc_count()}
    res["index.optimize"] = {"s": opt, "check": len(mix._segments())}

    def update():
        w = ix.writer(limitmb=128)
        for doc in docs[: len(docs) // 10]:
            w.update_document(**doc)
        w.commit()
        return ix.doc_count()

    secs, n = _timed(update, 1)
    res["index.update_10pct"] = {"s": secs, "check": n}
    return ix


# ------------------------------------------------------------------------- search


def bench_search(ix: Any, words: list[str], res: Result, repeat: int) -> None:
    """Term, AND, OR, phrase, prefix, wildcard, sort, facets, highlight."""
    from whoosh import qparser, sorting

    rng = random.Random(11)
    frequent, mid, rare = words[5:60], words[200:2000], words[5000:15000]
    suites = {
        "term_mid": [rng.choice(mid) for _ in range(60)],
        "and_freq_mid": [f"{rng.choice(frequent)} AND {rng.choice(mid)}" for _ in range(60)],
        "and_3": [
            f"{rng.choice(frequent)} {rng.choice(frequent)} {rng.choice(mid)}" for _ in range(40)
        ],
        "or_top10": [" OR ".join(rng.sample(mid, 4)) for _ in range(40)],
        "phrase_freq": [f'"{rng.choice(frequent)} {rng.choice(frequent)}"' for _ in range(30)],
        "phrase_mid": [f'"{rng.choice(frequent)} {rng.choice(mid)}"' for _ in range(30)],
        "not": [f"{rng.choice(frequent)} NOT {rng.choice(frequent)}" for _ in range(30)],
        "prefix": [f"w{rng.randint(1, 99)}*" for _ in range(20)],
        "wildcard": [f"w{rng.randint(1, 9)}?{rng.randint(0, 9)}" for _ in range(20)],
        "rare_or": [" OR ".join(rng.sample(rare, 6)) for _ in range(40)],
    }
    with ix.searcher() as s:
        qp = qparser.QueryParser("content", ix.schema)
        for name, qs in suites.items():
            parsed = [qp.parse(q) for q in qs]

            def run(parsed=parsed):
                return [
                    [(h.docnum, round(h.score, 5)) for h in s.search(q, limit=10)] for q in parsed
                ]

            run()  # warm caches
            secs, out = _timed(run, repeat)
            res[f"search.{name}"] = {
                "s": secs,
                "ms_per_query": secs / len(qs) * 1000,
                "check": _digest(out),
            }

        and_q = [qp.parse(f"{rng.choice(frequent)} {rng.choice(mid)}") for _ in range(30)]

        def sorted_run():
            return [[h.docnum for h in s.search(q, limit=20, sortedby="price")] for q in and_q]

        secs, out = _timed(sorted_run, repeat)
        res["search.sorted_by_price"] = {"s": secs, "check": _digest(out)}

        def facet_run():
            out = []
            for q in and_q:
                r = s.search(q, limit=10, groupedby=sorting.FieldFacet("cat"))
                out.append(sorted((k, len(v)) for k, v in r.groups().items()))
            return out

        secs, out = _timed(facet_run, repeat)
        res["search.facets_cat"] = {"s": secs, "check": _digest(out)}

        def highlight_run():
            out = []
            for q in and_q[:15]:
                r = s.search(q, limit=10, terms=True)
                out.append([h.highlights("content")[:60] for h in r])
            return out

        secs, out = _timed(highlight_run, repeat)
        res["search.highlight_top10"] = {"s": secs, "check": _digest(out)}


def bench_reuters(tmp: Path, res: Result, repeat: int) -> list[dict]:
    """Index and query the Reuters sample (real English text)."""
    from whoosh import index, qparser

    docs = reuters_corpus(copies=8)
    d = tempfile.mkdtemp(dir=tmp)
    ix = index.create_in(d, _schema())

    def build():
        w = ix.writer(limitmb=256)
        for doc in docs:
            w.add_document(**doc)
        w.commit()

    secs, _ = _timed(build, 1)
    res["reuters.index"] = {"s": secs, "docs_per_s": len(docs) / secs, "check": ix.doc_count()}
    queries = [
        "trade",
        "oil prices",
        '"interest rates"',
        '"united states"',
        "bank AND loan",
        "export*",
        "comp*",
        '"said it"',
        "wheat OR corn OR grain",
        "dollar NOT yen",
    ]
    with ix.searcher() as s:
        qp = qparser.QueryParser("content", ix.schema)
        parsed = [qp.parse(q) for q in queries]

        def run():
            return [[(h.docnum, round(h.score, 5)) for h in s.search(q, limit=10)] for q in parsed]

        run()
        secs, out = _timed(run, repeat)
        res["reuters.search_10q"] = {"s": secs, "check": _digest(out)}
    return docs


# ------------------------------------------------------------------------ vectors


def bench_vectors(res: Result, n: int, dim: int = 384) -> None:
    """NumpyProvider and HnswlibProvider: add (one by one and bulk) and search."""
    import numpy as np

    from whoosh_modern.vector.numpy_provider import NumpyProvider

    rng = np.random.default_rng(3)
    vecs = rng.standard_normal((n, dim)).astype("float32")
    pairs = [(f"v{i}", vecs[i].tolist()) for i in range(n)]
    queries = rng.standard_normal((200, dim)).astype("float32").tolist()

    def one_by_one():
        p = NumpyProvider()
        for pair in pairs:
            p.add([pair])
        return p

    secs, p = _timed(one_by_one, 1)
    res["vector.numpy_add_one_by_one"] = {"s": secs, "check": len(p._doc_ids)}

    def bulk():
        q = NumpyProvider()
        q.add(pairs)
        return q

    secs, p = _timed(bulk, 3)
    res["vector.numpy_add_bulk"] = {"s": secs, "check": len(p._doc_ids)}

    def search():
        return [[h.doc_id for h in p.search(v, k=10)] for v in queries]

    secs, out = _timed(search, 3)
    res["vector.numpy_search_200"] = {"s": secs, "check": _digest(out)}

    try:
        from whoosh_modern.vector.hnswlib_provider import HnswlibProvider
    except ImportError:
        res["vector.hnswlib"] = {"unavailable": "hnswlib not installed"}
        return

    def hnsw_add():
        h = HnswlibProvider(dimension=dim, space="cosine", max_elements=n + 10)
        h.add(pairs)
        return h

    secs, h = _timed(hnsw_add, 1)
    res["vector.hnswlib_add_bulk"] = {"s": secs}

    def hnsw_search():
        return [[x.doc_id for x in h.search(v, k=10)] for v in queries]

    secs, out = _timed(hnsw_search, 3)
    # HNSW is approximate and multi-threaded: report the time, not a strict hash.
    res["vector.hnswlib_search_200"] = {"s": secs, "check": f"{len(out)} queries"}


# ---------------------------------------------------------------- model workloads


def bench_embeddings(texts: list[str], res: Result) -> Any:
    """LibEmbeddingProvider throughput (batch and single), model ``fast``."""
    try:
        from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider

        prov = LibEmbeddingProvider(model_name="fast", offline=True)
        prov.embed("warm up")
    except Exception as exc:  # noqa: BLE001 - any load failure means "skip"
        res["embed"] = {"unavailable": f"{type(exc).__name__}: {str(exc)[:120]}"}
        return None
    secs, vecs = _timed(lambda: prov.embed_batch(texts), 1)
    res["embed.batch"] = {
        "s": secs,
        "texts_per_s": len(texts) / secs,
        "check": _digest([round(x, 3) for x in vecs[0][:8]]),
    }
    singles = texts[:200]
    secs, _ = _timed(lambda: [prov.embed(t) for t in singles], 1)
    res["embed.single_200"] = {"s": secs, "texts_per_s": len(singles) / secs}
    return prov, vecs


def bench_cache(prov: Any, texts: list[str], res: Result) -> None:
    """Embedding cache: repeated queries and re-embedding unchanged documents.

    Queries follow a Zipf law over 200 distinct strings (search logs repeat
    popular queries). Redis runs only when ``WHOOSH_NG_REDIS_URL`` is set.
    """
    import os
    import uuid

    import numpy as np

    from whoosh_modern.cache import MemoryCacheBackend, RedisCacheBackend
    from whoosh_modern.embeddings.caching import CachingEmbeddingProvider

    rng = random.Random(5)
    distinct = [" ".join(t.split()[:6]) for t in texts[:200]]
    weights = [1.0 / (i + 1) for i in range(len(distinct))]
    queries = rng.choices(distinct, weights, k=1000)

    def check(vecs: list[Any]) -> str:
        return _digest([round(float(x), 3) for v in vecs[:5] for x in np.asarray(v)[:4]])

    secs, vecs = _timed(lambda: [prov.embed(q) for q in queries], 1)
    res["cache.queries_none"] = {"s": secs, "q_per_s": len(queries) / secs, "check": check(vecs)}

    backends: list[tuple[str, Any]] = [("memory", MemoryCacheBackend())]
    url = os.environ.get("WHOOSH_NG_REDIS_URL")
    if url:
        backends.append(("redis", RedisCacheBackend(url, prefix=f"bench-{uuid.uuid4().hex}:")))
    docs = texts[:1000]
    for name, backend in backends:
        try:
            cached = CachingEmbeddingProvider(prov, backend)
            secs, vecs = _timed(lambda c=cached: [c.embed(q) for q in queries], 1)
            res[f"cache.queries_{name}"] = {
                "s": secs,
                "q_per_s": len(queries) / secs,
                "hit_rate": backend.stats()["hit_rate"],
                "check": check(vecs),
            }
            cold, _ = _timed(lambda c=cached: c.embed_batch(docs), 1)
            warm, vecs = _timed(lambda c=cached: c.embed_batch(docs), 1)
            res[f"cache.reembed_{name}"] = {
                "cold_s": cold,
                "warm_s": warm,
                "speedup": cold / warm if warm else None,
            }
        finally:
            backend.clear()


def bench_hybrid(
    docs: list[dict], prov: Any, vecs: list, tmp: Path, res: Result, repeat: int
) -> None:
    """HybridSearcher weighted and RRF fusion over BM25 + numpy vectors."""
    from whoosh import index
    from whoosh_modern.searching.hybrid import HybridSearcher
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    d = tempfile.mkdtemp(dir=tmp)
    ix = index.create_in(d, _schema())
    w = ix.writer(limitmb=256)
    for doc in docs:
        w.add_document(**doc)
    w.commit()
    vp = NumpyProvider()
    vp.add([(doc["id"], v) for doc, v in zip(docs, vecs, strict=True)])
    queries = [
        "oil prices",
        "interest rates",
        "bank loan",
        "wheat exports",
        "dollar yen",
        "trade deficit",
        "profit rose",
        "takeover bid",
        "crude output",
        "stock split",
    ]
    qvecs = prov.embed_batch(queries)
    with ix.searcher() as s:
        hs = HybridSearcher(s, vp, id_field="id")
        for method in ("weighted", "rrf"):

            def run(method=method):
                return [
                    [
                        r.doc_id
                        for r in hs.search(q, query_vector=v, limit=10, method=method, vector_k=50)
                    ]
                    for q, v in zip(queries, qvecs, strict=True)
                ]

            run()
            secs, out = _timed(run, repeat)
            res[f"hybrid.{method}_10q"] = {"s": secs, "check": _digest(out)}


def bench_rerank(docs: list[dict], res: Result) -> None:
    """LibEmbeddingReranker on top-20 candidates, model BAAI/bge-reranker-base."""
    try:
        from whoosh_modern.reranking.libembedding_reranker import LibEmbeddingReranker

        rr = LibEmbeddingReranker("BAAI/bge-reranker-base", offline=True)
        rr.rerank("warm up", ["a", "b"])
    except Exception as exc:  # noqa: BLE001
        res["rerank"] = {"unavailable": f"{type(exc).__name__}: {str(exc)[:120]}"}
        return
    queries = ["oil prices", "interest rates", "bank loan", "wheat exports", "dollar yen"]
    cands = [d["content"][:512] for d in docs[:20]]
    secs, out = _timed(lambda: [rr.rerank(q, cands, top_k=5) for q in queries], 1)
    pairs = len(queries) * len(cands)
    res["rerank.top20_5q"] = {
        "s": secs,
        "pairs_per_s": pairs / secs,
        "check": _digest([[i for i, _ in r] for r in out]),
    }


def bench_sparse(docs: list[dict], tmp: Path, res: Result, repeat: int) -> None:
    """SPARSE field indexing + SparseQuery, synthetic weights and SPLADE output."""
    from whoosh import fields, index
    from whoosh_modern.sparse.field import SPARSE, SparseQuery

    rng = random.Random(5)
    vocab = [f"t{i}" for i in range(30000)]

    def synth():
        return {t: round(rng.random() * 3, 3) for t in rng.sample(vocab, 120)}

    sdocs = [{"id": f"s{i}", "sp": synth()} for i in range(10000)]
    squeries = [synth() for _ in range(50)]
    schema = fields.Schema(id=fields.ID(stored=True), sp=SPARSE())

    def build(rows=sdocs):
        d = tempfile.mkdtemp(dir=tmp)
        ix = index.create_in(d, schema)
        w = ix.writer(limitmb=256)
        for row in rows:
            w.add_document(**row)
        w.commit()
        return ix

    secs, ix = _timed(build, 1)
    res["sparse.synthetic_index_10k"] = {"s": secs, "check": ix.doc_count()}
    with ix.searcher() as s:

        def run():
            return [
                [(h["id"], round(h.score, 4)) for h in s.search(SparseQuery("sp", q), limit=10)]
                for q in squeries
            ]

        run()
        secs, out = _timed(run, repeat)
        res["sparse.synthetic_search_50q"] = {"s": secs, "check": _digest(out)}

    try:
        from whoosh_modern.sparse.encoders import LibEmbeddingSparseEncoder

        enc = LibEmbeddingSparseEncoder(offline=True)
        enc.encode(["warm up"])
    except Exception as exc:  # noqa: BLE001
        res["sparse.splade"] = {"unavailable": f"{type(exc).__name__}: {str(exc)[:120]}"}
        return
    texts = [d["content"][:1000] for d in docs[:300]]
    secs, enc_vecs = _timed(lambda: enc.encode(texts), 1)
    res["sparse.splade_encode_300"] = {"s": secs, "texts_per_s": len(texts) / secs}
    rows = [{"id": f"e{i}", "sp": v} for i, v in enumerate(enc_vecs)]
    secs, eix = _timed(lambda: build(rows), 1)
    res["sparse.splade_index_300"] = {"s": secs, "check": eix.doc_count()}
    qv = enc.encode_query(["oil prices", "interest rates", "bank loan"])
    with eix.searcher() as s:
        out = [[h["id"] for h in s.search(SparseQuery("sp", q), limit=5)] for q in qv]
    res["sparse.splade_search_3q"] = {"check": _digest(out)}


def bench_expansion(ix: Any, words: list[str], res: Result, repeat: int) -> None:
    """DictionaryExpander and pseudo-relevance feedback on the Zipf index."""
    from whoosh import qparser
    from whoosh_modern.query_expansion.dictionary_expander import DictionaryExpander
    from whoosh_modern.query_expansion.prf import PseudoRelevanceFeedbackExpander
    from whoosh_modern.query_expansion.query_builder import QueryExpander

    rng = random.Random(13)
    synonyms = {w: rng.sample(words[100:3000], 3) for w in words[100:3000]}
    qp = qparser.QueryParser("content", ix.schema)
    queries = [
        qp.parse(f"{rng.choice(words[100:3000])} {rng.choice(words[100:3000])}") for _ in range(30)
    ]
    with ix.searcher() as s:
        for name, exp in (
            ("dictionary", DictionaryExpander(synonyms)),
            ("prf", PseudoRelevanceFeedbackExpander(top_docs=10, max_terms=5)),
        ):
            qe = QueryExpander(exp, "content")

            def run(qe=qe):
                out = []
                for q in queries:
                    eq, _ = qe.expand_query(q, s)
                    out.append([h.docnum for h in s.search(eq, limit=10)])
                return out

            run()
            secs, out = _timed(run, repeat)
            res[f"expansion.{name}_30q"] = {"s": secs, "check": _digest(out)}


# --------------------------------------------------------------------------- main


def run_all(args: argparse.Namespace) -> Result:
    """Run every section and return the results."""
    import whoosh

    res: Result = {"_meta": {"whoosh_file": whoosh.__file__, "python": sys.version.split()[0]}}
    tmp = Path(tempfile.mkdtemp(prefix="bench_suite_"))
    try:
        docs, words = zipf_corpus(args.docs)
        sections = set(args.only.split(",")) if args.only else None

        def want(name: str) -> bool:
            return sections is None or name in sections

        def step(name: str, fn: Callable[[], Any]) -> Any:
            t = time.perf_counter()
            out = fn()
            print(f"  [{name}] {time.perf_counter() - t:.1f}s", file=sys.stderr, flush=True)
            return out

        ix = step("indexing", lambda: bench_indexing(docs, tmp, res))
        if want("search"):
            step("search", lambda: bench_search(ix, words, res, args.repeat))
        if want("expansion"):
            step("expansion", lambda: bench_expansion(ix, words, res, args.repeat))
        rdocs = step("reuters", lambda: bench_reuters(tmp, res, args.repeat))
        if want("vectors"):
            step("vectors", lambda: bench_vectors(res, args.vectors))
        if want("sparse"):
            step("sparse", lambda: bench_sparse(rdocs, tmp, res, args.repeat))
        if not args.skip_models:
            texts = [d["content"][:1000] for d in rdocs[:2000]]
            emb = step("embeddings", lambda: bench_embeddings(texts, res))
            if emb is not None and want("cache"):
                step("cache", lambda: bench_cache(emb[0], texts, res))
            if emb is not None and want("hybrid"):
                prov, vecs = emb
                step(
                    "hybrid", lambda: bench_hybrid(rdocs[:2000], prov, vecs, tmp, res, args.repeat)
                )
            if want("rerank"):
                step("rerank", lambda: bench_rerank(rdocs, res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return res


def compare(before_path: str, after_path: str) -> None:
    """Print a side-by-side table of two result files."""
    before = json.loads(Path(before_path).read_text())
    after = json.loads(Path(after_path).read_text())
    print(f"{'workload':38} {'before':>10} {'after':>10} {'speedup':>8}  checksum")
    for key in sorted(set(before) | set(after)):
        if key.startswith("_"):
            continue
        b, a = before.get(key, {}), after.get(key, {})
        if "unavailable" in b or "unavailable" in a:
            print(f"{key:38} unavailable: {b.get('unavailable') or a.get('unavailable')}")
            continue
        bs, as_ = b.get("s"), a.get("s")
        same = (
            "same"
            if b.get("check") == a.get("check")
            else f"DIFF {b.get('check')} {a.get('check')}"
        )
        if bs is None or as_ is None:
            print(f"{key:38} {'':>10} {'':>10} {'':>8}  {same}")
            continue
        print(f"{key:38} {bs * 1000:9.0f}ms {as_ * 1000:9.0f}ms {bs / as_:7.2f}x  {same}")


def main() -> None:
    """Parse arguments and run or compare."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--docs", type=int, default=20000, help="Zipf corpus size")
    ap.add_argument("--vectors", type=int, default=20000, help="vectors for the vector section")
    ap.add_argument("--repeat", type=int, default=3, help="repeats per timed search workload")
    ap.add_argument(
        "--only", default="", help="comma list: search,expansion,vectors,sparse,cache,hybrid,rerank"
    )
    ap.add_argument("--skip-models", action="store_true", help="skip embedding, hybrid and rerank")
    ap.add_argument("--json", help="write results to this file")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    args = ap.parse_args()
    if args.compare:
        compare(*args.compare)
        return
    res = run_all(args)
    text = json.dumps(res, indent=1, default=str)
    if args.json:
        Path(args.json).write_text(text)
    for key, val in res.items():
        if not key.startswith("_"):
            print(key, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in val.items()})


if __name__ == "__main__":
    main()
