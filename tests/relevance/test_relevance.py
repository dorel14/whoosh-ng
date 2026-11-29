"""Relevance regression tests for BM25F ranking in the legacy core.

Run ``python -m tests.relevance.test_relevance --update-baseline`` to
regenerate ``baseline.json`` after an intentional ranking change.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest
from tests.relevance.metrics import mrr, ndcg_at_k, recall_at_k

HERE = Path(__file__).parent
DATA = HERE / "data"
BASELINE = HERE / "baseline.json"
K = 10
TOLERANCE = 0.01
METRIC_NAMES = ("ndcg@10", "mrr", "recall@10")


def build_index() -> Any:
    """Build the in-memory index from ``data/corpus.jsonl``.

    Returns:
        An open index over the corpus.
    """
    from whoosh.analysis import StemmingAnalyzer
    from whoosh.fields import ID, TEXT, Schema
    from whoosh.filedb.filestore import RamStorage

    schema = Schema(
        id=ID(stored=True),
        title=TEXT(analyzer=StemmingAnalyzer(), field_boost=2.0),
        body=TEXT(analyzer=StemmingAnalyzer()),
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as writer:
        for line in (DATA / "corpus.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                doc = json.loads(line)
                writer.add_document(id=doc["id"], title=doc["title"], body=doc["body"])
    return ix


def load_queries() -> list[dict[str, Any]]:
    """Load the judged queries.

    Returns:
        List of query dicts with ``id``, ``query`` and ``qrels``.
    """
    return json.loads((DATA / "queries.json").read_text(encoding="utf-8"))


def evaluate() -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """Run every query and compute mean and per-query metrics.

    Returns:
        A tuple ``(means, per_query)`` where ``per_query`` maps query id to
        its individual metric values.
    """
    from whoosh.qparser import MultifieldParser
    from whoosh.scoring import BM25F

    ix = build_index()
    parser = MultifieldParser(["title", "body"], schema=ix.schema)
    per_query: dict[str, dict[str, float]] = {}
    with ix.searcher(weighting=BM25F()) as searcher:
        for item in load_queries():
            results = searcher.search(parser.parse(item["query"]), limit=K)
            ranked = [hit["id"] for hit in results]
            qrels: dict[str, int] = item["qrels"]
            per_query[item["id"]] = {
                "ndcg@10": ndcg_at_k(ranked, qrels, K),
                "mrr": mrr(ranked, qrels),
                "recall@10": recall_at_k(ranked, qrels, K),
            }
    n = len(per_query)
    means = {m: sum(q[m] for q in per_query.values()) / n for m in METRIC_NAMES}
    return means, per_query


def update_baseline() -> dict[str, float]:
    """Write ``baseline.json`` from the current ranking quality.

    Returns:
        The rounded baseline metrics that were written.
    """
    means, _ = evaluate()
    rounded = {m: round(v, 4) for m, v in means.items()}
    BASELINE.write_text(json.dumps(rounded, indent=2) + "\n", encoding="utf-8", newline="\n")
    return rounded


@pytest.fixture(scope="module")
def evaluation() -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """Evaluate the corpus once per module."""
    return evaluate()


def test_ndcg_hand_computed() -> None:
    qrels = {"a": 3, "b": 2, "c": 0, "d": 1}
    dcg = 2 / 1 + 3 / math.log2(3) + 0 + 1 / math.log2(5)
    idcg = 3 / 1 + 2 / math.log2(3) + 1 / math.log2(4)
    assert ndcg_at_k(["b", "a", "c", "d"], qrels, 4) == pytest.approx(dcg / idcg)


def test_ndcg_perfect_and_cutoff() -> None:
    qrels = {"a": 3, "b": 1}
    assert ndcg_at_k(["a", "b"], qrels, 10) == pytest.approx(1.0)
    # k=1 only sees "x": nothing relevant.
    assert ndcg_at_k(["x", "a"], qrels, 1) == 0.0


def test_ndcg_no_relevant_is_zero() -> None:
    assert ndcg_at_k(["a"], {"a": 0}, 5) == 0.0
    assert ndcg_at_k(["a"], {}, 5) == 0.0


def test_mrr_values() -> None:
    qrels = {"a": 1, "b": 3}
    assert mrr(["x", "y", "b"], qrels) == pytest.approx(1 / 3)
    assert mrr(["a"], qrels) == 1.0
    assert mrr(["x", "y"], qrels) == 0.0


def test_recall_values() -> None:
    qrels = {"a": 1, "b": 3, "c": 2, "z": 0}
    assert recall_at_k(["a", "x", "b", "y"], qrels, 4) == pytest.approx(2 / 3)
    assert recall_at_k(["a", "x", "b", "y"], qrels, 2) == pytest.approx(1 / 3)
    assert recall_at_k(["a"], {}, 5) == 0.0


def test_corpus_and_queries_consistent() -> None:
    ids = {
        json.loads(line)["id"]
        for line in (DATA / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    assert len(ids) >= 60
    queries = load_queries()
    assert len(queries) >= 20
    for item in queries:
        assert set(item["qrels"]) <= ids, item["id"]
        assert all(0 <= g <= 3 for g in item["qrels"].values())


def test_metrics_not_degenerate(
    evaluation: tuple[dict[str, float], dict[str, dict[str, float]]],
) -> None:
    means, _ = evaluation
    assert 0.3 < means["ndcg@10"] < 1.0


def test_relevance_regression(
    evaluation: tuple[dict[str, float], dict[str, dict[str, float]]],
) -> None:
    means, per_query = evaluation
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    failures = [
        f"{m}: {means[m]:.4f} < baseline {baseline[m]:.4f} - {TOLERANCE}"
        for m in METRIC_NAMES
        if means[m] < baseline[m] - TOLERANCE
    ]
    if failures:
        detail = "\n".join(
            f"  {qid}: ndcg@10={v['ndcg@10']:.4f} mrr={v['mrr']:.4f} recall@10={v['recall@10']:.4f}"
            for qid, v in per_query.items()
        )
        pytest.fail("Relevance regression:\n" + "\n".join(failures) + "\nPer-query:\n" + detail)


if __name__ == "__main__":
    if "--update-baseline" in sys.argv:
        print(json.dumps(update_baseline(), indent=2))
    else:
        means_, per_q = evaluate()
        for qid_, vals in per_q.items():
            print(qid_, {k_: round(v_, 4) for k_, v_ in vals.items()})
        print({k_: round(v_, 4) for k_, v_ in means_.items()})
