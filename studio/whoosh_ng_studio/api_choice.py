"""The part of the creation page that reads a web API.

The first response is enough to see where the documents are, and sometimes how
to ask for the next page. What it does not say, the user chooses: no answer is
guessed silently, since a wrong pagination would index only a part of the data.
"""

from __future__ import annotations

from typing import Any

from nicegui import run, ui

from whoosh_modern.data_sources.rest import RESTProbe
from whoosh_modern.datasets.propose import SAMPLE_ROWS
from whoosh_ng_studio import theme

__all__ = ["ApiChoice"]

_PAGINATIONS = {
    "": "Aucune : tout est là",
    "page": "Numéro de page",
    "offset": "Décalage",
    "cursor": "Curseur",
    "next": "Lien vers la suite",
}
#: Names to fill in for each pagination: option, label, usual value.
_NAMES = {
    "page": (("page_param", "Paramètre de page", "page"), ("size_param", "de taille", "size")),
    "offset": (
        ("offset_param", "Paramètre de décalage", "offset"),
        ("limit_param", "de taille", "limit"),
    ),
    "cursor": (
        ("cursor_param", "Paramètre du curseur", "cursor"),
        ("cursor_path", "Curseur suivant", "next_cursor"),
    ),
}


class ApiChoice:
    """Choose an API, a path, then where the documents are and how to read them all.

    Args:
        form: The creation form, which shows the fields once the API is read.
    """

    def __init__(self, form: Any) -> None:
        self.form = form
        self.options: dict[str, Any] = {}
        names = list(form.workspace.apis)
        ui.label(
            "Le chemin d'une liste de documents JSON, lue page par page sans rien y modifier."
        ).classes("body-sm text-muted")
        with ui.element("div").classes("wng-bar"):
            self.api = theme.select(names, "API", value=names[0]).classes("min-w-48").mark("api")
            self.path = theme.search_field("produits?actif=1").classes("wng-bar__query")
            self.path.mark("api-path").props["aria-label"] = "Chemin dans l'API"
            self.path.on("keydown.enter", self.look)
            theme.secondary_button("Lire", on_click=self.look).mark("read-api")
        self.base = ui.label().classes("caption text-muted")
        self.api.on_value_change(self._show_base)
        self._show_base()

    def _show_base(self) -> None:
        self.base.set_text(f"Sous {self.form.workspace.apis[self.api.value]['url']}")

    def _ref(self) -> Any:
        return self.form.workspace.api_ref(self.api.value, self.path.value or "", **self.options)

    async def look(self) -> None:
        """Read the first response, propose the settings and read the documents."""
        self.options = {}
        self.form.settings.clear()
        self.form._busy()
        try:
            ref = self._ref()
            probe = await run.io_bound(self.form.workspace.probe, ref)
        except Exception as exc:  # refused path, server, key, or answer
            self.form._fail("Lecture impossible", exc)
            return
        self.form.label = (self.path.value or self.api.value).strip("/")
        self.options = {"pagination": probe.pagination, "page_size": 100}
        if probe.lists:
            self.options["document_path"] = probe.lists[0][0] or None
        with self.form.settings:
            self._settings(probe)
        await self.read()

    async def read(self) -> None:
        """Read the documents with the chosen settings."""
        await self.form._show(self._ref, None)
        self._check_total()

    def _settings(self, probe: RESTProbe) -> None:
        if len(probe.lists) > 1:
            lists = {path: f"{path or 'la réponse'} ({count})" for path, count in probe.lists}
            self._choice("document_path", lists, "Liste de documents", probe.lists[0][0])
        kind = theme.select(_PAGINATIONS, "Pagination", value=probe.pagination or "")
        kind.classes("min-w-48").mark("api-pagination")
        names = ui.element("div").classes("contents")

        async def changed() -> None:
            for group in _NAMES.values():
                for option, _, _ in group:
                    self.options.pop(option, None)
            self.options["pagination"] = kind.value or None
            names.clear()
            with names:
                for option, label, usual in _NAMES.get(kind.value, ()):
                    self._name(option, label, usual)
                if kind.value in ("page", "offset"):
                    self._name("page_size", "Taille", "100")
            await self.read()

        kind.on_value_change(changed)
        with self.form.settings:
            self.more = ui.label().classes("body-sm w-full").mark("api-more")
        self.total, self.lengths = probe.total, dict(probe.lists)

    def _check_total(self) -> None:
        """Say when the read seems to hold only a part of the documents."""
        paged = bool(self.options.get("pagination"))
        if paged:  # what was not read, past the sample, is found when indexing
            found = len(self.form.source.rows) if self.form.source is not None else 0
            partial = self.total is not None and found < min(self.total, SAMPLE_ROWS)
        else:
            found = self.lengths.get(self.options.get("document_path") or "", 0)
            partial = self.total is not None and found < self.total
        count = theme.fr_count(found)
        text = ""
        if partial:
            text = (
                f"L'API annonce {theme.fr_count(self.total)} documents, et {count} seulement sont "
                "lus. "
            ) + (
                "Vérifiez les noms des paramètres dans la documentation de l'API."
                if paged
                else "Choisissez la pagination pour lire les autres."
            )
        elif not paged and self.total is None:
            text = (
                f"Cette réponse contient {count} documents. S'il y en a d'autres, choisissez la "
                "pagination."
            )
        self.more.set_text(text)
        self.more.set_visibility(bool(text))
        self.more.classes(
            add="text-warning" if partial else "text-muted",
            remove="text-muted" if partial else "text-warning",
        )

    def _choice(self, option: str, choices: dict[str, str], label: str, value: str) -> None:
        widget = theme.select(choices, label, value=value).classes("min-w-48")

        async def changed() -> None:
            self.options[option] = widget.value or None
            await self.read()

        widget.on_value_change(changed)
        widget.mark(f"api-{option}")

    def _name(self, option: str, label: str, usual: str) -> None:
        box = ui.input(label, value=usual).props("outlined dense stack-label").classes("w-40")
        current = usual

        async def changed() -> None:
            nonlocal current
            text = (box.value or "").strip() or usual
            if text == current:
                return
            if option == "page_size":
                if not text.isdigit() or not 1 <= int(text) <= 10_000:
                    return
                self.options[option] = int(text)
            else:
                self.options[option] = text
            current = text
            await self.read()

        box.on("blur", changed)
        box.on("keydown.enter", changed)
        box.mark(f"api-{option}")
