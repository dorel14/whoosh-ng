"""Search Studio pages of the codes of the company: list, creation, change."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.code_form import CodeForm, describe
from whoosh_ng_studio.components import url

__all__ = ["code_page", "codes_page", "new_code_page"]

_BACK = ("Tous les codes", "/codes")


def _off() -> None:
    theme.empty(
        "La description de codes est désactivée. Lancez « whoosh-ng-studio --workspace DOSSIER » : "
        "Studio y rangera vos codes."
    ).mark("codes-off")


def codes_page(backend: StudioBackend) -> None:
    """List the codes described in this workspace."""
    with theme.page():
        actions = theme.page_head(
            "Codes métier",
            "Références, emplacements, numéros de lot : décrivez-les une fois, "
            "Studio les reconnaît dans vos données.",
        )
        if backend.workspace is None:
            _off()
            return
        with actions:
            theme.primary_button(
                "Décrire un code", on_click=lambda: ui.navigate.to("/codes/new")
            ).mark("new-code")
        codes = backend.workspace.codes.list()
        if not codes:
            theme.empty("Aucun code. Décrivez-en un à partir de quelques exemples.").mark("empty")
            return
        with ui.element("div").classes("wng-tiles"):
            for code in codes:
                with (
                    ui.link(target=url("code", code["name"])).classes("wng-tile"),
                    ui.card().mark(f"code-{code['name']}"),
                ):
                    ui.label(code.get("label") or code["name"]).classes("h4 min-w-0 break-all")
                    ui.label(describe(code)).classes("body-sm")
                    users = backend.workspace.code_users(code["name"])
                    ui.label(
                        f"Utilisé par {', '.join(users)}" if users else "Pas encore utilisé"
                    ).classes("caption text-muted")


def new_code_page(backend: StudioBackend) -> None:
    """Describe a new code."""
    with theme.page():
        theme.page_head("Décrire un code", back=_BACK)
        if backend.workspace is None:
            _off()
            return
        CodeForm(backend.workspace.codes, on_saved=lambda _: ui.navigate.to("/codes"))


def code_page(backend: StudioBackend, name: str) -> None:
    """Change or delete the code ``name``."""
    with theme.page():
        code = backend.workspace.codes.get(name) if backend.workspace is not None else None
        title = (code.get("label") or name) if code else name
        actions = theme.page_head(title, back=_BACK)
        if code is None or backend.workspace is None:
            theme.empty(f"Aucun code « {name} » dans ce Studio.").mark("empty")
            return
        users = backend.workspace.code_users(name)
        if users:
            ui.label(
                f"Utilisé par {', '.join(users)}. Un changement s'appliquera à "
                "ces datasets quand vous les modifierez et réindexerez."
            ).classes("body-sm text-muted").mark("code-users")
        else:
            with actions:
                theme.secondary_button(
                    "Supprimer", on_click=lambda: _delete(backend.workspace, name, title)
                ).mark("code-delete")
        CodeForm(
            backend.workspace.codes,
            definition=code,
            on_saved=lambda _: ui.navigate.to("/codes"),
        )


async def _delete(workspace: Any, name: str, title: str) -> None:
    """Delete a code that no dataset uses, once the user confirmed it."""
    with ui.dialog() as dialog, ui.card().classes("gap-4 max-w-md"):
        ui.label(f"Supprimer « {title} » ?").classes("h4")
        ui.label("Sa description sera effacée. Vos données ne changent pas.").classes("body-sm")
        with ui.row().classes("gap-3"):
            theme.danger_button("Supprimer", on_click=lambda: dialog.submit(True)).mark(
                "confirm-code-delete"
            )
            theme.secondary_button("Annuler", on_click=dialog.close)
    if await dialog:
        workspace.codes.delete(name)
        ui.navigate.to("/codes")
