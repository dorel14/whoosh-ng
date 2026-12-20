---
title: "Performance Benchmarks"
sidebar_position: 64
---

# Performance Benchmarks

How fast is whoosh-NG compared with the original Whoosh 2.7? This page describes a reproducible campaign that runs the same workloads under both engines. Results are pending: they must be measured on an idle machine, and no figure is published here until then.

> **Script:** `benchmark/perf_campaign.py` (runner: `benchmark/run_perf_campaign.py`)

:::note
Results pending: to be measured on an idle machine. Timings taken on a busy machine are not meaningful, so none are listed.
:::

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
