---
title: "Performance Benchmarks"
sidebar_position: 64
---

# Performance Benchmarks

How fast is whoosh-NG compared with the original Whoosh 2.7? This page describes a reproducible campaign that runs the same workloads under both engines. Results were measured on an idle machine (see [Results](#results)).

> **Script:** `benchmark/perf_campaign.py` (runner: `benchmark/run_perf_campaign.py`)

## What is measured

The workloads only use the API common to Whoosh 2.7 and the whoosh-NG core (`create_in`, `add_document`, `commit`, `searcher.search`, `QueryParser`, `whoosh.sorting`), so the same file runs under both.

| Measure | Detail |
|---|---|
| Indexing throughput | docs/s on a deterministic synthetic dataset, one commit and 10 commits |
| Commit time | time spent in `commit()` |
| Optimize time | `optimize()` after the batched commits |
| Search latency | P50 / P95 / P99 over 100 fixed queries per family: term, multi-term, phrase, prefix, wildcard, facets, sorting |
| Index size | on disk, before and after optimize |
| Peak memory | peak working set of a fresh process (psutil) |

Each measure has a warm-up, then several timed runs; the report gives the median and the min / max spread. whoosh-NG-only extras (`BatchIndexWriter`, analyzer cache, stemmer cache) are reported in a separate section.

## Consistency checks

The runner asserts that both engines index the same number of documents and return the same hit counts for every checked query, and lists any mismatch.

## Results

Measured on an idle machine on 2026-12-22: Intel Core i7-1065G7 (8 threads), 15.7 GB RAM, Windows 11, Python 3.12.10. whoosh-NG 7.1.0 (git `4ac79b61d4`) against Whoosh 2.7.4 (PyPI). Sizes 20,000 and 50,000 documents, 5 runs (3 for 50,000), seed 20260101, 10 commits for the batched case. Median with [min-max] in brackets; search rows show the P50 / P95 / P99 medians (min-max in the raw files). The ratio is whoosh-NG / Whoosh 2.7: above 1 favours whoosh-NG for throughput, below 1 for times, latencies and sizes.

| Measure | Unit | whoosh-NG | Whoosh 2.7 | Ratio NG/2.7 |
|---|---|---|---|---|
| Indexing 20,000 docs, one commit | docs/s | 1,548 [1,138-1,580] | 932 [794-960] | 1.66 |
| Indexing 20,000 docs, 10 commits | docs/s | 1,385 [1,237-1,525] | 735 [735-748] | 1.89 |
| Indexing 50,000 docs, one commit | docs/s | 1,677 [1,522-1,714] | 638 [625-641] | 2.63 |
| Indexing 50,000 docs, 10 commits | docs/s | 1,570 [1,435-1,599] | 816 [815-838] | 1.92 |
| Commit time, 20,000 docs, one commit | s | 6.33 [5.56-8.27] | 15.51 [15.24-17.43] | 0.41 |
| Commit time, 50,000 docs, one commit | s | 13.50 [13.04-15.26] | 50.32 [49.42-51.18] | 0.27 |
| Optimize time, 20,000 docs, one commit | s | 10.63 [8.15-15.91] | 33.05 [32.77-38.25] | 0.32 |
| Optimize time, 50,000 docs, one commit | s | 21.47 [19.21-21.73] | 76.95 [76.58-77.20] | 0.28 |
| Index size, 50,000 docs, after optimize | MB | 30.4 [30.4-30.4] | 55.2 [55.2-55.2] | 0.55 |
| Search term, P50 / P95 / P99 | ms | 2.39 / 33.61 / 43.56 | 4.49 / 61.65 / 79.15 | 0.53 / 0.55 / 0.55 |
| Search multi-term, P50 / P95 / P99 | ms | 2.19 / 22.06 / 75.72 | 4.55 / 39.37 / 149.79 | 0.48 / 0.56 / 0.51 |
| Search phrase, P50 / P95 / P99 | ms | 1.44 / 64.13 / 101.56 | 2.49 / 125.01 / 208.59 | 0.58 / 0.51 / 0.49 |
| Search prefix, P50 / P95 / P99 | ms | 2.93 / 29.42 / 46.89 | 3.16 / 45.30 / 74.39 | 0.93 / 0.65 / 0.63 |
| Search wildcard, P50 / P95 / P99 | ms | 4.77 / 57.80 / 67.45 | 5.08 / 176.95 / 226.97 | 0.94 / 0.33 / 0.30 |
| Search facets, P50 / P95 / P99 | ms | 2.00 / 69.66 / 95.74 | 3.26 / 109.75 / 157.55 | 0.61 / 0.63 / 0.61 |
| Search sorting, P50 / P95 / P99 | ms | 1.15 / 37.78 / 49.01 | 1.71 / 52.59 / 74.06 | 0.67 / 0.72 / 0.66 |
| Peak working set, 50,000 docs, one commit | MB | 748.2 | 395.2 | 1.89 |

Where whoosh-NG is worse: indexing 50,000 documents in a single commit peaks at 748 MB of working set against 395 MB for Whoosh 2.7 (x1.89). The cause is the posting pool's size estimate: whoosh-NG counts about 64 bytes of overhead per posting where a posting really takes about 150 (Whoosh 2.7 uses 150), so it flushes sorted runs to disk later than `limitmb` says. This is the price of the speed: counting honestly cut the peak to about 420 MB but indexing dropped from about 2,100 to 1,500 docs/s, so the estimate was left unchanged. The knob is `limitmb`: with `ix.writer(limitmb=128)` the same job peaks at about 440 MB at about 1,500 docs/s, and `limitmb=32` at about 175 MB. Two search medians are close to parity (prefix P50 x0.93, wildcard P50 x0.94).

**Consistency.** Document counts and hit counts are identical in both engines for every query, and the top-10 is identical for all 40 compared term, multi-term and phrase queries.

**whoosh-NG extras** (no Whoosh 2.7 equivalent): `BatchIndexWriter`, 20,000 docs: 2,021 docs/s [1,999-2,047]. Analyzer cache, 20,000 short values: 0.194 s off, 0.024 s on (x8.07, hit rate 0.963). `StemmingAnalyzer`, 5,000 bodies: 0.436 s cache off, 0.437 s on (no gain).

Raw data: [`perf_campaign_compare_2026-12-22.md`](https://github.com/dorel14/whoosh-NG/blob/dev/benchmark/results/perf_campaign_compare_2026-12-22.md) (every figure, including the 10-commit sizes) and the JSON files next to it in `benchmark/results/`.

## Reproduce

Both packages are named `whoosh`, so each engine runs in its own interpreter. The runner uses your whoosh-NG environment and creates an isolated venv with Whoosh 2.7.4 (needs `uv`).

```bash
python benchmark/run_perf_campaign.py --sizes 20000,50000 --runs 5 --runs-large 3
```

It writes `perf_campaign_<engine>_<date>.json` and `perf_campaign_compare_<date>.md` in `benchmark/results/`. To run one engine only: `python benchmark/perf_campaign.py --sizes 20000 --runs 5`.

## Caveats

- Single machine, pure Python, one process: results show orders of magnitude, not guarantees.
- Synthetic text (Zipf word frequencies); real corpora behave differently.
- Close other programs before measuring.
