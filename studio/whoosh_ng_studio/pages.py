"""Search Studio pages: indexes, datasets, queries, hit details and strategy comparison.

Every value shown comes from the :class:`~whoosh_ng_studio.backend.StudioBackend`;
pages format it, they never compute it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from nicegui import run, ui

from whoosh_modern.searching.parsing import QueryTooCostlyError
from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend, UnknownDatasetError, UnknownIndexError
from whoosh_ng_studio.query import QueryHit, QueryRequest, QueryResults
from whoosh_ng_studio.summary import matched_label, summarize

__all__ = [
    "PAGE_SIZE",
    "compare_page",
    "dataset_page",
    "datasets_page",
    "home",
    "index_page",
    "operations_page",
    "query_page",
]

logger = logging.getLogger(__name__)

#: Documents per page in the documents tab.
PAGE_SIZE = 20
#: Longest cell text in the documents table; longer values are cut.
CELL_MAX = 120


def _error(message: str, exc: Exception) -> None:
    """Show a backend failure on the page (logged as a warning, not raised)."""
    logger.warning("Search Studio: %s", message, exc_info=True)
    ui.label(f"{message} : {exc}").classes("body").props("role=alert").mark("error")


def _load(message: str, read: Callable[[], Any]) -> Any:
    """Call ``read``; on failure show ``message`` and return ``None``."""
    try:
        return read()
    except Exception as exc:  # any backend failure must show, not break the page
        _error(message, exc)
        return None


def home(backend: StudioBackend) -> None:
    """Home page: one card per index, linking to its explorer."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Index").classes("h2")
        summaries = _load("Impossible de lire les index", backend.indexes)
        if summaries is None:
            return
        if not summaries:
            ui.label(
                "Aucun index. Lancez « whoosh-ng-studio DOSSIER » avec un dossier d'index."
            ).classes("body").mark("empty")
            return
        with ui.row().classes("gap-4"):
            for summary in summaries:
                with (
                    ui.link(target=f"/index/{quote(summary.name, safe='')}").classes(
                        "no-underline"
                    ),
                    ui.card().mark(f"index-{summary.name}"),
                ):
                    ui.label(summary.name).classes("h4")
                    ui.label(f"{theme.fr_count(summary.doc_count)} documents").classes("body-sm")
                    ui.label(", ".join(summary.fields)).classes("caption")


def _yes(flag: bool) -> str:
    return "oui" if flag else ""


def _schema_tab(backend: StudioBackend, name: str) -> None:
    fields = _load("Impossible de lire le schéma", lambda: backend.schema(name))
    if fields is None:
        return
    columns = [
        {"name": key, "label": label, "field": key, "align": "left"}
        for key, label in [
            ("name", "Champ"),
            ("type", "Type"),
            ("kind", "Nature"),
            ("indexed", "Indexé"),
            ("stored", "Stocké"),
            ("unique", "Unique"),
            ("sortable", "Triable"),
            ("scorable", "Pondéré"),
            ("analyzer", "Analyseur"),
        ]
    ]
    rows = [
        {
            "name": f.name,
            "type": f.type if f.dimension is None else f"{f.type} ({f.dimension})",
            "kind": f.kind,
            "indexed": _yes(f.indexed),
            "stored": _yes(f.stored),
            "unique": _yes(f.unique),
            "sortable": _yes(f.sortable),
            "scorable": _yes(f.scorable),
            "analyzer": f.analyzer or "",
        }
        for f in fields
    ]
    ui.table(columns=columns, rows=rows, row_key="name").props("flat dense").classes("w-full").mark(
        "schema"
    )


def _stats_tab(backend: StudioBackend, name: str) -> None:
    # Frequent terms are read on demand (see _top_terms): they scan the term
    # dictionary of each field.
    stats = _load("Impossible de lire les statistiques", lambda: backend.stats(name, top_terms=0))
    if stats is None:
        return
    with ui.row().classes("gap-6"):
        for label, value in [
            ("Documents", stats.doc_count),
            ("Supprimés non fusionnés", stats.deleted_count),
            ("Segments", stats.segment_count),
        ]:
            with ui.column().classes("gap-0"):
                theme.eyebrow(label)
                ui.label(theme.fr_count(value)).classes("h3")
    if not stats.fields:
        ui.label("Aucun champ texte indexé.").classes("body")
        return
    columns = [
        {"name": key, "label": label, "field": key, "align": "left"}
        for key, label in [
            ("name", "Champ"),
            ("distinct", "Termes distincts"),
            ("total", "Termes au total"),
            ("average", "Longueur moyenne"),
        ]
    ]
    rows = [
        {
            "name": f.name,
            "distinct": theme.fr_count(f.distinct_terms),
            "total": "" if f.total_terms is None else theme.fr_count(f.total_terms),
            "average": ""
            if f.average_length is None
            else f"{f.average_length:.1f}".replace(".", ","),
        }
        for f in stats.fields
    ]
    ui.table(columns=columns, rows=rows, row_key="name").props("flat dense").classes("w-full").mark(
        "stats"
    )
    _top_terms(backend, name, [f.name for f in stats.fields])


def _top_terms(backend: StudioBackend, name: str, fields: list[str]) -> None:
    """One "Calculer" button per field whose frequent terms mean something.

    Identifiers and unique keys are left out: each value is in one document.
    """
    infos = _load("Impossible de lire le schéma", lambda: backend.schema(name)) or []
    keys = {f.name for f in infos if f.type == "ID" or f.unique}
    fields = [f for f in fields if f not in keys]
    if not fields:
        return
    theme.eyebrow("Termes les plus fréquents")
    for field in fields:
        with ui.row().classes("items-center gap-3 w-full"):
            ui.label(field).classes("body w-40")
            holder = ui.row().classes("items-center").mark(f"top-{field}")
            with holder:
                ui.button(
                    "Calculer",
                    on_click=lambda _, f=field, h=holder: _show_top_terms(backend, name, f, h),
                ).props("flat dense no-caps").mark(f"top-button-{field}")


def _show_top_terms(backend: StudioBackend, name: str, field: str, holder: ui.row) -> None:
    holder.clear()
    with holder:
        terms = _load("Impossible de lire les termes", lambda: backend.top_terms(name, field))
        if terms is not None:
            text = ", ".join(f"{term} ({weight:g})" for term, weight in terms)
            ui.label(text or "Aucun terme.").classes("body")


def _cell(value: Any) -> str:
    text = str(value)
    return text if len(text) <= CELL_MAX else text[: CELL_MAX - 1] + "…"


def _documents_tab(backend: StudioBackend, name: str) -> None:
    state = {"offset": 0}

    @ui.refreshable
    def view() -> None:
        page = _load(
            "Impossible de lire les documents",
            lambda: backend.browse(name, offset=state["offset"], limit=PAGE_SIZE),
        )
        if page is None:
            return
        if not page.documents:
            ui.label("Aucun document.").classes("body").mark("no-documents")
            return
        keys = sorted({key for _docnum, fields in page.documents for key in fields})
        columns = [{"name": "_docnum", "label": "N°", "field": "_docnum", "align": "left"}]
        columns += [{"name": k, "label": k, "field": k, "align": "left"} for k in keys]
        rows = [
            {"_docnum": docnum, **{k: _cell(v) for k, v in fields.items()}}
            for docnum, fields in page.documents
        ]
        ui.table(columns=columns, rows=rows, row_key="_docnum").props("flat dense").classes(
            "w-full"
        ).mark("documents")
        first, last = page.offset + 1, page.offset + len(page.documents)
        with ui.row().classes("items-center gap-3"):
            theme.secondary_button("Précédent", on_click=lambda: move(-PAGE_SIZE)).props(
                f"{'disable' if page.offset == 0 else ''}"
            ).mark("previous")
            ui.label(
                f"{theme.fr_count(first)}–{theme.fr_count(last)} sur {theme.fr_count(page.total)}"
            ).classes("body-sm").mark("range")
            theme.secondary_button("Suivant", on_click=lambda: move(PAGE_SIZE)).props(
                f"{'disable' if last >= page.total else ''}"
            ).mark("next")

    def move(step: int) -> None:
        state["offset"] = max(0, state["offset"] + step)
        view.refresh()

    view()


def index_page(backend: StudioBackend, name: str) -> None:
    """Explorer of one index: schema, statistics and documents tabs."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.link("Tous les index", "/").classes("body-sm")
        with ui.row().classes("items-center gap-4"):
            ui.label(name).classes("h2")
            ui.link("Interroger cet index", f"/query/{quote(name, safe='')}").classes("body").mark(
                "query-link"
            )
        try:
            backend.schema(name)
        except UnknownIndexError:
            ui.label(f"Aucun index ne s'appelle « {name} ».").classes("body").mark("not-found")
            return
        except Exception as exc:
            _error("Impossible de lire l'index", exc)
            return
        with ui.tabs() as tabs:
            schema = ui.tab("Schéma")
            stats = ui.tab("Statistiques")
            documents = ui.tab("Documents")
        with ui.tab_panels(tabs, value=schema).classes("w-full"):
            with ui.tab_panel(schema):
                _schema_tab(backend, name)
            with ui.tab_panel(stats):
                _stats_tab(backend, name)
            with ui.tab_panel(documents):
                _documents_tab(backend, name)


def datasets_page(backend: StudioBackend) -> None:
    """Dataset definitions: one row each, with its problems."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Datasets").classes("h2")
        datasets = _load("Impossible de lire les datasets", backend.datasets)
        if datasets is None:
            return
        if not datasets:
            ui.label(
                "Aucun dataset. Lancez « whoosh-ng-studio --datasets DOSSIER » "
                "avec le dossier d'un FileDatasetStore."
            ).classes("body").mark("empty")
            return
        with ui.column().classes("w-full gap-3"):
            for dataset in datasets:
                issues = _load(
                    "Impossible de vérifier le dataset",
                    lambda d=dataset: backend.dataset_issues(d.name),
                )
                with (
                    ui.link(target=f"/dataset/{quote(dataset.name, safe='')}").classes(
                        "no-underline w-full"
                    ),
                    ui.card().classes("w-full").mark(f"dataset-{dataset.name}"),
                    ui.row().classes("items-center gap-4"),
                ):
                    ui.label(dataset.name).classes("h4")
                    theme.tag(dataset.source_ref.connector)
                    ui.label(
                        f"{len(dataset.mapping.fields)} champs · id : {dataset.id_field} "
                        f"· version {dataset.version}"
                    ).classes("body-sm")
                    if issues:
                        ui.label(f"{len(issues)} problème(s)").classes("body-sm text-warning")
                    elif issues is not None:
                        ui.label("Valide").classes("body-sm text-positive")


def dataset_page(backend: StudioBackend, name: str) -> None:
    """One dataset: source, problems and field mapping."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.link("Tous les datasets", "/datasets").classes("body-sm")
        ui.label(name).classes("h2")
        try:
            dataset = backend.dataset(name)
            issues = backend.dataset_issues(name)
        except UnknownDatasetError:
            ui.label(f"Aucun dataset ne s'appelle « {name} ».").classes("body").mark("not-found")
            return
        except Exception as exc:
            _error("Impossible de lire le dataset", exc)
            return
        theme.eyebrow("Source")
        ui.label(f"Connecteur : {dataset.source_ref.connector}").classes("body")
        if dataset.source_ref.options:
            # Options hold secret references (env:, keyring:), never secret values.
            theme.code_block(json.dumps(dataset.source_ref.options, indent=2), "json")
        ui.label(
            f"Version {dataset.version} · créé {dataset.created or '–'}"
            f" · modifié {dataset.updated or '–'}"
        ).classes("caption")
        theme.eyebrow("Problèmes")
        if issues:
            with ui.column().classes("gap-1").mark("issues"):
                for issue in issues:
                    ui.label(f"{issue.code} : {issue.message}").classes("body text-warning")
        else:
            ui.label("Aucun : le dataset peut être indexé.").classes("body").mark("no-issues")
        theme.eyebrow("Mapping")
        columns = [
            {"name": key, "label": label, "field": key, "align": "left"}
            for key, label in [
                ("source", "Colonne source"),
                ("target", "Champ"),
                ("role", "Rôle"),
                ("convert", "Conversion"),
                ("stored", "Stocké"),
                ("required", "Obligatoire"),
                ("analyzer", "Analyseur"),
            ]
        ]
        rows = [
            {
                "source": m.source,
                "target": m.target,
                "role": m.role,
                "convert": m.convert or "",
                "stored": _yes(m.stored),
                "required": _yes(m.required),
                "analyzer": m.analyzer or "",
            }
            for m in dataset.mapping.fields
        ]
        ui.table(columns=columns, rows=rows, row_key="source").props("flat dense").classes(
            "w-full"
        ).mark("mapping")


_MODES = {"lexical": "Lexicale", "vector": "Vectorielle", "hybrid": "Hybride"}
_SCORE_LABELS = {
    "rerank": "Score de reranking",
    "fusion": "Score fusionné",
    "lexical": "Score lexical",
    "vector": "Score vectoriel",
    "sparse": "Score sparse",
}


def _score(value: float) -> str:
    return f"{value:.4f}".replace(".", ",")


def query_page(backend: StudioBackend, name: str | None = None) -> None:
    """Query Studio: run lexical, vector or hybrid searches on one index."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Requête").classes("h2")
        summaries = _load("Impossible de lire les index", backend.indexes)
        if summaries is None:
            return
        names = [s.name for s in summaries]
        if not names:
            ui.label("Aucun index à interroger.").classes("body").mark("empty")
            return
        if name is not None and name not in names:
            ui.label(f"Aucun index ne s'appelle « {name} ».").classes("body").mark("not-found")
            return
        state: dict[str, Any] = {
            "index": name or names[0],
            "offset": 0,
            "request": None,
            "filters": [],
            "expanded": set(),
        }

        @ui.refreshable
        def form() -> None:
            index = state["index"]
            caps = _load("Impossible de lire l'index", lambda: backend.capabilities(index))
            fields = _load("Impossible de lire le schéma", lambda: backend.schema(index))
            if caps is None or fields is None:
                return
            text_fields = [f.name for f in fields if f.kind == "text" and f.indexed]
            sortable = [f.name for f in fields if f.sortable]
            with ui.row().classes("items-end gap-4 w-full"):
                ui.select(
                    names, value=index, label="Index", on_change=lambda e: switch(e.value)
                ).mark("index-select")
                mode = ui.toggle(_MODES, value="lexical").mark("mode")
                if not caps.semantic:
                    mode.props("disable")
                    ui.label(
                        "Vectorielle et hybride : cet index n'a pas de vecteurs ni d'embedder."
                    ).classes("caption")
            box = theme.search_field("Votre requête").classes("w-full").mark("query-input")
            with ui.row().classes("items-end gap-4"):
                field_select = (
                    ui.select(text_fields, multiple=True, label="Champs (tous par défaut)")
                    .classes("min-w-48")
                    .mark("fields")
                )
                group = ui.toggle(
                    {"and": "Tous les termes", "or": "Au moins un terme"}, value="and"
                )
                with (
                    ui.row()
                    .classes("items-end gap-2")
                    .bind_visibility_from(mode, "value", value="lexical")
                ):
                    sort = ui.select(
                        {"": "Pertinence", **{f: f for f in sortable}}, value="", label="Tri"
                    ).mark("sort")
                    reverse = ui.checkbox("Décroissant")
                with (
                    ui.row()
                    .classes("items-end gap-2")
                    .bind_visibility_from(mode, "value", value="hybrid")
                ):
                    method = ui.toggle({"rrf": "RRF", "weighted": "Pondérée"}, value="rrf").mark(
                        "method"
                    )
                    alpha = (
                        ui.slider(min=0, max=1, step=0.05, value=0.5).props("label").classes("w-32")
                    )
                    rerank = ui.checkbox("Reranking", value=False)
                    if not caps.rerank:
                        rerank.props("disable")

            def run() -> None:
                state["offset"] = 0
                state["request"] = dict(
                    text=box.value or "",
                    mode=mode.value,
                    fields=tuple(field_select.value) or None,
                    group=group.value,
                    sort_field=sort.value or None,
                    sort_reverse=bool(reverse.value),
                    method=method.value,
                    alpha=float(alpha.value if alpha.value is not None else 0.5),
                    rerank=bool(rerank.value),
                )
                results.refresh()

            box.on("keydown.enter", run)
            theme.primary_button("Rechercher", on_click=run).mark("run")

        def switch(index: str) -> None:
            state.update(index=index, offset=0, request=None, filters=[], expanded=set())
            form.refresh()
            results.refresh()

        @ui.refreshable
        def results() -> None:
            if state["request"] is None:
                return
            if not state["request"]["text"].strip():
                ui.label("Saisissez une requête.").classes("body").mark("no-query")
                return
            vector = state["request"]["mode"] == "vector"
            filters = () if vector else tuple(state["filters"])
            try:
                request = QueryRequest(**state["request"], offset=state["offset"], filters=filters)
                page = backend.query(state["index"], request)
            except QueryTooCostlyError as exc:
                ui.label(f"Requête trop coûteuse : {exc}").classes("body text-warning").props(
                    "role=alert"
                ).mark("too-costly")
                return
            except Exception as exc:
                _error("La recherche a échoué", exc)
                return
            summary = "" if page.total is None else f"{theme.fr_count(page.total)} résultats · "
            ui.label(f"{summary}requête analysée : {page.parsed}").classes("body-sm").mark(
                "summary"
            )
            if filters:
                with ui.row().classes("items-center gap-2").mark("active-filters"):
                    ui.label("Filtres :").classes("body-sm")
                    for f_name, f_value in filters:
                        ui.chip(
                            f"{f_name} : {f_value}",
                            removable=True,
                            on_value_change=lambda _, pair=(f_name, f_value): toggle(pair),
                        ).props("dense").mark("filter-chip")
            with ui.row().classes("w-full gap-6 items-start no-wrap"):
                if page.facets:
                    _facets(page.facets, filters, state["expanded"], toggle)
                with ui.column().classes("grow gap-2 min-w-0"):
                    hits_table(request, page)

        def hits_table(request: QueryRequest, page: QueryResults) -> None:
            if not page.hits:
                ui.label("Aucun résultat.").classes("body").mark("no-hits")
                return
            score_keys = [k for k in _SCORE_LABELS if any(k in h.scores for h in page.hits)]
            field_keys = sorted({k for h in page.hits for k in h.fields})
            columns = [
                {"name": "rank", "label": "Rang", "field": "rank", "align": "left"},
                {"name": "doc_id", "label": "Id", "field": "doc_id", "align": "left"},
            ]
            columns += [
                {"name": k, "label": _SCORE_LABELS[k], "field": k, "align": "right"}
                for k in score_keys
            ]
            if request.mode != "vector":
                columns.append(
                    {"name": "matched", "label": "Trouvé dans", "field": "matched", "align": "left"}
                )
            columns += [
                {"name": f"f_{k}", "label": k, "field": f"f_{k}", "align": "left"}
                for k in field_keys
            ]
            if not field_keys:
                ui.label(
                    "Cet index ne stocke aucun champ : seuls l'id, les scores et les champs "
                    "où la requête a été trouvée peuvent être affichés."
                ).classes("caption").mark("no-stored")
            rows = [
                {
                    "rank": hit.rank + 1,
                    "doc_id": hit.doc_id,
                    "matched": matched_label(hit.matched),
                    **{k: _score(hit.scores[k]) if k in hit.scores else "" for k in score_keys},
                    **{f"f_{k}": _cell(v) for k, v in hit.fields.items()},
                }
                for hit in page.hits
            ]
            table = (
                ui.table(columns=columns, rows=rows, row_key="rank")
                .props("flat dense")
                .classes("w-full cursor-pointer")
                .mark("hits")
            )
            hits = {hit.rank + 1: hit for hit in page.hits}
            picker = (
                ui.select(
                    {rank: f"{rank} · {hit.doc_id}" for rank, hit in hits.items()},
                    label="Détail du résultat",
                    on_change=lambda e: detail.refresh(request, hits.get(e.value)),
                )
                .classes("min-w-64")
                .mark("detail-select")
            )
            table.on("rowClick", lambda e: picker.set_value(e.args[1]["rank"]))
            last = request.offset + len(page.hits)
            at_end = len(page.hits) < request.limit or (
                page.total is not None and last >= page.total
            )
            with ui.row().classes("items-center gap-3"):
                theme.secondary_button("Précédent", on_click=lambda: move(-request.limit)).props(
                    "disable" if request.offset == 0 else ""
                ).mark("previous")
                ui.label(f"{theme.fr_count(request.offset + 1)}–{theme.fr_count(last)}").classes(
                    "body-sm"
                ).mark("range")
                theme.secondary_button("Suivant", on_click=lambda: move(request.limit)).props(
                    "disable" if at_end else ""
                ).mark("next")

        def move(step: int) -> None:
            state["offset"] = max(0, state["offset"] + step)
            results.refresh()

        def toggle(pair: tuple[str, str]) -> None:
            if pair in state["filters"]:
                state["filters"].remove(pair)
            else:
                state["filters"].append(pair)
            state["offset"] = 0
            results.refresh()
            detail.refresh()

        @ui.refreshable
        def detail(request: QueryRequest | None = None, hit: QueryHit | None = None) -> None:
            if request is not None and hit is not None:
                _hit_detail(backend, state["index"], request, hit)

        form()
        results()
        detail()


def _hit_detail(backend: StudioBackend, index: str, request: QueryRequest, hit: QueryHit) -> None:
    """Show the stages that scored ``hit`` and the engine's explanation."""
    with ui.card().classes("w-full gap-2").mark("detail"):
        ui.label(f"Résultat {hit.rank + 1} · {hit.doc_id}").classes("h3")
        stages = [k for k in _SCORE_LABELS if k in hit.scores]
        if request.mode == "hybrid":
            stages += [k for k in ("lexical", "vector") if k not in hit.scores]
        rows = [
            {
                "stage": _SCORE_LABELS[k],
                "score": _score(hit.scores[k]) if k in hit.scores else "non trouvé",
                "rank": hit.ranks[k] + 1 if k in hit.ranks else "",
            }
            for k in stages
        ]
        columns = [
            {"name": "stage", "label": "Étape", "field": "stage", "align": "left"},
            {"name": "score", "label": "Score", "field": "score", "align": "right"},
            {"name": "rank", "label": "Rang dans l'étape", "field": "rank", "align": "right"},
        ]
        ui.table(columns=columns, rows=rows, row_key="stage").props("flat dense").mark("channels")
        explanation = _load(
            "Impossible d'expliquer ce résultat", lambda: backend.explain(index, request, hit)
        )
        if explanation is not None:
            with ui.column().classes("gap-1").mark("summary-lines"):
                for line in summarize(explanation):
                    ui.label(line).classes("body")
            with ui.expansion("Détail technique (arbre de score du moteur)").classes("w-full"):
                if explanation.lexical_tree is not None:
                    ui.tree([_tree_node(explanation.lexical_tree, "0")], label_key="label").props(
                        "dense"
                    ).classes("w-full").mark("score-tree").expand()
                with ui.expansion("Texte brut").classes("w-full"):
                    ui.label(str(explanation)).classes(
                        "body-sm font-mono whitespace-pre-wrap"
                    ).mark("explanation")
        elif request.mode == "vector":
            ui.label(
                "Recherche vectorielle : le score est la similarité donnée par le fournisseur."
            ).classes("caption").mark("no-explanation")


def _tree_node(node: Any, key: str) -> dict[str, Any]:
    """One ``ui.tree`` node of an engine score tree (and its children)."""
    flag = "" if node.matched else " (pas de correspondance)"
    details = ", ".join(
        f"{k}={v:.4g}" if isinstance(v, float | Decimal) else f"{k}={v}"
        for k, v in node.details.items()
    )
    suffix = f" [{details}]" if details else ""
    return {
        "id": key,
        "label": f"{node.score:.4f} · {node.description}{flag}{suffix}",
        "children": [_tree_node(c, f"{key}.{i}") for i, c in enumerate(node.children)],
    }


#: Facet values shown before "Afficher plus".
_FACET_SHOWN = 5


def _facets(
    facets: dict[str, list[tuple[str, int]]],
    active: tuple[tuple[str, str], ...],
    expanded: set[str],
    toggle: Callable[[tuple[str, str]], None],
) -> None:
    """Facet panel: the engine's counts per value; a click filters on it.

    "Afficher plus" swaps the top values for the whole list in a scroll area,
    in the browser (no new search); "Afficher moins" brings the top back.
    """
    with ui.column().classes("gap-3 w-64 shrink-0").mark("facets"):
        ui.label("Affiner").classes("h3")
        for name, values in facets.items():
            with ui.column().classes("gap-1 w-full").mark(f"facet-{name}"):
                ui.label(name).classes("body-sm font-bold")
                with ui.column().classes("gap-1") as top:
                    _facet_values(name, values[:_FACET_SHOWN], active, toggle)
                if len(values) <= _FACET_SHOWN:
                    continue
                with ui.scroll_area().classes("h-56 w-full border rounded") as everything:
                    _facet_values(name, values, active, toggle)
                button = ui.button().props("flat dense no-caps")
                button.on_click(
                    lambda _, n=name, t=top, e=everything, b=button: _swap(n, t, e, b, expanded)
                )
                _show(name in expanded, top, everything, button)
                button.mark("facet-more")


def _facet_values(
    name: str,
    values: list[tuple[str, int]],
    active: tuple[tuple[str, str], ...],
    toggle: Callable[[tuple[str, str]], None],
) -> None:
    for value, count in values:
        pair = (name, value)
        ui.checkbox(
            f"{value} ({theme.fr_count(count)})",
            value=pair in active,
            on_change=lambda _, pair=pair: toggle(pair),
        ).props("dense").mark("facet-value")


def _show(full: bool, top: Any, everything: Any, button: Any) -> None:
    top.set_visibility(not full)
    everything.set_visibility(full)
    button.set_text("Afficher moins" if full else "Afficher plus")


def _swap(name: str, top: Any, everything: Any, button: Any, expanded: set[str]) -> None:
    expanded ^= {name}
    if name not in expanded:
        everything.scroll_to(percent=0)
    _show(name in expanded, top, everything, button)


def _preset(raw: str | None) -> dict[str, Any]:
    """Read strategy settings given as JSON in a page URL (``{}`` when absent or invalid)."""
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    try:
        alpha = float(data.get("alpha", 0.5))
    except (TypeError, ValueError):
        alpha = 0.5
    data["alpha"] = min(max(alpha, 0.0), 1.0) if alpha == alpha else 0.5  # NaN -> default
    return data


def _strategy(
    caps: Any, title: str, mode: str, marker: str, preset: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Controls of one strategy (comparison and evaluation pages).

    ``preset`` holds starting values (``mode``, ``group``, ``method``, ``alpha``, ``rerank``).
    """
    preset = preset or {}
    if preset.get("mode") in _MODES and (caps.semantic or preset["mode"] == "lexical"):
        mode = preset["mode"]
    with ui.card().classes("gap-2").mark(marker):
        ui.label(title).classes("h3")
        widgets: dict[str, Any] = {"mode": ui.toggle(_MODES, value=mode).mark(f"{marker}-mode")}
        if not caps.semantic:
            widgets["mode"].props("disable")
        widgets["group"] = ui.toggle(
            {"and": "Tous les termes", "or": "Au moins un terme"},
            value="or" if preset.get("group") == "or" else "and",
        ).mark(f"{marker}-group")
        with (
            ui.row()
            .classes("items-end gap-2")
            .bind_visibility_from(widgets["mode"], "value", value="hybrid")
        ):
            widgets["method"] = ui.toggle(
                {"rrf": "RRF", "weighted": "Pondérée"},
                value=preset["method"] if preset.get("method") in ("rrf", "weighted") else "rrf",
            )
            widgets["alpha"] = ui.slider(
                min=0, max=1, step=0.05, value=preset.get("alpha", 0.5)
            ).props("label")
            widgets["rerank"] = ui.checkbox("Reranking", value=bool(preset.get("rerank", False)))
            if not caps.rerank:
                widgets["rerank"].props("disable")
    return widgets


def _strategy_request(text: str, widgets: dict[str, Any]) -> QueryRequest:
    alpha = widgets["alpha"].value
    return QueryRequest(
        text=text,
        mode=widgets["mode"].value,
        group=widgets["group"].value,
        method=widgets["method"].value,
        alpha=float(alpha if alpha is not None else 0.5),
        rerank=bool(widgets["rerank"].value),
    )


def _side(page: QueryResults, other: QueryResults, marker: str) -> None:
    """One column of the comparison: hits, main score and rank on the other side."""
    elsewhere = {hit.doc_id: hit.rank + 1 for hit in other.hits}
    if not page.hits:
        ui.label("Aucun résultat.").classes("body").mark(f"{marker}-empty")
        return
    columns = [
        {"name": "rank", "label": "Rang", "field": "rank", "align": "left"},
        {"name": "doc_id", "label": "Id", "field": "doc_id", "align": "left"},
        {"name": "score", "label": "Score", "field": "score", "align": "right"},
        {"name": "other", "label": "Rang en face", "field": "other", "align": "right"},
    ]
    rows = []
    for hit in page.hits:
        main = next((k for k in _SCORE_LABELS if k in hit.scores), None)
        rows.append(
            {
                "rank": hit.rank + 1,
                "doc_id": hit.doc_id,
                "score": "" if main is None else f"{_score(hit.scores[main])} ({main})",
                "other": elsewhere.get(hit.doc_id, "absent"),
            }
        )
    ui.table(columns=columns, rows=rows, row_key="rank").props("flat dense").classes("w-full").mark(
        f"{marker}-hits"
    )


def compare_page(
    backend: StudioBackend,
    name: str | None = None,
    q: str | None = None,
    a: str | None = None,
    b: str | None = None,
) -> None:
    """Run one query with two strategies and show both rankings side by side.

    ``q`` is a query to run at once and ``a`` / ``b`` the JSON settings of the
    two strategies (the evaluation page links here with them).
    """
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Comparer deux stratégies").classes("h2")
        summaries = _load("Impossible de lire les index", backend.indexes)
        if summaries is None:
            return
        names = [s.name for s in summaries]
        if not names:
            ui.label("Aucun index à interroger.").classes("body").mark("empty")
            return
        if name is not None and name not in names:
            ui.label(f"Aucun index ne s'appelle « {name} ».").classes("body").mark("not-found")
            return
        index = name or names[0]
        caps = _load("Impossible de lire l'index", lambda: backend.capabilities(index))
        if caps is None:
            return
        ui.select(
            names,
            value=index,
            label="Index",
            on_change=lambda e: ui.navigate.to(f"/compare/{quote(e.value, safe='')}"),
        ).mark("index-select")
        box = (
            theme.search_field("Votre requête", value=q or "").classes("w-full").mark("query-input")
        )
        with ui.row().classes("gap-4 w-full"):
            left = _strategy(caps, "Stratégie A", "lexical", "left", _preset(a))
            right = _strategy(
                caps,
                "Stratégie B",
                "hybrid" if caps.semantic else "lexical",
                "right",
                _preset(b),
            )

        @ui.refreshable
        def results(text: str | None = None) -> None:
            if text is None:
                return
            if not text.strip():
                ui.label("Saisissez une requête.").classes("body").mark("no-query")
                return
            try:
                pages = [
                    backend.query(index, _strategy_request(text, widgets))
                    for widgets in (left, right)
                ]
            except QueryTooCostlyError as exc:
                ui.label(f"Requête trop coûteuse : {exc}").classes("body text-warning").props(
                    "role=alert"
                ).mark("too-costly")
                return
            except Exception as exc:
                _error("La recherche a échoué", exc)
                return
            with ui.row().classes("gap-4 w-full no-wrap"):
                for marker, page, other in (
                    ("left", pages[0], pages[1]),
                    ("right", pages[1], pages[0]),
                ):
                    with ui.column().classes("flex-1"):
                        _side(page, other, marker)

        def run() -> None:
            results.refresh(box.value or "")

        box.on("keydown.enter", run)
        theme.primary_button("Comparer", on_click=run).mark("run")
        results(q)


_RUN_STATUS = {
    "running": "En cours",
    "succeeded": "Réussie",
    "partial": "Partielle",
    "failed": "Échec",
}


def _sync_section(backend: StudioBackend) -> None:
    """Datasets: run a synchronization, read the history of the runs."""
    ui.label("Synchronisation").classes("h3")
    datasets = _load("Impossible de lire les datasets", backend.datasets)
    if datasets is None:
        return
    if not datasets:
        ui.label("Aucun dataset à synchroniser.").classes("body").mark("sync-empty")
        return
    names = [d.name for d in datasets]

    @ui.refreshable
    def history(name: str) -> None:
        runs = _load("Impossible de lire l'historique", lambda: backend.sync_history(name))
        if runs is None:
            return
        if not runs:
            ui.label("Aucune synchronisation pour ce dataset.").classes("body").mark("sync-none")
            return
        columns = [
            {"name": k, "label": label, "field": k, "align": "left"}
            for k, label in (
                ("started", "Début"),
                ("finished", "Fin"),
                ("mode", "Mode"),
                ("trigger", "Déclencheur"),
                ("status", "Statut"),
                ("read", "Lus"),
                ("created", "Créés"),
                ("updated", "Mis à jour"),
                ("deleted", "Supprimés"),
                ("errors", "Erreurs"),
            )
        ]
        rows = [
            {
                "id": r.run_id,
                "started": r.started,
                "finished": r.finished,
                "mode": str(r.mode),
                "trigger": str(r.trigger),
                "status": _RUN_STATUS.get(str(r.status), str(r.status)),
                **r.counters.to_dict(),
            }
            for r in runs
        ]
        ui.table(columns=columns, rows=rows, row_key="id").props("flat dense").classes(
            "w-full"
        ).mark("sync-history")
        samples = [m for r in runs[:1] for m in r.error_samples]
        for message in samples:
            ui.label(message).classes("caption text-negative").mark("sync-error")

    with ui.row().classes("items-end gap-4"):
        picker = ui.select(
            names, value=names[0], label="Dataset", on_change=lambda e: history.refresh(e.value)
        ).mark("sync-dataset")
        mode = ui.toggle(
            {"incremental": "Incrémentale", "full": "Complète"}, value="incremental"
        ).mark("sync-mode")

        async def start() -> None:
            button.disable()
            try:
                await run.io_bound(backend.sync, picker.value, mode.value)
            except Exception as exc:
                logger.warning("Search Studio: sync failed", exc_info=True)
                ui.notify(f"Synchronisation impossible : {exc}", type="warning")
            finally:
                button.enable()
            history.refresh(picker.value)

        button = theme.primary_button("Synchroniser", on_click=start).mark("sync-run")
    history(names[0])


def _enrichment_section(backend: StudioBackend) -> None:
    """Enrichment queues: progress, backlog, failures; pause and resume."""
    ui.label("Enrichissement").classes("h3")

    @ui.refreshable
    def queues() -> None:
        status = _load("Impossible de lire les files d'enrichissement", backend.enrichment_status)
        if status is None:
            return
        if not status:
            ui.label("Aucune file d'enrichissement.").classes("body").mark("enrichment-empty")
            return
        for queue in status:
            with ui.row().classes("items-center gap-4").mark("enrichment-queue"):
                ui.label(f"{queue.index_id} · {queue.kind}").classes("body")
                ui.label(
                    f"{theme.fr_count(queue.depth)} en attente · "
                    f"{theme.fr_count(queue.failed)} en échec · "
                    f"{theme.fr_count(queue.total)} au total"
                ).classes("body-sm")
                ui.linear_progress(value=queue.progress, show_value=False).classes("w-32")
                ui.label("En pause" if queue.paused else "Active").classes("caption")

                async def toggle(q: Any = queue) -> None:
                    try:
                        await run.io_bound(
                            backend.set_enrichment_paused, q.index_id, q.kind, not q.paused
                        )
                    except Exception as exc:
                        logger.warning("Search Studio: enrichment toggle failed", exc_info=True)
                        ui.notify(f"Action impossible : {exc}", type="warning")
                    queues.refresh()

                theme.secondary_button(
                    "Reprendre" if queue.paused else "Mettre en pause", on_click=toggle
                ).mark("enrichment-toggle")
            for error in queue.errors:
                ui.label(error).classes("caption text-negative").mark("enrichment-error")

    queues()
    theme.secondary_button("Actualiser", on_click=queues.refresh).mark("enrichment-refresh")


def _backup_section(backend: StudioBackend) -> None:
    """Backups of one index: list, back up now, verify one."""
    ui.label("Sauvegardes").classes("h3")
    summaries = _load("Impossible de lire les index", backend.indexes)
    if summaries is None:
        return
    names = [s.name for s in summaries]
    if not names:
        ui.label("Aucun index à sauvegarder.").classes("body").mark("backup-empty")
        return

    @ui.refreshable
    def listing(name: str) -> None:
        manifests = _load("Impossible de lire les sauvegardes", lambda: backend.backups(name))
        if manifests is None:
            return
        if not manifests:
            ui.label("Aucune sauvegarde pour cet index.").classes("body").mark("backup-none")
            return
        columns = [
            {"name": "id", "label": "Sauvegarde", "field": "id", "align": "left"},
            {"name": "created", "label": "Date", "field": "created", "align": "left"},
            {"name": "generation", "label": "Génération", "field": "generation", "align": "right"},
            {"name": "files", "label": "Fichiers", "field": "files", "align": "right"},
            {"name": "signed", "label": "Signée", "field": "signed", "align": "left"},
        ]
        rows = [
            {
                "id": m.backup_id,
                "created": m.created_at,
                "generation": m.generation,
                "files": len(m.files),
                "signed": _yes(m.signed),
            }
            for m in reversed(manifests)
        ]
        ui.table(columns=columns, rows=rows, row_key="id").props("flat dense").classes(
            "w-full"
        ).mark("backup-list")
        with ui.row().classes("items-end gap-4"):
            choice = ui.select(
                [m.backup_id for m in reversed(manifests)],
                value=manifests[-1].backup_id,
                label="Sauvegarde à vérifier",
            ).mark("backup-choice")

            async def check() -> None:
                try:
                    await run.io_bound(backend.verify_backup, name, choice.value)
                except Exception as exc:
                    logger.warning("Search Studio: backup check failed", exc_info=True)
                    ui.notify(f"Sauvegarde invalide : {exc}", type="negative")
                    return
                ui.notify(f"Sauvegarde {choice.value} intacte.", type="positive")

            theme.secondary_button("Vérifier", on_click=check).mark("backup-verify")

    with ui.row().classes("items-end gap-4"):
        picker = ui.select(
            names, value=names[0], label="Index", on_change=lambda e: listing.refresh(e.value)
        ).mark("backup-index")

        async def save() -> None:
            button.disable()
            try:
                manifest = await run.io_bound(backend.backup, picker.value)
            except Exception as exc:
                logger.warning("Search Studio: backup failed", exc_info=True)
                ui.notify(f"Sauvegarde impossible : {exc}", type="warning")
            else:
                ui.notify(f"Sauvegarde {manifest.backup_id} créée.", type="positive")
            finally:
                button.enable()
            listing.refresh(picker.value)

        button = theme.primary_button("Sauvegarder maintenant", on_click=save).mark("backup-run")
    listing(names[0])


def operations_page(backend: StudioBackend) -> None:
    """Operations: synchronization, enrichment queues and backups (no restore)."""
    with ui.column().classes("w-full p-6 gap-6"):
        ui.label("Opérations").classes("h2")
        available = _load("Impossible de lire les opérations", backend.operations)
        if available is None:
            return
        if not (available.sync or available.enrichment or available.backups):
            ui.label(
                "Aucune opération n'est activée : passez un SyncManager, un magasin "
                "d'enrichissement ou un dossier de sauvegardes au backend."
            ).classes("body").mark("operations-off")
            return
        sections = (
            (available.sync, _sync_section, "sync"),
            (available.enrichment, _enrichment_section, "enrichment"),
            (available.backups, _backup_section, "backups"),
        )
        for enabled, section, marker in sections:
            if enabled:
                with ui.card().classes("w-full gap-3").mark(marker):
                    section(backend)
