"""Tests for whoosh_modern.evaluation: relevance metrics, evaluate, compare, qrels."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import OrGroup, QueryParser
from whoosh_modern.evaluation import (
    METRICS,
    average_precision,
    compare,
    evaluate,
    format_comparison,
    load_qrels,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

RANKED = ["a", "x", "b", "y", "c"]
RELEVANT = {"a", "b", "c", "d"}


def test_precision_divides_by_k() -> None:
    assert precision_at_k(RANKED, RELEVANT, k=5) == pytest.approx(3 / 5)
    assert precision_at_k(["a"], RELEVANT, k=10) == pytest.approx(1 / 10)


def test_recall() -> None:
    assert recall_at_k(RANKED, RELEVANT, k=3) == pytest.approx(2 / 4)
    assert recall_at_k(RANKED, set(), k=3) == 0.0


def test_reciprocal_rank() -> None:
    assert reciprocal_rank(["x", "y", "b"], RELEVANT, k=10) == pytest.approx(1 / 3)
    assert reciprocal_rank(["x", "y", "b"], RELEVANT, k=2) == 0.0


def test_average_precision() -> None:
    # Relevant at ranks 1, 3, 5: (1/1 + 2/3 + 3/5) / min(5, 4).
    assert average_precision(RANKED, RELEVANT, k=5) == pytest.approx((1 + 2 / 3 + 3 / 5) / 4)
    assert average_precision(RANKED, {}, k=5) == 0.0


def test_ndcg_binary_and_graded() -> None:
    assert ndcg_at_k(["a", "b"], {"a", "b"}, k=2) == pytest.approx(1.0)
    graded = {"a": 1, "b": 3}
    dcg = (2**1 - 1) / math.log2(2) + (2**3 - 1) / math.log2(3)
    ideal = (2**3 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    assert ndcg_at_k(["a", "b"], graded, k=2) == pytest.approx(dcg / ideal)
    assert ndcg_at_k(["a"], {"a": 0, "b": -1}, k=2) == 0.0


def test_repeated_ids_count_once() -> None:
    assert precision_at_k(["a", "a", "a"], {"a"}, k=3) == pytest.approx(1 / 3)
    assert ndcg_at_k(["a", "a"], {"a", "b"}, k=2) < 1.0


@pytest.mark.parametrize(
    "metric", [precision_at_k, recall_at_k, reciprocal_rank, average_precision, ndcg_at_k]
)
def test_k_must_be_positive(metric: object) -> None:
    with pytest.raises(ValueError, match="k must be"):
        metric(["a"], {"a"}, k=0)  # type: ignore[operator]


def test_evaluate_and_report() -> None:
    queries = {"q1": "one", "q2": "two", "q3": "none", "q4": "missing"}
    judgments = {"q1": {"1": 2, "2": 1}, "q2": iter(["3"]), "q3": {"9": 0}}
    runs = {"one": [1, 2, 7], "two": ["7", "3"]}
    report = evaluate(lambda text: runs[text], queries, judgments, k=2)
    assert report.skipped == ["q3", "q4"]
    assert [q.query_id for q in report.queries] == ["q1", "q2"]
    q1, q2 = report.queries
    assert q1.ranked == ["1", "2", "7"]
    assert q1.metrics["precision"] == pytest.approx(1.0)
    assert q2.metrics["mrr"] == pytest.approx(0.5)
    assert report.means["recall"] == pytest.approx(1.0)
    assert set(report.latency) == {"mean", "p50", "p95", "max"}
    data = json.loads(json.dumps(report.to_dict()))
    assert data["means"]["mrr"] == pytest.approx(0.75)
    assert "2 queries (2 skipped)" in str(report)


def test_empty_report() -> None:
    report = evaluate(lambda text: [], {}, {}, k=3)
    assert report.means == dict.fromkeys(METRICS, 0.0)
    assert report.latency["p95"] == 0.0
    with pytest.raises(ValueError, match="k must be"):
        evaluate(lambda text: [], {}, {}, k=0)


def test_compare_on_a_real_index() -> None:
    schema = Schema(id=ID(stored=True), body=TEXT)
    ix = RamStorage().create_index(schema)
    docs = {
        "d1": "docker deploy containers",
        "d2": "deploy python packages",
        "d3": "docker compose files",
        "d4": "python packaging guide",
    }
    with ix.writer() as writer:
        for doc_id, body in docs.items():
            writer.add_document(id=doc_id, body=body)
    queries = {"q1": "docker deploy", "q2": "python packaging"}
    judgments = {"q1": {"d1": 2, "d3": 1}, "q2": {"d4": 2, "d2": 1}}
    with ix.searcher() as searcher:
        parser = QueryParser("body", schema, group=OrGroup)

        def bm25(text: str) -> list[str]:
            return [hit["id"] for hit in searcher.search(parser.parse(text))]

        def worst(text: str) -> list[str]:
            return list(reversed(bm25(text)))

        reports = compare({"bm25": bm25, "reversed": worst}, queries, judgments, k=3)
    assert list(reports) == ["bm25", "reversed"]
    assert reports["bm25"].means["ndcg"] > reports["reversed"].means["ndcg"]
    table = format_comparison(reports)
    lines = table.splitlines()
    assert lines[0].split()[:2] == ["system", "precision@3"]
    assert lines[1].startswith("bm25")
    assert format_comparison({}).startswith("system")


def test_load_qrels(tmp_path: Path) -> None:
    path = tmp_path / "qrels.txt"
    path.write_text("# comment\nq1 0 d1 2\n\nq1 0 d2 0\nq2 Q0 d9 1.5\n", encoding="utf-8")
    assert load_qrels(path) == {"q1": {"d1": 2.0, "d2": 0.0}, "q2": {"d9": 1.5}}
    path.write_text("q1 d1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="3 or 4 columns"):
        load_qrels(path)
    path.write_text("q1 0 d1 high\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a number"):
        load_qrels(path)


def test_load_qrels_beir(tmp_path: Path) -> None:
    path = tmp_path / "test.tsv"
    path.write_text(
        "query-id\tcorpus-id\tscore\n1\t31715818\t1\n1\t5\t0\n3\t14\t2\n", encoding="utf-8"
    )
    assert load_qrels(path) == {"1": {"31715818": 1.0, "5": 0.0}, "3": {"14": 2.0}}
    path.write_text("1\td1\t1\n2\td2\tgrade\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a number"):
        load_qrels(path)


def test_load_qrels_bad_first_grade_is_not_a_header(tmp_path: Path) -> None:
    path = tmp_path / "qrels.tsv"
    path.write_text("q1 d1 high\nq1 d2 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="grade 'high' is not a number"):
        load_qrels(path)
