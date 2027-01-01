"""Search Studio evaluation page (``/evaluate``).

Loads a query set and its qrels, runs 1 to 4 strategies over it and shows the
numbers :class:`~whoosh_modern.evaluation.EvaluationReport` and
:class:`~whoosh_modern.evaluation.PairedComparison` give. The page formats
them, it never computes a metric.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urlencode

from nicegui import run, ui

from whoosh_modern.evaluation import METRICS, load_qrels, load_queries, paired_comparison
from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.evaluate import (
    MAX_UPLOAD,
    EvalRun,
    EvalSettings,
    RunStore,
    export_csv,
    export_json,
    parse_qrels,
    parse_queries,
    qrels_doc_ids,
    qrels_summary,
    resolve_eval_path,
    strategy_to_dict,
)
from whoosh_ng_studio.pages import _error, _load, _score, _strategy, _strategy_request
from whoosh_ng_studio.query import MAX_LIMIT

__all__ = ["compare_url", "evaluate_page"]

#: Most strategies compared at once.
MAX_STRATEGIES = 4
#: Most qrels doc ids checked against the index.
CHECK_IDS = 2000
#: Missing ids shown as examples.
SAMPLE_IDS = 5
_METRIC_LABELS = {
    "precision": "Précision",
    "recall": "Rappel",
    "mrr": "MRR",
    "map": "MAP",
    "ndcg": "nDCG",
}


def compare_url(run_: EvalRun, query_id: str, first: str, other: str) -> str:
    """Return the ``/compare`` URL of query ``query_id`` with two strategies of ``run_``."""
    params = {
        "q": run_.queries.get(query_id, ""),
        "a": json.dumps(run_.strategies[first]),
        "b": json.dumps(run_.strategies[other]),
    }
    return f"/compare/{quote(run_.index, safe='')}?{urlencode(params)}"


def _loaded_set(state: dict[str, Any], settings: EvalSettings, paths: tuple[str, str]) -> None:
    """Read the query set (paths under the eval roots, else the uploads) into ``state``."""
    if settings.eval_roots and any(p.strip() for p in paths):
        queries = load_queries(resolve_eval_path(paths[0], settings.eval_roots))
        qrels = load_qrels(resolve_eval_path(paths[1], settings.eval_roots))
    else:
        uploads = state["uploads"]
        if "queries" not in uploads or "qrels" not in uploads:
            raise ValueError("envoyez le fichier de requêtes et le fichier de qrels")
        queries = parse_queries(*uploads["queries"])
        qrels = parse_qrels(*uploads["qrels"])
    state["queries"], state["qrels"] = queries, qrels


def _fr(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def evaluate_page(backend: StudioBackend, settings: EvalSettings, name: str | None = None) -> None:
    """Evaluation page: query set, strategies, results, export and history."""
    store = RunStore(settings.data_dir)
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Évaluer la qualité de recherche").classes("h2")
        summaries = _load("Impossible de lire les index", backend.indexes)
        if summaries is None:
            return
        names = [s.name for s in summaries]
        if not names:
            ui.label("Aucun index à évaluer.").classes("body").mark("empty")
            return
        if name is not None and name not in names:
            ui.label(f"Aucun index ne s'appelle « {name} ».").classes("body").mark("not-found")
            return
        index = name or names[0]
        caps = _load("Impossible de lire l'index", lambda: backend.capabilities(index))
        if caps is None:
            return
        state: dict[str, Any] = {
            "uploads": {},
            "queries": None,
            "qrels": None,
            "run": None,
            "metric": "ndcg",
            "target": None,
            "progress": (0, 1),
            "busy": False,
        }
        ui.select(
            names,
            value=index,
            label="Index",
            on_change=lambda e: ui.navigate.to(f"/evaluate/{quote(e.value, safe='')}"),
        ).mark("index-select")

        # --- query set -------------------------------------------------------------
        with ui.card().classes("w-full gap-2"):
            ui.label("Jeu de requêtes").classes("h3")
            ui.label(
                "Un fichier de requêtes (.jsonl BEIR ou TSV « id, tabulation, texte ») "
                "et un fichier de qrels (TREC ou BEIR)."
            ).classes("body-sm")

            def remember(kind: str):
                async def handler(e: Any) -> None:
                    state["uploads"][kind] = (e.file.name, await e.file.read())

                return handler

            with ui.row().classes("gap-4"):
                ui.upload(
                    label="Requêtes",
                    max_files=1,
                    max_file_size=MAX_UPLOAD,
                    auto_upload=True,
                    on_upload=remember("queries"),
                ).mark("upload-queries")
                ui.upload(
                    label="Qrels",
                    max_files=1,
                    max_file_size=MAX_UPLOAD,
                    auto_upload=True,
                    on_upload=remember("qrels"),
                ).mark("upload-qrels")
            queries_path = qrels_path = None
            if settings.eval_roots:
                ui.label("Ou des fichiers du serveur, sous un dossier autorisé :").classes(
                    "body-sm"
                )
                with ui.row().classes("gap-4"):
                    queries_path = ui.input("Chemin des requêtes").mark("path-queries")
                    qrels_path = ui.input("Chemin des qrels").mark("path-qrels")
            set_box = ui.column().classes("gap-1")

            async def load_set() -> None:
                set_box.clear()
                paths = (
                    (queries_path.value or "", qrels_path.value or "")
                    if queries_path is not None and qrels_path is not None
                    else ("", "")
                )
                try:
                    await run.io_bound(_loaded_set, state, settings, paths)
                    queries, qrels = state["queries"], state["qrels"]
                    total, judged, unjudged = qrels_summary(queries, qrels)
                    ids = qrels_doc_ids(qrels, CHECK_IDS)
                    missing = await run.io_bound(backend.missing_doc_ids, index, ids)
                except (ValueError, OSError) as exc:
                    state["queries"] = state["qrels"] = None
                    with set_box:
                        ui.label(f"Jeu de requêtes refusé : {exc}").classes(
                            "body text-negative"
                        ).props("role=alert").mark("set-error")
                    return
                except Exception as exc:
                    state["queries"] = state["qrels"] = None
                    with set_box:
                        _error("Lecture du jeu impossible", exc)
                    return
                with set_box:
                    ui.label(
                        f"{theme.fr_count(total)} requêtes, {theme.fr_count(judged)} jugées, "
                        f"{theme.fr_count(unjudged)} ignorées (sans document pertinent)."
                    ).classes("body").mark("set-summary")
                    if missing is None:
                        ui.label(
                            "Ids de qrels absents de l'index : non vérifiable, "
                            "l'index n'a pas de champ « id » indexé."
                        ).classes("body-sm").mark("set-missing")
                    else:
                        shown = ", ".join(missing[:SAMPLE_IDS])
                        ui.label(
                            f"Ids de qrels absents de l'index : {len(missing)} sur {len(ids)} "
                            f"vérifiés" + (f" (par exemple {shown})" if missing else "") + "."
                        ).classes("body-sm" if not missing else "body text-warning").mark(
                            "set-missing"
                        )

            theme.secondary_button("Charger le jeu", on_click=load_set).mark("load-set")

        # --- strategies ------------------------------------------------------------
        with ui.card().classes("w-full gap-2"):
            ui.label("Stratégies").classes("h3")
            count = ui.toggle(list(range(1, MAX_STRATEGIES + 1)), value=2).mark("strategy-count")
            labels = [chr(ord("A") + i) for i in range(MAX_STRATEGIES)]
            widgets: list[dict[str, Any]] = []
            with ui.row().classes("gap-4 w-full"):
                for i, label in enumerate(labels):
                    row = ui.element("div")
                    row.bind_visibility_from(count, "value", backward=lambda n, i=i: n > i)
                    with row:
                        widgets.append(
                            _strategy(
                                caps,
                                f"Stratégie {label}",
                                "hybrid" if i == 1 and caps.semantic else "lexical",
                                f"s{i}",
                            )
                        )
            k_input = ui.number("K", value=10, min=1, max=MAX_LIMIT, precision=0).mark("k")

        progress_bar = (
            ui.linear_progress(value=0, show_value=False).classes("w-full").mark("progress")
        )
        progress_bar.set_visibility(False)
        ui.timer(0.2, lambda: progress_bar.set_value(state["progress"][0] / state["progress"][1]))

        async def launch() -> None:
            if state["busy"]:
                return
            if state["queries"] is None:
                ui.notify("Chargez d'abord un jeu de requêtes.", type="warning")
                return
            requests = {
                labels[i]: _strategy_request("", widgets[i]) for i in range(int(count.value))
            }
            k = int(k_input.value or 10)

            def on_progress(done: int, total: int) -> None:
                state["progress"] = (done, max(total, 1))

            state.update(busy=True, progress=(0, 1))
            progress_bar.set_visibility(True)
            try:
                reports = await run.io_bound(
                    backend.evaluate,
                    index,
                    requests,
                    state["queries"],
                    state["qrels"],
                    k,
                    on_progress,
                )
            except Exception as exc:
                _error("L'évaluation a échoué", exc)
                return
            finally:
                state["busy"] = False
                progress_bar.set_visibility(False)
            seen = {q.query_id for r in reports.values() for q in r.queries}
            record = EvalRun(
                index,
                k,
                {n: strategy_to_dict(r) for n, r in requests.items()},
                reports,
                {i: t for i, t in state["queries"].items() if i in seen},
            )
            try:
                store.save(record)
            except OSError as exc:
                _error("Enregistrement du run impossible", exc)
            show(record)
            history.refresh()

        theme.primary_button("Lancer l'évaluation", on_click=launch).mark("run")

        # --- results ---------------------------------------------------------------
        def show(record: EvalRun) -> None:
            state["run"] = record
            state["target"] = next(iter(list(record.reports)[1:]), None)
            results.refresh()

        @ui.refreshable
        def results() -> None:
            record: EvalRun | None = state["run"]
            if record is None:
                return
            _results(record, state, lambda: results.refresh())

        @ui.refreshable
        def history() -> None:
            runs = store.history()
            ui.label("Historique").classes("h3")
            if not runs:
                ui.label("Aucun run enregistré.").classes("body-sm").mark("no-history")
                return
            for item in runs:
                with ui.row().classes("items-center gap-4").mark(f"run-{item.run_id}"):
                    ui.label(item.created.replace("T", " ")[:16]).classes("body-sm")
                    ui.label(item.index).classes("body")
                    ui.label(" · ".join(f"{n} : {_fr(v)}" for n, v in item.ndcg.items())).classes(
                        "body-sm"
                    )
                    theme.secondary_button(
                        "Ouvrir", on_click=lambda _, i=item.run_id: reopen(i)
                    ).mark(f"open-{item.run_id}")
                    theme.secondary_button(
                        "Supprimer", on_click=lambda _, i=item.run_id: forget(i)
                    ).mark(f"delete-{item.run_id}")

        def reopen(run_id: str) -> None:
            try:
                show(store.load(run_id))
            except ValueError as exc:
                _error("Run illisible", exc)

        def forget(run_id: str) -> None:
            store.delete(run_id)
            history.refresh()

        results()
        history()


def _results(record: EvalRun, state: dict[str, Any], refresh: Any) -> None:
    """Means, paired comparison, per-query table and exports of ``record``."""
    names = list(record.reports)
    ui.label(f"Résultats sur « {record.index} », K = {record.k}").classes("h3")
    columns = [{"name": "name", "label": "Stratégie", "field": "name", "align": "left"}]
    columns += [
        {"name": m, "label": f"{_METRIC_LABELS[m]}@{record.k}", "field": m, "align": "right"}
        for m in METRICS
    ]
    columns += [
        {"name": "queries", "label": "Requêtes", "field": "queries", "align": "right"},
        {"name": "lat_mean", "label": "Latence moy. (ms)", "field": "lat_mean", "align": "right"},
        {"name": "lat_p95", "label": "Latence p95 (ms)", "field": "lat_p95", "align": "right"},
    ]
    rows = []
    for n, report in record.reports.items():
        means, latency = report.means, report.latency
        rows.append(
            {
                "name": n,
                **{m: _fr(means[m]) for m in METRICS},
                "queries": len(report.queries),
                "lat_mean": _fr(latency["mean"], 2),
                "lat_p95": _fr(latency["p95"], 2),
            }
        )
    ui.table(columns=columns, rows=rows, row_key="name").props("flat dense").classes("w-full").mark(
        "means"
    )
    if len(names) >= 2:
        _paired(record, state, refresh)
    with ui.row().classes("gap-2"):
        stem = f"evaluation-{record.index}-{record.created[:19].replace(':', '')}"
        theme.secondary_button(
            "Exporter en JSON",
            on_click=lambda: ui.download.content(
                export_json(record), f"{stem}.json", "application/json"
            ),
        ).mark("export-json")
        theme.secondary_button(
            "Exporter en CSV",
            on_click=lambda: ui.download.content(export_csv(record), f"{stem}.csv", "text/csv"),
        ).mark("export-csv")


def _paired(record: EvalRun, state: dict[str, Any], refresh: Any) -> None:
    """Paired comparison of every strategy with the first, then the per-query table."""
    names = list(record.reports)
    first = names[0]
    metric = state["metric"]
    ui.label(f"Comparaison appariée avec la stratégie {first}").classes("h4")
    with ui.row().classes("items-end gap-4"):

        def change(key: str, value: Any) -> None:
            state[key] = value
            refresh()

        ui.select(
            {m: _METRIC_LABELS[m] for m in METRICS},
            value=metric,
            label="Métrique",
            on_change=lambda e: change("metric", e.value),
        ).mark("metric")
        ui.select(
            names[1:],
            value=state["target"],
            label="Détail par requête pour",
            on_change=lambda e: change("target", e.value),
        ).mark("target")
    columns = [
        {"name": c, "label": label, "field": c, "align": "left" if c == "name" else "right"}
        for c, label in [
            ("name", "Stratégie"),
            ("delta", "Écart moyen"),
            ("ci", "IC à 95 %"),
            ("p", "p"),
            ("wins", "Gains"),
            ("ties", "Égalités"),
            ("losses", "Pertes"),
        ]
    ]
    rows = []
    deltas: dict[str, float] = {}
    for other in names[1:]:
        try:
            pc = paired_comparison(record.reports[first], record.reports[other], metric)
        except ValueError as exc:
            rows.append({"name": other, "delta": str(exc), **dict.fromkeys(("ci", "p"), "")})
            continue
        if other == state["target"]:
            deltas = pc.deltas
        rows.append(
            {
                "name": other,
                "delta": _fr(pc.mean_delta),
                "ci": f"[{_fr(pc.ci_low)} ; {_fr(pc.ci_high)}]",
                "p": _fr(pc.p_value, 3),
                "wins": pc.wins,
                "ties": pc.ties,
                "losses": pc.losses,
            }
        )
    ui.table(columns=columns, rows=rows, row_key="name").props("flat dense").classes("w-full").mark(
        "paired"
    )
    target = state["target"]
    if not deltas or target not in record.reports:
        return
    a_values = {q.query_id: q.metrics[metric] for q in record.reports[first].queries}
    b_values = {q.query_id: q.metrics[metric] for q in record.reports[target].queries}
    ordered = sorted(deltas.items(), key=lambda kv: (kv[1], kv[0]))
    ui.label("Par requête, les régressions d'abord (un clic ouvre la comparaison)").classes(
        "body-sm"
    )
    per_query = [
        {"name": "query_id", "label": "Requête", "field": "query_id", "align": "left"},
        {"name": "text", "label": "Texte", "field": "text", "align": "left"},
        {"name": "a", "label": first, "field": "a", "align": "right"},
        {"name": "b", "label": target, "field": "b", "align": "right"},
        {"name": "delta", "label": "Écart", "field": "delta", "align": "right"},
    ]
    table = (
        ui.table(
            columns=per_query,
            rows=[
                {
                    "query_id": qid,
                    "text": record.queries.get(qid, ""),
                    "a": _fr(a_values[qid]),
                    "b": _fr(b_values[qid]),
                    "delta": _fr(delta),
                }
                for qid, delta in ordered
            ],
            row_key="query_id",
            pagination=20,
        )
        .props("flat dense")
        .classes("w-full cursor-pointer")
        .mark("per-query")
    )
    table.on(
        "rowClick",
        lambda e: ui.navigate.to(compare_url(record, e.args[1]["query_id"], first, target)),
    )
