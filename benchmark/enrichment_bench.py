"""Enrichment write-path benchmark (ENR-1b, audit section 7, binding rule E).

Scenarios: A lexical only (``BatchIndexWriter``), B synchronous embedding
(``EmbeddingBatchWriter`` with a fake provider of fixed cost), C outbox +
lexical indexing, no worker (``EnrichingBatchWriter``), D outbox with
saturated workers (a runner thread polls the outbox while documents are
written). A and B/C process different workloads, so compare each only with its
own scenario and read B as "cost if embedding were synchronous".

Each scenario runs ``--runs`` times (>= 3); the output gives the median and
spread of documents per second, as JSON.

Usage: ``python benchmark/enrichment_bench.py --docs 2000 --runs 3``
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh_modern.enrichment import (
    EnrichingBatchWriter,
    EnrichmentRunner,
    SqliteEnrichmentStore,
    SqliteVectorStore,
)
from whoosh_modern.indexing.batch_writer import BatchIndexWriter
from whoosh_modern.indexing.embedding_writer import EmbeddingBatchWriter

DIM = 8


class FakeProvider:
    """Embedding provider with a fixed cost per text (a stand-in for a real model)."""

    dimension = DIM

    def __init__(self, cost_s: float) -> None:
        self.cost_s = cost_s

    def embed(self, text: str) -> list[float]:
        time.sleep(self.cost_s)
        return [0.1] * DIM

    def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        time.sleep(self.cost_s * len(texts))
        return [[0.1] * DIM for _ in texts]


def _index(*extra: tuple[str, fields.FieldType]) -> Index:
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True),
        body=fields.TEXT(stored=True),
        enr_hash=fields.STORED(),
    )
    for name, ftype in extra:
        schema.add(name, ftype)
    return RamStorage().create_index(schema)


def _docs(n: int) -> list[dict[str, str]]:
    return [{"id": str(i), "body": f"document number {i} about topic {i % 50}"} for i in range(n)]


def scenario_a(docs: list[dict[str, str]], _: Path, __: float) -> None:
    with BatchIndexWriter(_index(), unique_field="id") as w:
        w.add_batch(docs)


def scenario_b(docs: list[dict[str, str]], _: Path, cost: float) -> None:
    index = _index(("body_vector", fields.STORED()))
    w = EmbeddingBatchWriter(index, embedding_provider=FakeProvider(cost), text_field="body")
    try:
        w.add_batch(docs)
    finally:
        w.close()


def scenario_c(docs: list[dict[str, str]], tmp: Path, _: float) -> None:
    store = SqliteEnrichmentStore(tmp / f"e{time.perf_counter_ns()}.sqlite")
    with EnrichingBatchWriter(_index(), store, index_id="bench", fields=["body"]) as w:
        w.add_batch(docs)


def scenario_d(docs: list[dict[str, str]], tmp: Path, cost: float) -> None:
    """Outbox with a saturated worker: the runner polls without pause while the writer works."""
    db = tmp / f"d{time.perf_counter_ns()}.sqlite"
    store, index = SqliteEnrichmentStore(db), _index()
    runner = EnrichmentRunner(
        index, store, SqliteVectorStore(db), FakeProvider(cost), index_id="bench", fields=["body"]
    )
    stop = threading.Event()

    def work() -> None:
        while not stop.is_set():
            runner.run_once()

    t = threading.Thread(target=work)
    t.start()
    try:
        with EnrichingBatchWriter(index, store, index_id="bench", fields=["body"]) as w:
            w.add_batch(docs)
    finally:
        stop.set()
        t.join()


SCENARIOS: dict[str, Callable[[list[dict[str, str]], Path, float], None]] = {
    "A_lexical": scenario_a,
    "B_sync_embedding": scenario_b,
    "C_outbox_no_worker": scenario_c,
    "D_outbox_saturated_workers": scenario_d,
}


def run(docs: int, runs: int, cost: float) -> dict[str, object]:
    """Run every scenario ``runs`` times and summarize docs per second."""
    data = _docs(docs)
    result: dict[str, object] = {"docs": docs, "runs": runs, "embed_cost_s": cost}
    with tempfile.TemporaryDirectory() as tmp:
        for name, fn in SCENARIOS.items():
            rates = []
            for _ in range(runs):
                t0 = time.perf_counter()
                fn(data, Path(tmp), cost)
                rates.append(docs / (time.perf_counter() - t0))
            result[name] = {
                "docs_per_s_median": round(statistics.median(rates), 1),
                "min": round(min(rates), 1),
                "max": round(max(rates), 1),
                "stdev": round(statistics.stdev(rates), 1),
            }
    return result


def main() -> None:
    """CLI entry point."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--docs", type=int, default=2000)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--embed-cost-ms", type=float, default=0.05, help="fake cost per text")
    p.add_argument("--out", type=Path, help="write the JSON here as well")
    a = p.parse_args()
    if a.runs < 3:
        p.error("--runs must be >= 3")
    text = json.dumps(run(a.docs, a.runs, a.embed_cost_ms / 1000), indent=2)
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
