"""Search Studio pages: index list and index explorer (schema, statistics, documents).

Every value shown comes from the :class:`~whoosh_ng_studio.backend.StudioBackend`;
pages format it, they never compute it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from nicegui import ui

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend, UnknownDatasetError, UnknownIndexError

__all__ = ["PAGE_SIZE", "dataset_page", "datasets_page", "home", "index_page"]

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
    stats = _load("Impossible de lire les statistiques", lambda: backend.stats(name))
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
            ("top", "Termes les plus fréquents"),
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
            "top": ", ".join(f"{term} ({weight:g})" for term, weight in f.top_terms),
        }
        for f in stats.fields
    ]
    ui.table(columns=columns, rows=rows, row_key="name").props("flat dense").classes("w-full").mark(
        "stats"
    )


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
        ui.label(name).classes("h2")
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
