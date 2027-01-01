"""Search Studio evaluation: backend, query sets, saved runs, exports and page."""

from __future__ import annotations

import csv
import io
import json
import os
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from nicegui.testing import user_simulation

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh.qparser import AndGroup, OrGroup, QueryParser
from whoosh_modern.evaluation import METRICS, compare, paired_comparison
from whoosh_ng_studio import LocalBackend, build_root
from whoosh_ng_studio.evaluate import (
    EvalRun,
    EvalSettings,
    RunStore,
    export_csv,
    export_json,
    parse_qrels,
    parse_queries,
    resolve_eval_path,
    strategy_to_dict,
)
from whoosh_ng_studio.evaluate_page import compare_url
from whoosh_ng_studio.query import QueryRequest

DOCS = {
    "d1": "python search engine",
    "d2": "python web framework",
    "d3": "java search library",
    "d4": "python search library for text",
    "d5": "cooking recipes",
    "d6": "python python python",
}
QUERIES = {"q1": "python", "q2": "search", "q3": "library", "q4": "nothing relevant"}
QRELS = {
    "q1": {"d1": 2.0, "d6": 1.0, "d2": 1.0},
    "q2": {"d1": 1.0, "d3": 1.0, "d4": 1.0},
    "q3": {"d3": 1.0, "d4": 2.0, "dX": 1.0},  # dX is not in the index
}


@pytest.fixture
def backend(tmp_path: Path) -> LocalBackend:
    path = tmp_path / "idx" / "docs"
    path.mkdir(parents=True)
    ix = create_in(path, Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True)))
    with ix.writer() as writer:
        for doc_id, title in DOCS.items():
            writer.add_document(id=doc_id, title=title)
    ix.close()
    found = LocalBackend.from_paths([path])
    yield found
    found.close()


def write_set(folder: Path) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    queries = folder / "queries.jsonl"
    queries.write_text(
        "".join(json.dumps({"_id": i, "text": t}) + "\n" for i, t in QUERIES.items()),
        encoding="utf-8",
    )
    qrels = folder / "qrels.tsv"
    qrels.write_text(
        "query-id\tcorpus-id\tscore\n"
        + "".join(f"{q}\t{d}\t{g}\n" for q, grades in QRELS.items() for d, g in grades.items()),
        encoding="utf-8",
    )
    return queries, qrels


# -- backend ----------------------------------------------------------------------------


def test_backend_evaluate_equals_direct_compare(backend: LocalBackend) -> None:
    strategies = {"and": QueryRequest(""), "or": QueryRequest("", group="or")}
    reports = backend.evaluate("docs", strategies, QUERIES, QRELS, k=3)
    ix = backend._index("docs")  # same index, searched without Studio
    with ix.searcher() as searcher:

        def lexical(group: object) -> Callable[[str], list[str]]:
            def search(text: str) -> list[str]:
                parser = QueryParser("title", ix.schema, group=group)
                return [h["id"] for h in searcher.search(parser.parse(text), limit=10)]

            return search

        direct = compare({"and": lexical(AndGroup), "or": lexical(OrGroup)}, QUERIES, QRELS, k=3)
    assert list(reports) == ["and", "or"]
    for name in reports:
        assert reports[name].means == direct[name].means
        assert reports[name].skipped == direct[name].skipped == ["q4"]
        assert [q.ranked for q in reports[name].queries] == [q.ranked for q in direct[name].queries]


def test_backend_evaluate_progress_spans_all_strategies(backend: LocalBackend) -> None:
    calls: list[tuple[int, int]] = []
    backend.evaluate(
        "docs",
        {"a": QueryRequest(""), "b": QueryRequest("")},
        QUERIES,
        QRELS,
        progress=lambda done, total: calls.append((done, total)),
    )
    assert calls == [(i, 8) for i in range(1, 9)]


def test_backend_evaluate_rejects_k_beyond_limit(backend: LocalBackend) -> None:
    with pytest.raises(ValueError, match="k must be"):
        backend.evaluate("docs", {"a": QueryRequest("")}, QUERIES, QRELS, k=101)


def test_missing_doc_ids_uses_the_id_field(backend: LocalBackend) -> None:
    assert backend.missing_doc_ids("docs", ["d1", "dX", "d9"]) == ["dX", "d9"]


# -- query sets -------------------------------------------------------------------------


def test_upload_parsing_keeps_the_suffix(tmp_path: Path) -> None:
    queries, qrels = write_set(tmp_path)
    assert parse_queries("queries.jsonl", queries.read_bytes()) == QUERIES
    tsv = "".join(f"{i}\t{t}\n" for i, t in QUERIES.items()).encode()
    assert parse_queries("queries.tsv", tsv) == QUERIES
    assert parse_qrels("qrels.tsv", qrels.read_bytes()) == QRELS
    with pytest.raises(ValueError, match="malformed"):
        parse_queries("queries.jsonl", b"not json\n")
    with pytest.raises(ValueError, match="trop gros"):
        parse_queries("q.tsv", b"x" * (20 * 1024 * 1024 + 1))


def test_eval_path_inside_root_is_accepted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    queries, _ = write_set(root)
    assert resolve_eval_path(str(queries), [root]) == queries.resolve()
    assert resolve_eval_path("queries.jsonl", [root]) == queries.resolve()


def test_eval_path_outside_root_dotdot_and_symlink_are_refused(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_set(root)
    outside, _ = write_set(tmp_path / "outside")
    with pytest.raises(ValueError, match="hors des dossiers"):
        resolve_eval_path(str(outside), [root])
    with pytest.raises(ValueError, match="hors des dossiers"):
        resolve_eval_path("../outside/queries.jsonl", [root])
    with pytest.raises(ValueError, match="introuvable"):
        resolve_eval_path("missing.jsonl", [root])
    try:
        os.symlink(outside, root / "link")
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available")
    with pytest.raises(ValueError, match="hors des dossiers"):
        resolve_eval_path("link", [root])


# -- runs ------------------------------------------------------------------------------


def make_run(backend: LocalBackend) -> EvalRun:
    requests = {"A": QueryRequest(""), "B": QueryRequest("", group="or")}
    reports = backend.evaluate("docs", requests, QUERIES, QRELS, k=3)
    return EvalRun(
        "docs", 3, {n: strategy_to_dict(r) for n, r in requests.items()}, reports, dict(QUERIES)
    )


def test_run_round_trip_and_delete_stay_in_data_dir(backend: LocalBackend, tmp_path: Path) -> None:
    store = RunStore(tmp_path / "data")
    run = make_run(backend)
    run_id = store.save(run)
    assert (tmp_path / "data" / "evaluations" / f"{run_id}.json").is_file()
    assert run_id.endswith("-docs")
    loaded = store.load(run_id)
    assert loaded.reports["B"].means == run.reports["B"].means
    assert loaded.strategies["B"]["group"] == "or"
    assert [r.run_id for r in store.history()] == [run_id]
    assert store.history()[0].ndcg["A"] == run.reports["A"].means["ndcg"]
    assert store.save(make_run(backend)) != run_id  # same second: no overwrite
    store.delete(run_id)
    assert not (tmp_path / "data" / "evaluations" / f"{run_id}.json").exists()
    for bad in ("../x", "..", "a/b", "", ".hidden"):
        with pytest.raises(ValueError, match="invalide"):
            store.load(bad)
        with pytest.raises(ValueError, match="invalide"):
            store.delete(bad)
    assert not (tmp_path / "x.json").exists()


def test_index_name_cannot_escape_the_runs_folder(backend: LocalBackend, tmp_path: Path) -> None:
    store = RunStore(tmp_path / "data")
    run = make_run(backend)
    run.index = "../../evil"
    run_id = store.save(run)
    assert (tmp_path / "data" / "evaluations" / f"{run_id}.json").is_file()
    assert run_id.endswith("-.._.._evil")


def test_exports(backend: LocalBackend) -> None:
    run = make_run(backend)
    data = json.loads(export_json(run))
    assert data["baseline"] == "A"
    assert data["reports"]["A"] == run.reports["A"].to_dict()
    expected = paired_comparison(run.reports["A"], run.reports["B"], "ndcg").to_dict()
    assert data["comparisons"]["B"]["ndcg"] == expected
    rows = list(csv.DictReader(io.StringIO(export_csv(run))))
    assert len(rows) == sum(len(r.queries) for r in run.reports.values()) == 6
    first = run.reports["A"].queries[0]
    assert rows[0]["strategy"] == "A"
    assert rows[0]["query"] == QUERIES[first.query_id]
    assert [float(rows[0][m]) for m in METRICS] == [first.metrics[m] for m in METRICS]
    assert "\r" not in export_csv(run)


def test_compare_url_carries_query_and_both_strategies(backend: LocalBackend) -> None:
    url = urlsplit(compare_url(make_run(backend), "q1", "A", "B"))
    params = parse_qs(url.query)
    assert url.path == "/compare/docs"
    assert params["q"] == ["python"]
    assert json.loads(params["b"][0])["group"] == "or"


# -- page -------------------------------------------------------------------------------


async def test_page_runs_on_a_tiny_index_and_shows_the_numbers(
    backend: LocalBackend, tmp_path: Path
) -> None:
    root = tmp_path / "root"
    write_set(root)
    settings = EvalSettings((root,), tmp_path / "data")
    async with user_simulation(build_root(backend, settings)) as user:
        await user.open("/evaluate")
        await user.should_see(marker="nav-evaluate")
        user.find(marker="path-queries").type("queries.jsonl")
        user.find(marker="path-qrels").type("qrels.tsv")
        user.find(marker="load-set").click()
        await user.should_see("4 requêtes, 3 jugées, 1 ignorées")
        await user.should_see("1 sur 6 vérifiés (par exemple dX)")
        user.find(marker="k").elements.pop().set_value(3)
        user.find(marker="run").click()
        await user.should_see(marker="means")
        direct = backend.evaluate(
            "docs",
            {"A": QueryRequest(""), "B": QueryRequest("")},
            QUERIES,
            QRELS,
            k=3,
        )
        rows = user.find(marker="means").elements.pop().rows
        assert [r["name"] for r in rows] == ["A", "B"]
        shown = float(rows[0]["ndcg"].replace(",", "."))
        assert shown == pytest.approx(direct["A"].means["ndcg"], abs=5e-5)
        assert rows[0]["queries"] == 3
        paired = user.find(marker="paired").elements.pop().rows
        assert paired[0]["name"] == "B"
        assert paired[0]["wins"] == 0  # same strategy twice: every delta is a tie
        assert paired[0]["ties"] == 3
        per_query = user.find(marker="per-query").elements.pop().rows
        assert [r["query_id"] for r in per_query] == ["q1", "q2", "q3"]
        saved = list((tmp_path / "data" / "evaluations").glob("*.json"))
        assert len(saved) == 1
        await user.should_see(marker=f"run-{saved[0].stem}")
        user.find(marker=f"delete-{saved[0].stem}").click()
        await user.should_see(marker="no-history")
        assert not saved[0].exists()
    # nothing was written outside the data directory
    assert {p.name for p in tmp_path.iterdir()} == {"idx", "root", "data"}


async def test_page_refuses_a_path_outside_the_roots(backend: LocalBackend, tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside, qrels = write_set(tmp_path / "outside")
    async with user_simulation(build_root(backend, EvalSettings((root,), tmp_path / "d"))) as user:
        await user.open("/evaluate")
        user.find(marker="path-queries").type(str(outside))
        user.find(marker="path-qrels").type(str(qrels))
        user.find(marker="load-set").click()
        await user.should_see(marker="set-error")
        await user.should_see("hors des dossiers autorisés")


async def test_page_without_root_offers_only_uploads(backend: LocalBackend, tmp_path: Path) -> None:
    async with user_simulation(build_root(backend, EvalSettings(data_dir=tmp_path / "d"))) as user:
        await user.open("/evaluate")
        await user.should_see(marker="upload-queries")
        await user.should_not_see(marker="path-queries")
        user.find(marker="load-set").click()
        await user.should_see("envoyez le fichier de requêtes")


async def test_history_reopens_a_saved_run(backend: LocalBackend, tmp_path: Path) -> None:
    store = RunStore(tmp_path / "data")
    run_id = store.save(make_run(backend))
    async with user_simulation(
        build_root(backend, EvalSettings(data_dir=tmp_path / "data"))
    ) as user:
        await user.open("/evaluate")
        await user.should_see(marker=f"run-{run_id}")
        user.find(marker=f"open-{run_id}").click()
        await user.should_see(marker="means")
        rows = user.find(marker="means").elements.pop().rows
        assert rows[1]["queries"] == 3


async def test_compare_page_is_prefilled(backend: LocalBackend, tmp_path: Path) -> None:
    run = make_run(backend)
    async with user_simulation(build_root(backend)) as user:
        await user.open(compare_url(run, "q1", "A", "B"))
        assert user.find(marker="query-input").elements.pop().value == "python"
        assert user.find(marker="right-group").elements.pop().value == "or"
        assert user.find(marker="left-group").elements.pop().value == "and"
        await user.should_see(marker="left-hits")


def test_cli_passes_eval_roots_and_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from whoosh_ng_studio import __main__ as cli

    seen: dict[str, object] = {}
    monkeypatch.setattr(cli, "run", lambda _backend, **kw: seen.update(kw))
    cli.main(["--eval-root", "a", "--eval-root", "b", "--data-dir", str(tmp_path), "--no-browser"])
    assert seen["eval_roots"] == ["a", "b"]
    assert seen["data_dir"] == str(tmp_path)


@pytest.mark.parametrize(
    ("raw", "alpha"),
    [
        ('{"alpha": "abc"}', 0.5),
        ('{"alpha": 7}', 1.0),
        ('{"alpha": -1}', 0.0),
        ('{"alpha": NaN}', 0.5),
    ],
)
def test_compare_preset_alpha_is_sanitized(raw: str, alpha: float) -> None:
    from whoosh_ng_studio.components import preset as _preset

    assert _preset(raw)["alpha"] == alpha
    assert _preset("[1]") == {}
    assert _preset("{bad") == {}
