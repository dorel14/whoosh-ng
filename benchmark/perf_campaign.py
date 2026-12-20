"""Reproducible performance campaign, runnable under Whoosh 2.7 and whoosh-NG.

The workloads only use the API common to the original Whoosh 2.7 and the
whoosh-NG core (``whoosh.index.create_in``, ``writer.add_document``,
``commit``, ``searcher.search``, ``QueryParser``, ``whoosh.sorting``), so the
SAME file measures both engines. Run it once per engine, each time with the
interpreter / ``PYTHONPATH`` of that engine, then compare with
``benchmark/run_perf_campaign.py``.

The dataset is synthetic and fully deterministic (seeded generator, Zipf word
frequencies, suffixed word forms) so both engines index byte-identical
documents without any external download.

Measures: indexing throughput (single commit and 10 commits), commit time,
optimize time, search latency (P50/P95/P99 per query family), index size and
peak working set. Every measure is repeated and reported as median plus
min/max and IQR. A warm-up pass precedes the timed runs.

whoosh-NG-only extras (``BatchIndexWriter``, analyzer cache, stemmer cache)
run only when ``whoosh_modern`` is importable.

Usage::

    python benchmark/perf_campaign.py --sizes 20000,50000 --runs 5
    python benchmark/perf_campaign.py --sizes 500 --runs 1 --out-dir tmp
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

SEED = 20260101
CATEGORIES = [f"cat{i:02d}" for i in range(20)]
RESULT_MARKER = "PERF_CAMPAIGN_JSON="
"""Stdout prefix of the line carrying the result path (read by the runner)."""

QUERY_FAMILIES = ("term", "multi_term", "phrase", "prefix", "wildcard", "facets", "sorting")
QUERIES_PER_FAMILY = 100
CHECK_QUERIES = 40  # exact hit counts are verified on the first 40 queries of each family
COMMIT_BATCHES = 10

_SYLLABLES = [a + b for a in "bcdfghklmnprstvz" for b in "aeiou"]
_SUFFIXES = ["", "", "", "s", "ed", "ing", "ly", "tion", "er", "ness"]


# --------------------------------------------------------------------------
# Dataset
# --------------------------------------------------------------------------


def make_vocab(rng: random.Random, size: int = 20000) -> list[str]:
    """Build a deterministic vocabulary of pseudo-words (3+ letters)."""
    words: set[str] = set()
    out: list[str] = []
    while len(out) < size:
        root = "".join(rng.choice(_SYLLABLES) for _ in range(rng.randint(2, 3)))
        word = root + rng.choice(_SUFFIXES)
        if word not in words:
            words.add(word)
            out.append(word)
    return out


def make_docs(n: int, seed: int = SEED) -> list[dict[str, Any]]:
    """Generate ``n`` deterministic documents.

    Args:
        n: Number of documents.
        seed: Seed of the generator.

    Returns:
        List of field dicts: id, title, body, category, price, year.
    """
    rng = random.Random(seed)
    vocab = make_vocab(rng)
    cum: list[float] = []
    total = 0.0
    for rank in range(1, len(vocab) + 1):
        total += 1.0 / rank
        cum.append(total)
    docs = []
    for i in range(n):
        title = " ".join(rng.choices(vocab, cum_weights=cum, k=rng.randint(4, 8)))
        body = " ".join(rng.choices(vocab, cum_weights=cum, k=rng.randint(30, 60)))
        docs.append(
            {
                "id": f"d{i}",
                "title": title,
                "body": body,
                "category": CATEGORIES[rng.randrange(len(CATEGORIES))],
                "price": rng.randint(1, 100000),
                "year": rng.randint(1990, 2026),
            }
        )
    return docs


def make_schema() -> Any:
    """Schema using only fields common to Whoosh 2.7 and whoosh-NG."""
    from whoosh.fields import ID, NUMERIC, TEXT, Schema

    return Schema(
        id=ID(stored=True, unique=True),
        title=TEXT(stored=True),
        body=TEXT,
        category=ID(stored=True),
        price=NUMERIC(int, sortable=True, stored=True),
        year=NUMERIC(int, stored=True),
    )


def make_queries(docs: list[dict[str, Any]], seed: int = SEED + 1) -> dict[str, list[str]]:
    """Build the fixed query set (query strings per family), seeded."""
    rng = random.Random(seed)
    sample = [docs[rng.randrange(len(docs))] for _ in range(QUERIES_PER_FAMILY)]
    qs: dict[str, list[str]] = {f: [] for f in QUERY_FAMILIES}
    for d in sample:
        w = d["body"].split()
        qs["term"].append(w[rng.randrange(len(w))])
        qs["multi_term"].append(" ".join(rng.sample(w, 3)))
        j = rng.randrange(len(w) - 1)
        qs["phrase"].append(f'"{w[j]} {w[j + 1]}"')
        base = w[rng.randrange(len(w))]
        qs["prefix"].append(base[:4] + "*")
        qs["wildcard"].append(base[:2] + "?" + base[3:5] + "*")
        t = w[rng.randrange(len(w))]
        qs["facets"].append(t)
        qs["sorting"].append(t)
    return qs


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def spread(values: list[float]) -> dict[str, Any]:
    """Median, min, max, IQR (nearest-rank quartiles) and raw values."""
    s = sorted(values)
    n = len(s)

    def q(p: float) -> float:
        return s[min(n - 1, int(p * n))]

    return {
        "median": statistics.median(s),
        "min": s[0],
        "max": s[-1],
        "iqr": q(0.75) - q(0.25) if n >= 4 else s[-1] - s[0],
        "runs": [round(v, 6) for v in values],
    }


def percentile(sorted_values: list[float], p: float) -> float:
    """Nearest-rank percentile of an already sorted list."""
    idx = max(0, min(len(sorted_values) - 1, int(round(p * len(sorted_values) + 0.5)) - 1))
    return sorted_values[idx]


def dir_size(path: str) -> int:
    """Total size in bytes of a directory tree."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
    return total


def peak_rss_mb() -> float | None:
    """Peak working set of this process in MB (Windows), else peak RSS."""
    try:
        import psutil

        info = psutil.Process().memory_info()
        peak = getattr(info, "peak_wset", None)
        if peak is not None:
            return round(peak / 1e6, 1)
    except Exception:
        pass
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(rss * (1 if sys.platform == "darwin" else 1024) / 1e6, 1)
    except Exception:
        return None


def environment() -> dict[str, Any]:
    """Describe the machine, interpreter and engine."""
    import whoosh

    ng = importlib.util.find_spec("whoosh_modern") is not None
    env: dict[str, Any] = {
        "engine": "whoosh-ng" if ng else "whoosh-2.7",
        "whoosh_version": ".".join(str(x) for x in whoosh.__version__),
        "whoosh_path": str(Path(whoosh.__file__).parent),
        "python": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "os": platform.platform(),
        "cpu": platform.processor(),
        "cpu_count": os.cpu_count(),
    }
    try:
        import psutil

        env["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
        env["psutil"] = psutil.__version__
    except ImportError:
        env["ram_gb"] = None
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
                capture_output=True,
                text=True,
                timeout=30,
            ).stdout.strip()
            if out:
                env["cpu"] = out
        except Exception:
            pass
    repo = Path(__file__).resolve().parent.parent
    try:
        env["git_commit"] = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain", "--", "src", "benchmark"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
        env["git_dirty"] = bool(dirty)
    except Exception:
        env["git_commit"] = None
    return env


# --------------------------------------------------------------------------
# Workloads
# --------------------------------------------------------------------------


def _index_once(docs: list[dict[str, Any]], batches: int, limitmb: int = 256) -> dict[str, Any]:
    """Index ``docs`` in ``batches`` commits and time each phase."""
    from whoosh.index import create_in

    d = tempfile.mkdtemp(prefix="perfc_")
    try:
        ix = create_in(d, make_schema())
        step = max(1, len(docs) // batches)
        t_add = t_commit = 0.0
        t_total0 = time.perf_counter()
        for start in range(0, len(docs), step):
            chunk = docs[start : start + step]
            w = ix.writer(limitmb=limitmb)
            t0 = time.perf_counter()
            for doc in chunk:
                w.add_document(**doc)
            t1 = time.perf_counter()
            w.commit()
            t2 = time.perf_counter()
            t_add += t1 - t0
            t_commit += t2 - t1
        total = time.perf_counter() - t_total0
        size_before = dir_size(d)
        segs_before = len(ix.leaf_readers()) if hasattr(ix, "leaf_readers") else None
        t0 = time.perf_counter()
        ix.optimize()
        t_opt = time.perf_counter() - t0
        with ix.searcher() as s:
            count = s.doc_count()
        return {
            "total": total,
            "add": t_add,
            "commit": t_commit,
            "optimize": t_opt,
            "size_bytes": size_before,
            "size_optimized_bytes": dir_size(d),
            "segments_before_optimize": segs_before,
            "doc_count": count,
        }
    finally:
        shutil.rmtree(d, ignore_errors=True)


def bench_indexing(docs: list[dict[str, Any]], runs: int, warmup: bool) -> dict[str, Any]:
    """Indexing throughput, commit and optimize time for one dataset size."""
    n = len(docs)
    out: dict[str, Any] = {"docs": n, "runs": runs}
    for label, batches in (("single_commit", 1), ("batched_commits", COMMIT_BATCHES)):
        if warmup:
            _index_once(docs[: min(n, 2000)], batches)
        res = [_index_once(docs, batches) for _ in range(runs)]
        assert all(r["doc_count"] == n for r in res), "doc count mismatch"
        entry = {
            "docs_per_s": spread([n / r["total"] for r in res]),
            "total_s": spread([r["total"] for r in res]),
            "add_s": spread([r["add"] for r in res]),
            "commit_s": spread([r["commit"] for r in res]),
            "optimize_s": spread([r["optimize"] for r in res]),
            "index_size_mb": round(res[0]["size_bytes"] / 1e6, 2),
            "index_size_optimized_mb": round(res[0]["size_optimized_bytes"] / 1e6, 2),
            "segments_before_optimize": res[0]["segments_before_optimize"],
            "doc_count": res[0]["doc_count"],
        }
        out[label] = entry
    out["peak_rss_mb_after"] = peak_rss_mb()
    return out


def _search_pass(searcher: Any, parsed: dict[str, list[Any]]) -> dict[str, list[float]]:
    from whoosh.sorting import FieldFacet

    lat: dict[str, list[float]] = {}
    for fam, queries in parsed.items():
        times = []
        for q in queries:
            t0 = time.perf_counter()
            if fam == "facets":
                searcher.search(q, limit=10, groupedby="category")
            elif fam == "sorting":
                searcher.search(q, limit=10, sortedby=FieldFacet("price"))
            else:
                searcher.search(q, limit=10)
            times.append((time.perf_counter() - t0) * 1000.0)
        lat[fam] = times
    return lat


def bench_search(docs: list[dict[str, Any]], runs: int) -> dict[str, Any]:
    """Search latency per query family on a freshly built, optimized index."""
    from whoosh.index import create_in
    from whoosh.qparser import QueryParser
    from whoosh.sorting import FieldFacet

    d = tempfile.mkdtemp(prefix="perfc_s_")
    try:
        ix = create_in(d, make_schema())
        w = ix.writer(limitmb=256)
        for doc in docs:
            w.add_document(**doc)
        w.commit()
        qs = make_queries(docs)
        parser = QueryParser("body", ix.schema)
        parsed = {fam: [parser.parse(q) for q in lst] for fam, lst in qs.items()}
        out: dict[str, Any] = {"docs": len(docs), "queries_per_family": QUERIES_PER_FAMILY}
        with ix.searcher() as s:
            # Correctness pass (not timed): exact hit counts and top-10 ids.
            hits: dict[str, list[int]] = {}
            top: dict[str, list[list[str]]] = {}
            for fam, lst in parsed.items():
                hits[fam] = []
                top[fam] = []
                for q in lst[:CHECK_QUERIES]:
                    if fam == "sorting":
                        r = s.search(q, limit=None, sortedby=FieldFacet("price"))
                    else:
                        r = s.search(q, limit=None)
                    hits[fam].append(len(r))
                    top[fam].append([h["id"] for h in r[:10]] if fam != "sorting" else [])
            out["hits"] = hits
            out["top10_ids"] = {
                f: v for f, v in top.items() if f in ("term", "multi_term", "phrase")
            }
            _search_pass(s, parsed)  # warm-up
            passes = [_search_pass(s, parsed) for _ in range(runs)]
            lat: dict[str, Any] = {}
            for fam in parsed:
                per_run = []
                for p in passes:
                    sv = sorted(p[fam])
                    per_run.append(
                        (percentile(sv, 0.50), percentile(sv, 0.95), percentile(sv, 0.99))
                    )
                lat[fam] = {
                    "p50_ms": spread([r[0] for r in per_run]),
                    "p95_ms": spread([r[1] for r in per_run]),
                    "p99_ms": spread([r[2] for r in per_run]),
                    "mean_hits": round(statistics.mean(hits[fam]), 1),
                }
            out["latency"] = lat
            out["facet_sample_groups"] = len(
                s.search(parsed["facets"][0], limit=10, groupedby="category").groups() or {}
            )
        out["index_size_mb"] = round(dir_size(d) / 1e6, 2)
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def probe_rss(n: int) -> float | None:
    """Peak working set of a fresh process that indexes ``n`` docs in one commit."""
    proc = subprocess.run(
        [sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--probe-rss", str(n)],
        capture_output=True,
        text=True,
        timeout=3600,
    )
    for line in proc.stdout.splitlines()[::-1]:
        if line.startswith("PEAK_RSS_MB="):
            return float(line.split("=", 1)[1])
    return None


# --------------------------------------------------------------------------
# whoosh-NG extras
# --------------------------------------------------------------------------


def bench_ng_extras(docs: list[dict[str, Any]], runs: int) -> dict[str, Any]:
    """BatchIndexWriter, analyzer cache and stemmer cache (whoosh-NG only)."""
    from whoosh.index import create_in
    from whoosh_modern.analysis import StemmingAnalyzer
    from whoosh_modern.indexing.batch_writer import BatchIndexWriter
    from whoosh_modern.profiling.field.analyzer_cache import FieldAnalyzerCache

    extras: dict[str, Any] = {"docs": len(docs)}

    def batch_run() -> float:
        d = tempfile.mkdtemp(prefix="perfc_b_")
        try:
            ix = create_in(d, make_schema())
            bw = BatchIndexWriter(ix, batch_size=5000, limitmb=256)
            t0 = time.perf_counter()
            for i in range(0, len(docs), 5000):
                bw.add_batch(docs[i : i + 5000])
            bw.close()
            return time.perf_counter() - t0
        finally:
            shutil.rmtree(d, ignore_errors=True)

    batch_run()
    ts = [batch_run() for _ in range(runs)]
    extras["batch_index_writer_docs_per_s"] = spread([len(docs) / t for t in ts])

    # Analyzer cache on/off on a low-cardinality field (the title-like value
    # repeats): analysis of ``category`` + ``year`` strings, repeated.
    values = [f"{d['category']} {d['year']}" for d in docs]
    analyzer = StemmingAnalyzer()

    def analyse_plain() -> float:
        t0 = time.perf_counter()
        for v in values:
            [t.text for t in analyzer(v)]
        return time.perf_counter() - t0

    def analyse_cached() -> float:
        fc = FieldAnalyzerCache(analyzer, ["f"], cache_size=50000)
        t0 = time.perf_counter()
        for v in values:
            [t.text for t in fc.analyze("f", v)]
        extras["analyzer_cache_hit_rate"] = round(fc.hit_rate, 3)
        return time.perf_counter() - t0

    analyse_plain()
    plain = [analyse_plain() for _ in range(runs)]
    analyse_cached()
    cached = [analyse_cached() for _ in range(runs)]
    extras["analyzer_cache"] = {
        "values": len(values),
        "off_s": spread(plain),
        "on_s": spread(cached),
        "speedup": round(statistics.median(plain) / statistics.median(cached), 2),
    }

    # StemmingAnalyzer with and without the stemmer LRU cache on body text.
    bodies = [d["body"] for d in docs[: max(1, len(docs) // 4)]]

    def stem_run(cachesize: int | None) -> float:
        an = StemmingAnalyzer(cachesize=cachesize)
        t0 = time.perf_counter()
        for b in bodies:
            [t.text for t in an(b)]
        return time.perf_counter() - t0

    stem_run(50000)
    stem_run(None)
    on = [stem_run(50000) for _ in range(runs)]
    off = [stem_run(None) for _ in range(runs)]
    extras["stemming_cache"] = {
        "texts": len(bodies),
        "cache_on_s": spread(on),
        "cache_off_s": spread(off),
        "speedup": round(statistics.median(off) / statistics.median(on), 2),
    }
    return extras


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------


def run_campaign(
    sizes: list[int],
    runs: int = 5,
    runs_large: int = 3,
    large_threshold: int = 50000,
    search_size: int | None = None,
    rss_probe: bool = True,
    log: Any = None,
) -> dict[str, Any]:
    """Run every workload and return the result dict."""
    if log is None:

        def log(msg: str) -> None:
            print(f"{time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)

    env = environment()
    result: dict[str, Any] = {
        "date": datetime.date.today().isoformat(),
        "env": env,
        "config": {
            "sizes": sizes,
            "runs": runs,
            "runs_large": runs_large,
            "large_threshold": large_threshold,
            "seed": SEED,
            "commit_batches": COMMIT_BATCHES,
        },
        "indexing": {},
    }
    largest = max(sizes)
    docs_all = make_docs(largest)
    for n in sizes:
        r = runs_large if n >= large_threshold else runs
        log(f"[{env['engine']}] indexing {n} docs ({r} runs + warm-up)")
        result["indexing"][str(n)] = bench_indexing(docs_all[:n], r, warmup=True)
    sn = search_size or min(sizes[0] if len(sizes) == 1 else sorted(sizes)[0], largest)
    log(f"[{env['engine']}] search on {sn} docs ({runs} runs + warm-up)")
    result["search"] = bench_search(docs_all[:sn], runs)
    if rss_probe:
        log(f"[{env['engine']}] RSS probe on {largest} docs")
        result["peak_rss_probe"] = {"docs": largest, "peak_working_set_mb": probe_rss(largest)}
    if importlib.util.find_spec("whoosh_modern") is not None:
        log(f"[{env['engine']}] whoosh-NG extras")
        result["ng_extras"] = bench_ng_extras(docs_all[: min(sorted(sizes)[0], 20000)], runs)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default="20000,50000", help="comma-separated doc counts")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--runs-large", type=int, default=3, help="runs for sizes >= 50000")
    ap.add_argument("--search-size", type=int, default=None, help="docs in the search index")
    ap.add_argument("--no-rss-probe", action="store_true")
    ap.add_argument("--out-dir", default=str(Path(__file__).parent / "results"))
    ap.add_argument("--probe-rss", type=int, default=0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    if args.probe_rss:
        docs = make_docs(args.probe_rss)
        from whoosh.index import create_in

        d = tempfile.mkdtemp(prefix="perfc_rss_")
        ix = create_in(d, make_schema())
        w = ix.writer(limitmb=256)
        for doc in docs:
            w.add_document(**doc)
        w.commit()
        print(f"PEAK_RSS_MB={peak_rss_mb()}")
        shutil.rmtree(d, ignore_errors=True)
        return 0

    sizes = [int(x) for x in args.sizes.split(",")]
    result = run_campaign(
        sizes,
        runs=args.runs,
        runs_large=args.runs_large,
        search_size=args.search_size,
        rss_probe=not args.no_rss_probe,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"perf_campaign_{result['env']['engine']}_{result['date']}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8", newline="\n")
    print(f"{RESULT_MARKER}{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
