"""Search Studio pages: indexes, datasets and operations.

Every value shown comes from the :class:`~whoosh_ng_studio.backend.StudioBackend`;
pages format it, they never compute it. The search pages are in
:mod:`whoosh_ng_studio.query_page`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from nicegui import run, ui

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend, UnknownDatasetError, UnknownIndexError
from whoosh_ng_studio.components import cell, load, show_error, url, yes

__all__ = [
    "PAGE_SIZE",
    "dataset_page",
    "datasets_page",
    "home",
    "index_page",
    "operations_page",
]

logger = logging.getLogger(__name__)

#: Documents per page in the documents tab.
PAGE_SIZE = 20
#: French names of the field kinds.
_KINDS = {"text": "texte", "numeric": "numérique", "vector": "vecteur", "date": "date"}


def home(backend: StudioBackend) -> None:
    """Home page: one card per index, linking to its explorer."""
    with theme.page():
        theme.page_head("Index")
        summaries = load("Impossible de lire les index", backend.indexes)
        if summaries is None:
            return
        if not summaries:
            if backend.workspace is not None:
                theme.empty("Aucun index. Créez un dataset pour commencer.").mark("empty")
                theme.primary_button(
                    "Nouveau dataset", on_click=lambda: ui.navigate.to("/datasets/new")
                ).mark("new-dataset")
                return
            theme.empty(
                "Aucun index. Lancez « whoosh-ng-studio DOSSIER » avec un dossier d'index."
            ).mark("empty")
            return
        with ui.element("div").classes("wng-tiles"):
            for summary in summaries:
                with (
                    ui.link(target=url("index", summary.name)).classes("wng-tile"),
                    ui.card().mark(f"index-{summary.name}"),
                ):
                    ui.label(summary.name).classes("h4")
                    ui.label(f"{theme.fr_count(summary.doc_count)} documents").classes("body-sm")
                    ui.label(", ".join(summary.fields)).classes("caption text-muted wng-clip")


def _schema_tab(backend: StudioBackend, name: str) -> None:
    fields = load("Impossible de lire le schéma", lambda: backend.schema(name))
    if fields is None:
        return
    rows = [
        {
            "name": f.name,
            "type": f.type if f.dimension is None else f"{f.type} ({f.dimension})",
            "kind": _KINDS.get(f.kind, f.kind),
            "traits": ", ".join(
                label
                for label, on in (
                    ("indexé", f.indexed),
                    ("stocké", f.stored),
                    ("unique", f.unique),
                    ("triable", f.sortable),
                    ("pondéré", f.scorable),
                )
                if on
            ),
            "analyzer": f.analyzer or "",
        }
        for f in fields
    ]
    theme.table(
        [
            ("name", "Champ"),
            ("type", "Type"),
            ("kind", "Nature"),
            ("traits", "Propriétés"),
            ("analyzer", "Analyseur"),
        ],
        rows,
        "name",
    ).mark("schema")


def _stats_tab(backend: StudioBackend, name: str) -> None:
    # Frequent terms are read on demand (see _top_terms): they scan the term
    # dictionary of each field.
    stats = load("Impossible de lire les statistiques", lambda: backend.stats(name, top_terms=0))
    if stats is None:
        return
    with ui.row().classes("gap-12 pb-4"):
        for label, value in [
            ("Documents", stats.doc_count),
            ("Supprimés non fusionnés", stats.deleted_count),
            ("Segments", stats.segment_count),
        ]:
            with ui.column().classes("gap-0"):
                ui.label(label).classes("caption text-muted")
                ui.label(theme.fr_count(value)).classes("h4")
    if not stats.fields:
        theme.empty("Aucun champ texte indexé.")
        return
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
    theme.table(
        [
            ("name", "Champ"),
            ("distinct", "Termes distincts", "right"),
            ("total", "Termes au total", "right"),
            ("average", "Longueur moyenne", "right"),
        ],
        rows,
        "name",
    ).mark("stats")
    _top_terms(backend, name, [f.name for f in stats.fields])


def _top_terms(backend: StudioBackend, name: str, fields: list[str]) -> None:
    """One "Calculer" button per field whose frequent terms mean something.

    Identifiers and unique keys are left out: each value is in one document.
    """
    infos = load("Impossible de lire le schéma", lambda: backend.schema(name)) or []
    keys = {f.name for f in infos if f.type == "ID" or f.unique}
    fields = [f for f in fields if f not in keys]
    if not fields:
        return
    ui.label("Termes les plus fréquents").classes("label pt-6 pb-2")
    with ui.element("div").classes("wng-kv items-center"):
        for field in fields:
            ui.label(field)
            holder = ui.row().classes("items-center").mark(f"top-{field}")
            with holder:
                ui.button(
                    "Calculer",
                    on_click=lambda _, f=field, h=holder: _show_top_terms(backend, name, f, h),
                ).props("flat dense no-caps color=secondary").mark(f"top-button-{field}")


def _show_top_terms(backend: StudioBackend, name: str, field: str, holder: ui.row) -> None:
    holder.clear()
    with holder:
        terms = load("Impossible de lire les termes", lambda: backend.top_terms(name, field))
        if terms is not None:
            text = ", ".join(f"{term} ({weight:g})" for term, weight in terms)
            ui.label(text or "Aucun terme.").classes("body-sm")


def _documents_tab(backend: StudioBackend, name: str) -> None:
    state = {"offset": 0}

    @ui.refreshable
    def view() -> None:
        page = load(
            "Impossible de lire les documents",
            lambda: backend.browse(name, offset=state["offset"], limit=PAGE_SIZE),
        )
        if page is None:
            return
        if not page.documents:
            theme.empty("Aucun document.").mark("no-documents")
            return
        keys = sorted({key for _docnum, fields in page.documents for key in fields})
        rows = [
            {"_docnum": docnum, **{k: cell(v) for k, v in fields.items()}}
            for docnum, fields in page.documents
        ]
        theme.table([("_docnum", "N°"), *((k, k) for k in keys)], rows, "_docnum").mark("documents")
        first, last = page.offset + 1, page.offset + len(page.documents)
        with ui.row().classes("items-center gap-3 pt-3"):
            theme.secondary_button("Précédent", on_click=lambda: move(-PAGE_SIZE)).props(
                "disable" if page.offset == 0 else ""
            ).mark("previous")
            ui.label(
                f"{theme.fr_count(first)}–{theme.fr_count(last)} sur {theme.fr_count(page.total)}"
            ).classes("body-sm").mark("range")
            theme.secondary_button("Suivant", on_click=lambda: move(PAGE_SIZE)).props(
                "disable" if last >= page.total else ""
            ).mark("next")

    def move(step: int) -> None:
        state["offset"] = max(0, state["offset"] + step)
        view.refresh()

    view()


def index_page(backend: StudioBackend, name: str) -> None:
    """Explorer of one index: schema, statistics and documents tabs."""
    with theme.page():
        actions = theme.page_head(name, back=("Tous les index", "/"))
        try:
            backend.schema(name)
        except UnknownIndexError:
            theme.empty(f"Aucun index ne s'appelle « {name} ».").mark("not-found")
            return
        except Exception as exc:
            show_error("Impossible de lire l'index", exc)
            return
        with actions:
            theme.primary_button(
                "Interroger cet index", on_click=lambda: ui.navigate.to(url("query", name))
            ).mark("query-link")
        with ui.column().classes("w-full gap-2"):
            with ui.tabs().props("align=left no-caps") as tabs:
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
    """Dataset definitions: one card each, with its problems."""
    with theme.page():
        actions = theme.page_head("Datasets")
        creates = backend.workspace is not None
        if creates:
            with actions:
                theme.primary_button(
                    "Nouveau dataset", on_click=lambda: ui.navigate.to("/datasets/new")
                ).mark("new-dataset")
        datasets = load("Impossible de lire les datasets", backend.datasets)
        if datasets is None:
            return
        if not datasets:
            theme.empty(
                "Aucun dataset. Créez-en un pour commencer."
                if creates
                else "Aucun dataset. Lancez « whoosh-ng-studio --workspace DOSSIER » pour en "
                "créer, ou « --datasets DOSSIER » avec le dossier d'un FileDatasetStore."
            ).mark("empty")
            return
        with ui.element("div").classes("wng-tiles"):
            for dataset in datasets:
                issues = load(
                    "Impossible de vérifier le dataset",
                    lambda d=dataset: backend.dataset_issues(d.name),
                )
                with (
                    ui.link(target=url("dataset", dataset.name)).classes("wng-tile"),
                    ui.card().mark(f"dataset-{dataset.name}"),
                ):
                    with ui.row().classes("items-center justify-between w-full no-wrap"):
                        ui.label(dataset.name).classes("h4 min-w-0 break-all")
                        if issues:
                            ui.label(f"{len(issues)} problème(s)").classes("body-sm text-warning")
                        elif issues is not None:
                            ui.label("Valide").classes("body-sm text-positive")
                    ui.label(dataset.source_ref.connector).classes("code-sm")
                    ui.label(
                        f"{len(dataset.mapping.fields)} champs, id : {dataset.id_field}, "
                        f"version {dataset.version}"
                    ).classes("caption text-muted")


async def _delete(backend: StudioBackend, name: str) -> None:
    """Delete dataset ``name`` once the user confirmed it."""
    documents = next((s.doc_count for s in backend.indexes() if s.name == name), 0)
    path = backend.dataset(name).source_ref.options.get("path")
    uploaded = bool(path) and backend.workspace.uploaded(Path(path))  # type: ignore[union-attr]
    with ui.dialog() as dialog, ui.card().classes("gap-4 max-w-md").mark("confirm-delete"):
        ui.label(f"Supprimer « {name} » ?").classes("h4")
        count = f"{theme.fr_count(documents)} document{'s' if documents > 1 else ''}"
        ui.label(
            f"Sa définition, son index ({count}) et son historique seront effacés"
            + (", ainsi que le fichier déposé." if uploaded else ". Vos données d'origine restent.")
            + (" Les sauvegardes de l'index sont gardées." if backend.operations().backups else "")
            + " Cette action est définitive."
        ).classes("body-sm")
        with ui.row().classes("w-full justify-end gap-3"):
            theme.secondary_button("Annuler", on_click=lambda: dialog.submit(False)).mark("cancel")
            theme.danger_button("Supprimer", on_click=lambda: dialog.submit(True)).mark("confirm")
    confirmed = await dialog
    dialog.delete()
    if not confirmed:
        return
    try:
        await run.io_bound(backend.delete_dataset, name)
    except Exception as exc:
        logger.warning("Search Studio: dataset deletion failed", exc_info=True)
        ui.notify(f"Suppression impossible : {exc}", type="negative")
        return
    ui.notify(f"« {name} » est supprimé.", type="positive")
    ui.navigate.to("/datasets")


def dataset_page(backend: StudioBackend, name: str) -> None:
    """One dataset: source, problems and field mapping."""
    with theme.page():
        actions = theme.page_head(name, back=("Tous les datasets", "/datasets"))
        try:
            dataset = backend.dataset(name)
            issues = backend.dataset_issues(name)
        except UnknownDatasetError:
            theme.empty(f"Aucun dataset ne s'appelle « {name} ».").mark("not-found")
            return
        except Exception as exc:
            show_error("Impossible de lire le dataset", exc)
            return
        if backend.can_change(name):
            with actions:
                theme.secondary_button("Supprimer", on_click=lambda: _delete(backend, name)).mark(
                    "delete"
                )
                theme.primary_button(
                    "Modifier", on_click=lambda: ui.navigate.to(f"{url('dataset', name)}/edit")
                ).mark("edit")
        if issues:
            with ui.column().classes("gap-1").mark("issues"):
                for issue in issues:
                    ui.label(f"{issue.code} : {issue.message}").classes("body text-warning")
        else:
            ui.label("Aucun problème : le dataset peut être indexé.").classes(
                "body-sm text-positive"
            ).mark("no-issues")
        with theme.section("Source"):
            ui.label(f"Connecteur : {dataset.source_ref.connector}").classes("body-sm")
            if dataset.source_ref.options:
                # Options hold secret references (env:, keyring:), never secret values.
                theme.code_block(json.dumps(dataset.source_ref.options, indent=2), "json")
            ui.label(
                f"Version {dataset.version}, créé le {theme.fr_datetime(dataset.created) or '–'}, "
                f"modifié le {theme.fr_datetime(dataset.updated) or '–'}"
            ).classes("caption text-muted")
        with theme.section("Champs"):
            rows = [
                {
                    "source": m.source,
                    "target": m.target,
                    "role": m.role,
                    "convert": m.convert or "",
                    "stored": yes(m.stored),
                    "required": yes(m.required),
                    "analyzer": " : ".join(filter(None, (m.analyzer, m.component))),
                }
                for m in dataset.mapping.fields
            ]
            theme.table(
                [
                    ("source", "Colonne source"),
                    ("target", "Champ"),
                    ("role", "Rôle"),
                    ("convert", "Conversion"),
                    ("stored", "Stocké"),
                    ("required", "Obligatoire"),
                    ("analyzer", "Analyseur"),
                ],
                rows,
                "target",
            ).mark("mapping")


_RUN_STATUS = {
    "running": "En cours",
    "succeeded": "Réussie",
    "partial": "Partielle",
    "failed": "Échec",
}
_RUN_MODES = {"incremental": "Incrémentale", "full": "Complète"}


def _sync_section(backend: StudioBackend) -> None:
    """Datasets: run a synchronization, read the history of the runs."""
    datasets = load("Impossible de lire les datasets", backend.datasets)
    if datasets is None:
        return
    if not datasets:
        theme.empty("Aucun dataset à synchroniser.").mark("sync-empty")
        return
    names = [d.name for d in datasets]

    @ui.refreshable
    def history(name: str) -> None:
        runs = load("Impossible de lire l'historique", lambda: backend.sync_history(name))
        if runs is None:
            return
        if not runs:
            theme.empty("Aucune synchronisation pour ce dataset.").mark("sync-none")
            return
        rows = [
            {
                **r.counters.to_dict(),
                "id": r.run_id,
                "started": theme.fr_datetime(r.started),
                "finished": theme.fr_datetime(r.finished),
                "mode": _RUN_MODES.get(str(r.mode), str(r.mode)),
                "trigger": str(r.trigger),
                "status": _RUN_STATUS.get(str(r.status), str(r.status)),
            }
            for r in runs
        ]
        theme.table(
            [
                ("started", "Début"),
                ("finished", "Fin"),
                ("status", "Statut"),
                ("mode", "Mode"),
                ("trigger", "Déclencheur"),
                ("read", "Lus", "right"),
                ("created", "Créés", "right"),
                ("updated", "Mis à jour", "right"),
                ("deleted", "Supprimés", "right"),
                ("errors", "Erreurs", "right"),
                ("unreadable", "Valeurs illisibles", "right"),
            ],
            rows,
            "id",
        ).mark("sync-history")
        for message in [m for r in runs[:1] for m in r.error_samples]:
            ui.label(message).classes("caption text-negative").mark("sync-error")

    with ui.element("div").classes("wng-bar pb-4"):
        picker = (
            theme.select(
                names, "Dataset", value=names[0], on_change=lambda e: history.refresh(e.value)
            )
            .classes("min-w-48")
            .mark("sync-dataset")
        )
        mode = theme.segmented(_RUN_MODES, "incremental").mark("sync-mode")

        async def start() -> None:
            button.props("loading")
            try:
                await run.io_bound(backend.sync, picker.value, mode.value)
            except Exception as exc:
                logger.warning("Search Studio: sync failed", exc_info=True)
                ui.notify(f"Synchronisation impossible : {exc}", type="warning")
            finally:
                button.props(remove="loading")
            history.refresh(picker.value)

        button = theme.primary_button("Synchroniser", on_click=start).mark("sync-run")
    history(names[0])


def _enrichment_section(backend: StudioBackend) -> None:
    """Enrichment queues: progress, backlog, failures; pause and resume."""

    @ui.refreshable
    def queues() -> None:
        status = load("Impossible de lire les files d'enrichissement", backend.enrichment_status)
        if status is None:
            return
        if not status:
            theme.empty("Aucune file d'enrichissement.").mark("enrichment-empty")
            return
        for queue in status:
            with (
                ui.column().classes("wng-strategy w-full").mark("enrichment-queue"),
                ui.row().classes("items-center justify-between w-full"),
            ):
                with ui.column().classes("gap-1 grow"):
                    state = "en pause" if queue.paused else "active"
                    ui.label(f"{queue.index_id}, {queue.kind} ({state})").classes("label")
                    ui.linear_progress(value=queue.progress, show_value=False).classes("max-w-md")
                    ui.label(
                        f"{theme.fr_count(queue.depth)} en attente, "
                        f"{theme.fr_count(queue.failed)} en échec, "
                        f"{theme.fr_count(queue.total)} au total"
                    ).classes("caption text-muted")
                    for error in queue.errors:
                        ui.label(error).classes("caption text-negative").mark("enrichment-error")

                async def toggle(q: Any = queue) -> None:
                    try:
                        await run.io_bound(
                            backend.set_enrichment_paused, q.index_id, q.kind, not q.paused
                        )
                    except Exception as exc:
                        logger.warning("Search Studio: enrichment toggle failed", exc_info=True)
                        ui.notify(f"Action impossible : {exc}", type="warning")
                    queues.refresh()

                # lambda: a click must not pass its event as ``q``.
                theme.secondary_button(
                    "Reprendre" if queue.paused else "Mettre en pause",
                    on_click=lambda _, t=toggle: t(),
                ).mark("enrichment-toggle")

    with ui.element("div").classes("wng-bar pb-4"):
        theme.secondary_button("Actualiser", on_click=queues.refresh).mark("enrichment-refresh")
    with ui.column().classes("w-full gap-3"):
        queues()


def _backup_section(backend: StudioBackend) -> None:
    """Backups of one index: list, back up now, verify one."""
    summaries = load("Impossible de lire les index", backend.indexes)
    if summaries is None:
        return
    names = [s.name for s in summaries]
    if not names:
        theme.empty("Aucun index à sauvegarder.").mark("backup-empty")
        return

    async def check(name: str, backup_id: str, button: ui.button) -> None:
        button.props("loading")
        try:
            await run.io_bound(backend.verify_backup, name, backup_id)
        except Exception as exc:
            logger.warning("Search Studio: backup check failed", exc_info=True)
            ui.notify(f"Sauvegarde invalide : {exc}", type="negative")
        else:
            ui.notify(f"Sauvegarde {backup_id} intacte.", type="positive")
        finally:
            button.props(remove="loading")

    @ui.refreshable
    def listing(name: str) -> None:
        manifests = load("Impossible de lire les sauvegardes", lambda: backend.backups(name))
        if manifests is None:
            return
        if not manifests:
            theme.empty("Aucune sauvegarde pour cet index.").mark("backup-none")
            return
        with ui.column().classes("w-full gap-2").mark("backup-list"):
            for m in reversed(manifests):
                with (
                    ui.column().classes("wng-strategy w-full"),
                    ui.row().classes("items-center justify-between w-full"),
                ):
                    with ui.column().classes("gap-1 min-w-0"):
                        ui.label(theme.fr_datetime(m.created_at)).classes("label")
                        signed = ", signée" if m.signed else ""
                        ui.label(
                            f"Génération {m.generation}, {len(m.files)} fichiers{signed}"
                        ).classes("caption text-muted")
                        ui.label(m.backup_id).classes("code-sm text-muted break-all")
                    button = theme.secondary_button("Vérifier").mark("backup-verify")
                    button.on_click(lambda _, i=m.backup_id, b=button: check(name, i, b))

    with ui.element("div").classes("wng-bar pb-4"):
        picker = (
            theme.select(
                names, "Index", value=names[0], on_change=lambda e: listing.refresh(e.value)
            )
            .classes("min-w-48")
            .mark("backup-index")
        )

        async def save() -> None:
            button.props("loading")
            try:
                manifest = await run.io_bound(backend.backup, picker.value)
            except Exception as exc:
                logger.warning("Search Studio: backup failed", exc_info=True)
                ui.notify(f"Sauvegarde impossible : {exc}", type="warning")
            else:
                ui.notify(f"Sauvegarde {manifest.backup_id} créée.", type="positive")
            finally:
                button.props(remove="loading")
            listing.refresh(picker.value)

        button = theme.primary_button("Sauvegarder maintenant", on_click=save).mark("backup-run")
    listing(names[0])


def operations_page(backend: StudioBackend) -> None:
    """Operations, one tab each: synchronization, enrichment, backups (no restore)."""
    with theme.page():
        theme.page_head("Opérations")
        available = load("Impossible de lire les opérations", backend.operations)
        if available is None:
            return
        sections = [
            (marker, label, section)
            for enabled, marker, label, section in (
                (available.sync, "sync", "Synchronisation", _sync_section),
                (available.enrichment, "enrichment", "Enrichissement", _enrichment_section),
                (available.backups, "backups", "Sauvegardes", _backup_section),
            )
            if enabled
        ]
        if not sections:
            theme.empty(
                "Aucune opération n'est activée : passez un SyncManager, un magasin "
                "d'enrichissement ou un dossier de sauvegardes au backend."
            ).mark("operations-off")
            return
        with ui.column().classes("w-full gap-2"):
            with ui.tabs().props("align=left no-caps") as tabs:
                for marker, label, _ in sections:
                    ui.tab(marker, label=label)
            with ui.tab_panels(tabs, value=sections[0][0]).classes("w-full"):
                for marker, _, section in sections:
                    with ui.tab_panel(marker).mark(marker):
                        section(backend)
