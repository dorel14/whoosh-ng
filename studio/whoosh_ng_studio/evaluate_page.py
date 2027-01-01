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
from whoosh_ng_studio.components import (
    index_select,
    load,
    pick_index,
    score,
    show_error,
    strategy,
    strategy_request,
    url,
)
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
from whoosh_ng_studio.query import MAX_LIMIT

__all__ = ["compare_url", "evaluate_page"]

#: Most strategies compared at once.
MAX_STRATEGIES = 4
#: Names of the strategies, in order.
LABELS = [chr(ord("A") + i) for i in range(MAX_STRATEGIES)]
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


def evaluate_page(backend: StudioBackend, settings: EvalSettings, name: str | None = None) -> None:
    """Evaluation page: query set, strategies and results; saved runs in a second tab."""
    store = RunStore(settings.data_dir)
    with theme.page():
        theme.page_head("Évaluer la qualité de recherche")
        picked = pick_index(backend, name)
        if picked is None:
            return
        names, index = picked
        caps = load("Impossible de lire l'index", lambda: backend.capabilities(index))
        if caps is None:
            return
        with ui.column().classes("w-full gap-2"):
            with ui.tabs().props("align=left no-caps") as tabs:
                current = ui.tab("run", label="Évaluation")
                saved = ui.tab("history", label="Historique")
            with ui.tab_panels(tabs, value=current).classes("w-full"):
                with ui.tab_panel(current):
                    form = ui.column().classes("w-full gap-6 items-stretch")
                with ui.tab_panel(saved):
                    past = ui.column().classes("w-full gap-2 items-stretch")
        _Evaluation(backend, settings, store, names, index, caps, tabs, form, past)


class _Evaluation:
    """State and widgets of one open evaluation page."""

    def __init__(
        self,
        backend: StudioBackend,
        settings: EvalSettings,
        store: RunStore,
        names: list[str],
        index: str,
        caps: Any,
        tabs: ui.tabs,
        form: ui.column,
        past: ui.column,
    ) -> None:
        self.backend = backend
        self.settings = settings
        self.store = store
        self.index = index
        self.tabs = tabs
        self.past = past
        self.uploads: dict[str, tuple[str, bytes]] = {}
        self.queries: Any = None
        self.qrels: Any = None
        self.progress = (0, 1)
        self.busy = False
        with form:
            with ui.element("div").classes("wng-bar"):
                index_select(names, index, lambda v: ui.navigate.to(url("evaluate", v)))
            with theme.section("1. Jeu de requêtes"):
                self._query_set()
            with theme.section("2. Stratégies"):
                self._strategies(caps)
            self._launcher()
            self.feedback = ui.column().classes("w-full gap-2")
            self.results = ui.column().classes("w-full gap-6 items-stretch")
        self._history()

    # -- query set ------------------------------------------------------------------

    def _query_set(self) -> None:
        ui.label(
            "Un fichier de requêtes (.jsonl BEIR ou TSV « id, tabulation, texte ») "
            "et un fichier de qrels (TREC ou BEIR)."
        ).classes("body-sm text-muted")
        self.source: ui.toggle | None = None
        self.paths: tuple[ui.input, ui.input] | None = None
        files = None
        if self.settings.eval_roots:
            self.source = theme.segmented(
                {"server": "Fichiers du serveur", "upload": "Envoyer des fichiers"}, "server"
            ).mark("set-source")
            with ui.element("div").classes("wng-pair") as files:
                self.paths = (
                    ui.input("Chemin des requêtes").props("outlined dense").mark("path-queries"),
                    ui.input("Chemin des qrels").props("outlined dense").mark("path-qrels"),
                )
        with ui.element("div").classes("wng-pair") as uploads:
            for kind, label in (("queries", "Requêtes"), ("qrels", "Qrels")):
                ui.upload(
                    label=label,
                    max_files=1,
                    max_file_size=MAX_UPLOAD,
                    auto_upload=True,
                    on_upload=self._remember(kind),
                ).props("flat").classes("wng-upload").mark(f"upload-{kind}")
        if self.source is not None and files is not None:
            files.bind_visibility_from(self.source, "value", value="server")
            uploads.bind_visibility_from(self.source, "value", value="upload")
        with ui.row().classes("items-center gap-4"):
            theme.secondary_button("Charger le jeu", on_click=self._load_set).mark("load-set")
            self.set_box = ui.column().classes("gap-1")

    def _remember(self, kind: str) -> Any:
        async def handler(e: Any) -> None:
            self.uploads[kind] = (e.file.name, await e.file.read())

        return handler

    def _read_set(self) -> tuple[Any, Any]:
        """Read the query set: server files under the eval roots, or the uploads."""
        if self.paths is not None and self.source is not None and self.source.value == "server":
            queries_path, qrels_path = (
                resolve_eval_path(field.value or "", self.settings.eval_roots)
                for field in self.paths
            )
            return load_queries(queries_path), load_qrels(qrels_path)
        if "queries" not in self.uploads or "qrels" not in self.uploads:
            raise ValueError("envoyez le fichier de requêtes et le fichier de qrels")
        return parse_queries(*self.uploads["queries"]), parse_qrels(*self.uploads["qrels"])

    async def _load_set(self) -> None:
        self.set_box.clear()
        self.queries = self.qrels = None
        try:
            queries, qrels = await run.io_bound(self._read_set)
            total, judged, unjudged = qrels_summary(queries, qrels)
            ids = qrels_doc_ids(qrels, CHECK_IDS)
            missing = await run.io_bound(self.backend.missing_doc_ids, self.index, ids)
        except (ValueError, OSError) as exc:
            with self.set_box:
                ui.label(f"Jeu de requêtes refusé : {exc}").classes("body-sm text-negative").props(
                    "role=alert"
                ).mark("set-error")
            return
        except Exception as exc:
            with self.set_box:
                show_error("Lecture du jeu impossible", exc)
            return
        self.queries, self.qrels = queries, qrels
        with self.set_box:
            ui.label(
                f"{theme.fr_count(total)} requêtes, {theme.fr_count(judged)} jugées, "
                f"{theme.fr_count(unjudged)} ignorées (sans document pertinent)."
            ).classes("body-sm").mark("set-summary")
            if missing is None:
                ui.label(
                    "Ids de qrels absents de l'index : non vérifiable, "
                    "l'index n'a pas de champ identifiant indexé."
                ).classes("caption text-muted").mark("set-missing")
            else:
                shown = ", ".join(missing[:SAMPLE_IDS])
                ui.label(
                    f"Ids de qrels absents de l'index : {len(missing)} sur {len(ids)} vérifiés"
                    + (f" (par exemple {shown})" if missing else "")
                    + "."
                ).classes("body-sm text-warning" if missing else "caption text-muted").mark(
                    "set-missing"
                )

    # -- strategies and launch ---------------------------------------------------------

    def _strategies(self, caps: Any) -> None:
        with ui.row().classes("items-center gap-3"):
            ui.label("Nombre de stratégies").classes("body-sm")
            self.count = theme.segmented(list(range(1, MAX_STRATEGIES + 1)), 2).mark(
                "strategy-count"
            )
        self.widgets: list[dict[str, Any]] = []
        with ui.element("div").classes("wng-pair"):
            for i, label in enumerate(LABELS):
                with ui.element("div") as box:
                    self.widgets.append(
                        strategy(
                            caps,
                            f"Stratégie {label}",
                            "hybrid" if i == 1 and caps.semantic else "lexical",
                            f"s{i}",
                        )
                    )
                box.bind_visibility_from(self.count, "value", backward=lambda n, i=i: n > i)

    def _launcher(self) -> None:
        with ui.element("div").classes("wng-bar"):
            theme.primary_button("Lancer l'évaluation", on_click=self._launch).mark("run")
            self.k = (
                ui.number("Résultats évalués (K)", value=10, min=1, max=MAX_LIMIT, precision=0)
                .props("outlined dense stack-label")
                .classes("w-44")
                .mark("k")
            )
        self.bar = ui.linear_progress(value=0, show_value=False).classes("w-full").mark("progress")
        self.bar.set_visibility(False)
        self.timer = ui.timer(
            0.2, lambda: self.bar.set_value(self.progress[0] / self.progress[1]), active=False
        )

    def _on_progress(self, done: int, total: int) -> None:
        self.progress = (done, max(total, 1))

    async def _launch(self) -> None:
        if self.busy:
            return
        if self.queries is None:
            ui.notify("Chargez d'abord un jeu de requêtes.", type="warning")
            return
        queries = self.queries
        requests = {
            label: strategy_request("", widgets)
            for label, widgets in zip(LABELS[: int(self.count.value)], self.widgets, strict=False)
        }
        k = int(self.k.value or 10)
        self.feedback.clear()
        self.busy, self.progress = True, (0, 1)
        self.bar.set_visibility(True)
        self.timer.activate()
        try:
            reports = await run.io_bound(
                self.backend.evaluate,
                self.index,
                requests,
                queries,
                self.qrels,
                k,
                self._on_progress,
            )
        except Exception as exc:
            with self.feedback:
                show_error("L'évaluation a échoué", exc)
            return
        finally:
            self.busy = False
            self.timer.deactivate()
            self.bar.set_visibility(False)
        seen = {q.query_id for r in reports.values() for q in r.queries}
        record = EvalRun(
            self.index,
            k,
            {n: strategy_to_dict(r) for n, r in requests.items()},
            reports,
            {i: t for i, t in queries.items() if i in seen},
        )
        try:
            self.store.save(record)
        except OSError as exc:
            with self.feedback:
                show_error("Enregistrement du run impossible", exc)
        self._show(record)
        self._history()

    def _show(self, record: EvalRun) -> None:
        state = {"metric": "ndcg", "target": next(iter(list(record.reports)[1:]), None)}

        def draw() -> None:
            self.results.clear()
            with self.results:
                _results(record, state, draw)

        draw()

    # -- history -----------------------------------------------------------------------

    def _history(self) -> None:
        self.past.clear()
        runs = self.store.history()
        with self.past:
            if not runs:
                theme.empty(
                    "Aucun run enregistré. Chaque évaluation terminée est gardée ici."
                ).mark("no-history")
                return
            for item in runs:
                with (
                    ui.column().classes("wng-strategy w-full").mark(f"run-{item.run_id}"),
                    ui.row().classes("items-center justify-between w-full"),
                ):
                    with ui.column().classes("gap-1"):
                        ui.label(f"{item.index}, {theme.fr_datetime(item.created)}").classes(
                            "label"
                        )
                        means = ", ".join(f"{n} : {score(v)}" for n, v in item.ndcg.items())
                        ui.label(f"nDCG {means}").classes("caption text-muted")
                    with ui.row().classes("gap-2"):
                        theme.secondary_button(
                            "Ouvrir", on_click=lambda _, i=item.run_id: self._reopen(i)
                        ).mark(f"open-{item.run_id}")
                        ui.button(
                            "Supprimer", on_click=lambda _, i=item.run_id: self._forget(i)
                        ).props("flat no-caps color=negative").mark(f"delete-{item.run_id}")

    def _reopen(self, run_id: str) -> None:
        self.feedback.clear()
        self.tabs.set_value("run")
        try:
            self._show(self.store.load(run_id))
        except ValueError as exc:
            with self.feedback:
                show_error("Run illisible", exc)

    def _forget(self, run_id: str) -> None:
        self.store.delete(run_id)
        self._history()


def _results(record: EvalRun, state: dict[str, Any], refresh: Any) -> None:
    """Means, paired comparison, per-query table and exports of ``record``."""
    names = list(record.reports)
    columns: list[Any] = [("name", "Stratégie")]
    columns += [(m, f"{_METRIC_LABELS[m]}@{record.k}", "right") for m in METRICS]
    columns += [
        ("queries", "Requêtes", "right"),
        ("lat_mean", "Latence moy. (ms)", "right"),
        ("lat_p95", "Latence p95 (ms)", "right"),
    ]
    rows = []
    for n, report in record.reports.items():
        means, latency = report.means, report.latency
        rows.append(
            {
                "name": n,
                **{m: score(means[m]) for m in METRICS},
                "queries": len(report.queries),
                "lat_mean": score(latency["mean"], 2),
                "lat_p95": score(latency["p95"], 2),
            }
        )
    stem = f"evaluation-{record.index}-{record.created[:19].replace(':', '')}"
    with theme.section(f"Résultats sur « {record.index} », K = {record.k}"):
        theme.table(columns, rows, "name").mark("means")
        with ui.row().classes("gap-2"):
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
    if len(names) >= 2:
        with theme.section(f"Comparaison avec la stratégie {names[0]}"):
            _paired(record, state, refresh)


def _paired(record: EvalRun, state: dict[str, Any], refresh: Any) -> None:
    """Paired comparison of every strategy with the first, then the per-query table."""
    names = list(record.reports)
    first = names[0]
    metric = state["metric"]
    with ui.row().classes("items-center gap-3"):

        def change(key: str, value: Any) -> None:
            state[key] = value
            refresh()

        theme.select(
            {m: _METRIC_LABELS[m] for m in METRICS},
            "Métrique",
            value=metric,
            on_change=lambda e: change("metric", e.value),
        ).classes("min-w-32").mark("metric")
        theme.select(
            names[1:],
            "Détail par requête pour",
            value=state["target"],
            on_change=lambda e: change("target", e.value),
        ).classes("min-w-48").mark("target")
    columns: list[Any] = [
        ("name", "Stratégie"),
        ("delta", "Écart moyen", "right"),
        ("ci", "IC à 95 %", "right"),
        ("p", "p", "right"),
        ("wins", "Gains", "right"),
        ("ties", "Égalités", "right"),
        ("losses", "Pertes", "right"),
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
                "delta": score(pc.mean_delta),
                "ci": f"[{score(pc.ci_low)} ; {score(pc.ci_high)}]",
                "p": score(pc.p_value, 3),
                "wins": pc.wins,
                "ties": pc.ties,
                "losses": pc.losses,
            }
        )
    theme.table(columns, rows, "name").mark("paired")
    target = state["target"]
    if not deltas or target not in record.reports:
        return
    a_values = {q.query_id: q.metrics[metric] for q in record.reports[first].queries}
    b_values = {q.query_id: q.metrics[metric] for q in record.reports[target].queries}
    ordered = sorted(deltas.items(), key=lambda kv: (kv[1], kv[0]))
    ui.label("Par requête, les régressions d'abord (un clic ouvre la comparaison)").classes(
        "body-sm text-muted"
    )
    table = (
        theme.table(
            [
                ("query_id", "Requête"),
                ("text", "Texte"),
                ("a", first, "right"),
                ("b", target, "right"),
                ("delta", "Écart", "right"),
            ],
            [
                {
                    "query_id": qid,
                    "text": record.queries.get(qid, ""),
                    "a": score(a_values[qid]),
                    "b": score(b_values[qid]),
                    "delta": score(delta),
                }
                for qid, delta in ordered
            ],
            "query_id",
        )
        .classes("wng-table--pick")
        .mark("per-query")
    )
    table.pagination = {"rowsPerPage": 20}
    table.on(
        "rowClick",
        lambda e: ui.navigate.to(compare_url(record, e.args[1]["query_id"], first, target)),
    )
