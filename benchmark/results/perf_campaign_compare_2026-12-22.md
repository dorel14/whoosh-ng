# Performance campaign, whoosh-NG vs Whoosh 2.7 (2026-12-22)

- Machine: Intel(R) Core(TM) i7-1065G7 CPU @ 1.30GHz, 8 threads, 15.7 GB RAM, Windows-11-10.0.26300-SP0
- Python: whoosh-NG 3.12.10, Whoosh 2.7 3.12.10
- whoosh-NG: version 7.1.0 (git 4ac79b61d4)
- Whoosh: version 2.7.4 (PyPI)
- Config: {"sizes": [20000, 50000], "runs": 5, "runs_large": 3, "large_threshold": 50000, "seed": 20260101, "commit_batches": 10}

Median over the runs, with min-max in brackets. Ratio is whoosh-NG / Whoosh 2.7.
For throughput a ratio above 1 favours whoosh-NG; for times, latencies and sizes a ratio below 1 does.

| Measure | Unit | whoosh-NG | Whoosh 2.7 | Ratio NG/2.7 |
|---|---|---|---|---|
| Indexing 20000 docs, single_commit | docs/s | 1,548 [1,138-1,580] | 932 [794-960] | 1.66 |
| Commit time 20000 docs, single_commit | s | 6.33 [5.56-8.27] | 15.51 [15.24-17.43] | 0.41 |
| Optimize 20000 docs, single_commit | s | 10.63 [8.15-15.91] | 33.05 [32.77-38.25] | 0.32 |
| Index size 20000 docs, single_commit, before optimize | MB | 14.6 [14.6-14.6] | 26.2 [26.2-26.2] | 0.56 |
| Index size 20000 docs, single_commit, after optimize | MB | 14.6 [14.6-14.6] | 26.3 [26.3-26.3] | 0.56 |
| Indexing 20000 docs, batched_commits | docs/s | 1,385 [1,237-1,525] | 735 [735-748] | 1.89 |
| Commit time 20000 docs, batched_commits | s | 8.32 [7.60-9.80] | 21.05 [20.88-21.38] | 0.40 |
| Optimize 20000 docs, batched_commits | s | 14.92 [13.62-17.07] | 37.92 [36.99-38.56] | 0.39 |
| Index size 20000 docs, batched_commits, before optimize | MB | 27.1 [27.1-27.1] | 51.7 [51.7-51.7] | 0.52 |
| Index size 20000 docs, batched_commits, after optimize | MB | 14.6 [14.6-14.6] | 26.3 [26.3-26.3] | 0.56 |
| Indexing 50000 docs, single_commit | docs/s | 1,677 [1,522-1,714] | 638 [625-641] | 2.63 |
| Commit time 50000 docs, single_commit | s | 13.50 [13.04-15.26] | 50.32 [49.42-51.18] | 0.27 |
| Optimize 50000 docs, single_commit | s | 21.47 [19.21-21.73] | 76.95 [76.58-77.20] | 0.28 |
| Index size 50000 docs, single_commit, before optimize | MB | 30.4 [30.4-30.4] | 55.1 [55.1-55.1] | 0.55 |
| Index size 50000 docs, single_commit, after optimize | MB | 30.4 [30.4-30.4] | 55.2 [55.2-55.2] | 0.55 |
| Indexing 50000 docs, batched_commits | docs/s | 1,570 [1,435-1,599] | 816 [815-838] | 1.92 |
| Commit time 50000 docs, batched_commits | s | 17.33 [16.56-18.84] | 46.08 [45.57-46.59] | 0.38 |
| Optimize 50000 docs, batched_commits | s | 27.53 [25.99-31.50] | 84.54 [83.75-85.27] | 0.33 |
| Index size 50000 docs, batched_commits, before optimize | MB | 52.8 [52.8-52.8] | 97.6 [97.6-97.6] | 0.54 |
| Index size 50000 docs, batched_commits, after optimize | MB | 30.4 [30.4-30.4] | 55.2 [55.2-55.2] | 0.55 |
| Search term P50 | ms | 2.39 [2.12-2.59] | 4.49 [3.76-4.79] | 0.53 |
| Search term P95 | ms | 33.61 [32.85-37.73] | 61.65 [59.09-84.79] | 0.55 |
| Search term P99 | ms | 43.56 [39.10-62.10] | 79.15 [68.12-106.99] | 0.55 |
| Search multi_term P50 | ms | 2.19 [2.11-2.51] | 4.55 [3.65-4.79] | 0.48 |
| Search multi_term P95 | ms | 22.06 [17.78-28.99] | 39.37 [37.92-59.51] | 0.56 |
| Search multi_term P99 | ms | 75.72 [74.38-83.68] | 149.79 [131.29-184.83] | 0.51 |
| Search phrase P50 | ms | 1.44 [1.35-1.60] | 2.49 [2.30-2.86] | 0.58 |
| Search phrase P95 | ms | 64.13 [63.02-72.32] | 125.01 [123.23-144.36] | 0.51 |
| Search phrase P99 | ms | 101.56 [96.91-114.01] | 208.59 [185.12-261.89] | 0.49 |
| Search prefix P50 | ms | 2.93 [2.67-3.70] | 3.16 [2.89-3.51] | 0.93 |
| Search prefix P95 | ms | 29.42 [26.90-31.61] | 45.30 [37.12-54.17] | 0.65 |
| Search prefix P99 | ms | 46.89 [40.85-88.35] | 74.39 [55.83-74.56] | 0.63 |
| Search wildcard P50 | ms | 4.77 [4.29-5.24] | 5.08 [4.62-5.20] | 0.94 |
| Search wildcard P95 | ms | 57.80 [51.84-63.24] | 176.95 [174.51-179.26] | 0.33 |
| Search wildcard P99 | ms | 67.45 [64.06-83.02] | 226.97 [214.19-254.21] | 0.30 |
| Search facets P50 | ms | 2.00 [1.80-2.16] | 3.26 [2.85-3.53] | 0.61 |
| Search facets P95 | ms | 69.66 [62.96-73.56] | 109.75 [96.45-114.25] | 0.63 |
| Search facets P99 | ms | 95.74 [74.47-124.27] | 157.55 [113.77-183.30] | 0.61 |
| Search sorting P50 | ms | 1.15 [1.09-1.29] | 1.71 [1.43-1.78] | 0.67 |
| Search sorting P95 | ms | 37.78 [36.81-45.65] | 52.59 [48.71-62.73] | 0.72 |
| Search sorting P99 | ms | 49.01 [44.56-57.22] | 74.06 [62.40-103.78] | 0.66 |
| Top-10 identical, term | queries | 40.0 [40.0-40.0] | 40.0 [40.0-40.0] |  |
| Top-10 identical, multi_term | queries | 40.0 [40.0-40.0] | 40.0 [40.0-40.0] |  |
| Top-10 identical, phrase | queries | 40.0 [40.0-40.0] | 40.0 [40.0-40.0] |  |
| Peak working set, 50000 docs one commit | MB | 748.2 [748.2-748.2] | 395.2 [395.2-395.2] | 1.89 |

## Consistency checks

Document counts and hit counts are identical in both engines for every query.

## whoosh-NG extras (no Whoosh 2.7 equivalent)

- BatchIndexWriter, 20000 docs: 2,021 docs/s [1,999-2,047]
- Analyzer cache, 20000 short values: off 0.194 s, on 0.024 s (x8.07, hit rate 0.963)
- StemmingAnalyzer, 5000 bodies: cache off 0.436 s, on 0.437 s (x1.0)
