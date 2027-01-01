---
title: "Evaluating search quality in Studio"
sidebar_position: 281
---

# Evaluating search quality in Studio

The **Évaluer** page (`/evaluate`, or `/evaluate/<index>`) measures how well
one to four search strategies answer a set of judged queries. Every number
comes from [`whoosh_modern.evaluation`](evaluation): the page formats it and
never computes a metric.

## Query set

Give a queries file (BEIR `.jsonl` with `_id` and `text`, or TSV
`id<TAB>text`) and a qrels file (TREC or BEIR), then press **Charger le jeu**.

- **Upload**: each file up to 20 MB.
- **Server paths**: only when Studio starts with `--eval-root DIR` (repeatable).
  A path is resolved first, then must lie inside one root: `..` and symbolic
  links pointing out of a root are refused.

The summary gives the number of queries, how many are judged (at least one
relevant document), how many are ignored, and how many qrels document ids
are missing from the index (up to 2000 ids are checked, by looking each one
up in the indexed id field, `id` or the only unique stored field; without one the check is skipped and
the page says so). A large share of missing ids usually means ids mapped
differently in the index and in the qrels.

## Strategies and run

Define one to four strategies with the same controls as the comparison page
(mode, term grouping, hybrid fusion, reranking) and pick K (1 to 100, default
10). The run goes on in the background with a progress bar. Each strategy
searches with `max(K, its limit)` hits and the hit ids are `QueryHit.doc_id`.

## Results

- A table of the means of precision, recall, MRR, MAP and nDCG at K, with the
  mean and p95 latency of each strategy.
- With two strategies or more, a paired comparison of each against strategy A
  on a chosen metric (default nDCG): mean difference, bootstrap 95 % interval,
  randomization-test p-value, wins, ties and losses
  ([`paired_comparison`](evaluation#paired-comparison)).
- A per-query table for one strategy against A, regressions first. Click a
  query to open `/compare` with that query and both strategies already set.

**Exporter en JSON** gives the metadata, every report (`to_dict()`) and the
paired comparisons; **Exporter en CSV** gives one row per strategy and query
with every metric.

## Saved runs

Every run is saved as `<data-dir>/evaluations/<timestamp>-<index>.json`
(`--data-dir`, default `./.whoosh-ng-studio`). The **Historique** tab lists the date,
index and the nDCG of each strategy; **Ouvrir** reloads a run
(`EvaluationReport.from_dict`) and **Supprimer** deletes it. Studio never
writes outside the data directory.
