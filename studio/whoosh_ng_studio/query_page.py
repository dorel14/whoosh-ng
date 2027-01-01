"""Search Studio search pages: Query Studio (``/query``) and comparison (``/compare``).

Query Studio is laid out for one glance per question: a single search bar,
rarely used settings folded under "Options", the facets, a short result table
and, next to it, the sheet of the picked result with everything else.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from nicegui import app, run, ui

from whoosh_modern.searching.parsing import QueryTooCostlyError
from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.components import (
    GROUPS,
    METHODS,
    MODES,
    SCORE_LABELS,
    cell,
    index_select,
    load,
    pick_index,
    preset,
    score,
    show_error,
    strategy,
    strategy_request,
    url,
    weight_slider,
)
from whoosh_ng_studio.query import (
    Capabilities,
    QueryHit,
    QueryRequest,
    QueryResults,
    Scenario,
    naming_fields,
)
from whoosh_ng_studio.summary import label_order, matched_label, summarize

__all__ = ["compare_page", "default_fields", "query_page"]

#: Stored fields shown in the table until the user picks others.
DEFAULT_FIELDS = 3
#: A field whose values are longer than this (on average) starts hidden.
SHORT_TEXT = 48
#: Facet values shown before "Afficher plus".
_FACET_SHOWN = 5
#: Searches remembered per index while the browser tab stays open.
_RECENT = 5
#: Language codes with a name; another code is shown as it is.
_LANGUAGES = {
    "ar": "Arabe",
    "de": "Allemand",
    "en": "Anglais",
    "es": "Espagnol",
    "fr": "Français",
    "it": "Italien",
    "nl": "Néerlandais",
    "pl": "Polonais",
    "pt": "Portugais",
    "sv": "Suédois",
}


def default_fields(hits: list[QueryHit]) -> list[str]:
    """Return the stored fields worth a column: the title first, then short values.

    Left out, but in the sheet of the result: the field that repeats the
    document id, long texts, and a value every hit of the page shares.
    """
    values: dict[str, list[str]] = {}
    for hit in hits:
        for name, value in hit.fields.items():
            values.setdefault(name, []).append(str(value))
    ids = {hit.doc_id for hit in hits}
    titles = naming_fields(values)
    others = [
        name
        for name in sorted(values)
        if name not in titles
        and not ids.issuperset(values[name])
        and (len(hits) == 1 or len(values[name]) < len(hits) or len(set(values[name])) > 1)
        and sum(map(len, values[name])) <= SHORT_TEXT * len(values[name])
    ]
    others.sort(key=lambda name: _rank(values[name], len(hits)))  # stable: then by name
    return (titles + others)[:DEFAULT_FIELDS]


def _rank(values: list[str], hits: int) -> tuple[bool, bool, bool]:
    """Sort key of a column: filled in most hits, then words before numbers and codes."""
    text = "".join(values)
    letters = sum(char.isalpha() for char in text)
    machine = all(value.startswith(("http", "{", "[")) for value in values)
    return machine, 2 * len(values) < hits, 2 * letters < len(text)


def _too_costly(exc: QueryTooCostlyError) -> None:
    ui.label(f"Requête trop coûteuse : {exc}").classes("body text-warning").props(
        "role=alert"
    ).mark("too-costly")


def _pager(offset: int, limit: int, shown: int, total: int | None, move: Any) -> None:
    last = offset + shown
    at_end = shown < limit or (total is not None and last >= total)
    with ui.row().classes("items-center gap-3"):
        theme.secondary_button("Précédent", on_click=lambda: move(-limit)).props(
            "disable" if offset == 0 else ""
        ).mark("previous")
        of = "" if total is None else f" sur {theme.fr_count(total)}"
        ui.label(f"{theme.fr_count(offset + 1)}–{theme.fr_count(last)}{of}").classes(
            "body-sm"
        ).mark("range")
        theme.secondary_button("Suivant", on_click=lambda: move(limit)).props(
            "disable" if at_end else ""
        ).mark("next")


class _QueryStudio:
    """State and widgets of one open Query Studio page."""

    def __init__(
        self,
        backend: StudioBackend,
        names: list[str],
        index: str,
        text: str,
        images: bool,
        scenarios: Sequence[Scenario],
        labels: Mapping[str, str],
    ) -> None:
        self.backend = backend
        self.scenarios = scenarios
        self.labels = labels
        self.images = images
        self.index = index
        self.offset = 0
        self.settings: dict[str, Any] | None = None
        self.filters: list[tuple[str, str]] = []
        self.expanded: set[str] = set()
        self.columns: set[str] | None = None  # columns picked by the user
        self.request: QueryRequest | None = None
        self.page: QueryResults | None = None
        self.picked: int | None = None  # position of the open hit in the page
        self.hits_table: ui.table | None = None
        self.panel = theme.SidePanel.current()
        self.facets = self.panel.content
        self.facets.clear()  # those of the page before
        self.recent: list[str] = app.storage.client.setdefault(f"recent-{index}", [])
        if not self._form(names, text):
            return
        self.split = ui.element("div").classes("wng-split")
        with self.split:
            self.main = ui.element("div").classes("wng-split__main")
            self.side = ui.element("div").classes("wng-split__side")
        self.side.set_visibility(False)
        with self.main:
            if self.scenarios:
                self._start()
            else:
                theme.empty("Saisissez une requête, puis Entrée.").mark("start")
        if text.strip():
            self.run()

    # -- search bar -----------------------------------------------------------------

    def _form(self, names: list[str], text: str) -> bool:
        caps = load("Impossible de lire l'index", lambda: self.backend.capabilities(self.index))
        fields = load("Impossible de lire le schéma", lambda: self.backend.schema(self.index))
        if caps is None or fields is None:
            return False
        self.scenarios = [s for s in self.scenarios if _can_run(s, caps)]
        with ui.column().classes("w-full gap-3"):
            with ui.element("div").classes("wng-bar"):
                index_select(names, self.index, self._switch)
                with ui.element("div").classes("wng-bar__query"):
                    self.box = theme.search_suggest(
                        self._propose,
                        on_search=lambda _: self.run(),
                        on_open=self._open_proposal,
                        recent=self.recent,
                        on_forget=self.recent.remove,
                        placeholder="Votre requête",
                        value=text,
                    ).mark("query-input")
                self.box.props["aria-label"] = "Votre requête"
                theme.primary_button("Rechercher", on_click=self.run).mark("run")
            with ui.element("div").classes("wng-bar"):
                self.mode = theme.segmented(MODES, "lexical").mark("mode")
                self.language = (
                    theme.select(
                        {
                            "": "Toutes les langues",
                            **{code: _LANGUAGES.get(code, code) for code in caps.languages},
                        },
                        "Langue",
                        value="",
                    )
                    .classes("min-w-44")
                    .mark("language")
                )
                if caps.languages:  # vector search covers every language
                    self.language.bind_visibility_from(
                        self.mode, "value", backward=lambda mode: mode != "vector"
                    )
                else:
                    self.language.set_visibility(False)
                toggle = (
                    ui.button("Options", icon="o_tune")
                    .props("flat no-caps color=secondary aria-expanded=false")
                    .mark("options")
                )
                if self.scenarios:
                    self._examples()
                if not caps.semantic:
                    self.mode.props("disable")
                    ui.label(
                        "Vectorielle et hybride : cet index n'a pas de vecteurs ni d'embedder."
                    ).classes("caption text-muted")
            options = ui.element("div").classes("wng-options").mark("options-panel")
            options.set_visibility(False)

            def fold() -> None:
                options.set_visibility(not options.visible)
                toggle.props(f"aria-expanded={'true' if options.visible else 'false'}")

            toggle.on_click(fold)
            with options:
                self._options(caps, fields)

            def count(*_: Any) -> None:
                changed = self._changed_options()
                toggle.set_text(f"Options ({changed})" if changed else "Options")

            for widget in (
                self.mode,
                self.fields,
                self.group,
                self.sort,
                self.reverse,
                self.method,
                self.alpha,
                self.rerank,
                self.fuzzy,
            ):
                widget.on_value_change(count)
        return True

    # -- ready-made searches --------------------------------------------------------

    def _start(self) -> None:
        """List the scenarios before the first search."""
        with ui.column().classes("w-full gap-3").mark("start"):
            ui.label("Saisissez une requête, ou partez d'un exemple.").classes("body text-muted")
            with ui.element("div").classes("wng-examples"):
                for number, scenario in enumerate(self.scenarios):
                    card = ui.element("button").classes("wng-example").mark(f"scenario-{number}")
                    card.props("type=button")
                    card.on("click", lambda _, s=scenario: self._play(s))
                    with card:
                        ui.label(scenario.name).classes("label")
                        ui.label(scenario.query).classes("body-sm")
                        ui.label(_scenario_note(scenario)).classes("caption text-muted")

    def _examples(self) -> None:
        """Keep the scenarios at hand once results replaced their list."""
        button = ui.button("Exemples", icon="o_lightbulb")
        button.props("flat no-caps color=secondary").mark("examples")
        button.set_visibility(False)
        self.examples = button
        with button, ui.menu():
            for number, scenario in enumerate(self.scenarios):
                ui.menu_item(
                    f"{scenario.name} : {scenario.query}",
                    on_click=lambda _, s=scenario: self._play(s),
                ).mark(f"example-{number}")

    def _play(self, scenario: Scenario) -> None:
        """Run ``scenario`` with its own settings: what was set before would change its results."""
        self.box.value = scenario.query
        self.mode.value = scenario.mode
        self.language.value = scenario.language or ""
        self.group.value = scenario.group
        self.fields.value = []
        self.sort.value = ""
        self.method.value = "rrf"
        self.rerank.value = False
        self.fuzzy.value = scenario.fuzzy
        self.filters.clear()
        self.run()

    def _options(self, caps: Any, fields: list[Any]) -> None:
        text_fields = self._choices(f.name for f in fields if f.kind == "text" and f.indexed)
        sortable = self._choices(f.name for f in fields if f.sortable)
        self.group = theme.segmented(GROUPS, "and").mark("group")
        self.fields = (
            theme.select(text_fields, "Champs (tous par défaut)", multiple=True)
            .classes("min-w-56")
            .mark("fields")
        )
        self.fuzzy = (
            ui.checkbox("Accepter les fautes")
            .mark("fuzzy")
            .bind_visibility_from(self.mode, "value", backward=lambda mode: mode != "vector")
        )
        with (
            ui.row()
            .classes("items-center gap-3")
            .bind_visibility_from(self.mode, "value", value="lexical")
        ):
            self.sort = (
                theme.select({"": "Pertinence", **sortable}, "Tri", value="")
                .classes("min-w-36")
                .mark("sort")
            )
            self.reverse = ui.checkbox("Décroissant").bind_visibility_from(
                self.sort, "value", backward=bool
            )
        with (
            ui.row()
            .classes("items-center gap-3")
            .bind_visibility_from(self.mode, "value", value="hybrid")
        ):
            self.method = theme.segmented(METHODS, "rrf").mark("method")
            row, self.alpha = weight_slider(0.5)
            row.bind_visibility_from(self.method, "value", value="weighted")
            self.rerank = ui.checkbox("Reranking", value=False)
            self.rerank.set_visibility(caps.rerank)

    def _choices(self, names: Iterable[str]) -> dict[str, str]:
        """Return field name -> text to show, the labelled fields first."""
        return {name: self.labels.get(name, name) for name in label_order(names, self.labels)}

    def _changed_options(self) -> int:
        """Count the settings that change the search of the current mode."""
        changed = [bool(self.fields.value), self.group.value != "and", bool(self.fuzzy.value)]
        if self.mode.value == "lexical":
            changed.append(bool(self.sort.value))
        elif self.mode.value == "hybrid":
            changed += [self.method.value != "rrf", bool(self.rerank.value)]
        else:
            return 0
        return sum(changed)

    def _switch(self, index: str) -> None:
        text = (self.box.value or "").strip()
        ui.navigate.to(url("query", index) + (f"?{urlencode({'q': text})}" if text else ""))

    # -- search -----------------------------------------------------------------------

    def run(self) -> None:
        """Start a new search from the form."""
        if self.scenarios:
            self.examples.set_visibility(True)
        self.offset = 0
        text = (self.box.value or "").strip()
        if text:
            self.recent[:] = [text, *(t for t in self.recent if t != text)][:_RECENT]
        self.settings = self._settings()
        self._search()

    def _settings(self) -> dict[str, Any]:
        """Read the form."""
        return {
            "text": self.box.value or "",
            "mode": self.mode.value,
            "fields": tuple(self.fields.value) or None,
            "group": self.group.value,
            "sort_field": self.sort.value or None,
            "sort_reverse": bool(self.reverse.value),
            "method": self.method.value,
            "alpha": float(self.alpha.value if self.alpha.value is not None else 0.5),
            "rerank": bool(self.rerank.value),
            "fuzzy": bool(self.fuzzy.value) and self.mode.value != "vector",
            "language": (self.language.value or None) if self.mode.value != "vector" else None,
        }

    async def _propose(self, text: str) -> dict[str, Any]:
        """Return the proposals for ``text``, in the shape ``search_suggest`` shows."""
        filters = () if self.mode.value == "vector" else tuple(self.filters)
        request = QueryRequest(**{**self._settings(), "text": text}, filters=filters)
        try:
            found = await run.io_bound(self.backend.suggest, self.index, request)
        except Exception:  # a half-typed query may not parse; the search itself will say so
            return {}
        results = []
        for hit in found.hits:
            named = [str(hit.fields[name]) for name in default_fields([hit])]
            title, meta = (named + [hit.doc_id, ""])[:2] if named else (hit.doc_id, "")
            results.append({"id": hit.doc_id, "title": title, "meta": meta, "query": found.text})
        return {"queries": found.queries, "results": results}

    def _open_proposal(self, result: dict[str, Any]) -> None:
        """Run the search that found ``result`` and open its sheet."""
        if self.mode.value != "lexical":
            self.mode.value = "lexical"
        self._replace_text(result["query"])
        hits = self.page.hits if self.page is not None else []
        for position, hit in enumerate(hits):
            if hit.doc_id == result["id"]:
                self.open(position)

    def _replace_text(self, text: str) -> None:
        self.box.value = text
        self.run()

    def _move(self, step: int) -> None:
        self.offset = max(0, self.offset + step)
        self._search()

    def _toggle(self, pair: tuple[str, str]) -> None:
        if pair in self.filters:
            self.filters.remove(pair)
        else:
            self.filters.append(pair)
        self.offset = 0
        self._search()

    def _clear_filters(self) -> None:
        self.filters.clear()
        self.offset = 0
        self._search()

    def _search(self) -> None:
        assert self.settings is not None
        self._close()
        self.facets.clear()
        self.main.clear()
        filters = () if self.settings["mode"] == "vector" else tuple(self.filters)
        with self.main:
            if not self.settings["text"].strip():
                theme.empty("Saisissez une requête, puis Entrée.").mark("no-query")
                return
            try:
                request = QueryRequest(**self.settings, offset=self.offset, filters=filters)
                page = self.backend.query(self.index, request)
            except QueryTooCostlyError as exc:
                _too_costly(exc)
                return
            except Exception as exc:
                show_error("La recherche a échoué", exc)
                return
            self.request, self.page = request, page
            self._summary(page, filters)
            self._hits(request, page)
        if page.facets:
            with self.facets:
                _facets(page.facets, filters, self.expanded, self._toggle, self.labels)

    def _summary(self, page: QueryResults, filters: tuple[tuple[str, str], ...]) -> None:
        with ui.row().classes("items-center gap-3 w-full"):
            if page.total is not None:
                plural = "s" if page.total > 1 else ""
                ui.label(f"{theme.fr_count(page.total)} résultat{plural}").classes("h4").mark(
                    "summary"
                )
            else:
                ui.label("Meilleurs résultats").classes("h4").mark("summary")
            ui.space()
            if any(page.facets.values()):  # narrow screens close the side panel
                ui.button("Facettes", icon="o_filter_list", on_click=self.panel.drawer.show).props(
                    "flat dense no-caps color=secondary"
                ).classes("wng-narrow").mark("open-facets")
            self.column_button = (
                ui.button("Colonnes", icon="o_view_column")
                .props("flat dense no-caps color=secondary")
                .mark("columns")
            )
            self.column_button.set_visibility(bool(page.hits))
            parsed_button = ui.button("Requête analysée", icon="o_data_object").props(
                "flat dense no-caps color=secondary"
            )
        parsed = ui.label(page.parsed).classes("code-sm text-muted break-all").mark("parsed")
        parsed.set_visibility(False)
        parsed_button.on_click(lambda: parsed.set_visibility(not parsed.visible))
        if filters:
            with ui.row().classes("items-center gap-2").mark("active-filters"):
                for name, value in filters:
                    ui.chip(
                        f"{self.labels.get(name, name)} : {value}",
                        removable=True,
                        color=None,
                        on_value_change=lambda _, pair=(name, value): self._toggle(pair),
                    ).props("dense").classes("wng-chip").mark("filter-chip")
                ui.button("Tout effacer", on_click=self._clear_filters).props(
                    "flat dense no-caps color=secondary"
                ).mark("clear-filters")

    def _hits(self, request: QueryRequest, page: QueryResults) -> None:
        if not page.hits and page.correction is not None:
            with ui.row().classes("items-center gap-2").mark("correction"):
                ui.label("Aucun résultat. Essayez avec").classes("body")
                corrected = page.correction
                ui.button(corrected, on_click=lambda: self._replace_text(corrected)).props(
                    "flat dense no-caps color=secondary"
                ).mark("use-correction")
            return
        if not page.hits:
            theme.empty(
                "Aucun résultat. Retirez un filtre, ou cochez « Accepter les fautes » ou "
                "« Au moins un terme » dans les options."
                if request.group == "and" or request.filters
                else "Aucun résultat dans cette langue."
                if request.language
                else "Aucun résultat."
            ).mark("no-hits")
            return
        score_keys = [k for k in SCORE_LABELS if any(k in h.scores for h in page.hits)]
        field_keys = label_order(sorted({k for h in page.hits for k in h.fields}), self.labels)
        if not field_keys:
            ui.label(
                "Cet index ne stocke aucun champ : seuls l'id, les scores et les champs "
                "où la requête a été trouvée peuvent être affichés."
            ).classes("caption text-muted").mark("no-stored")
        picks = default_fields(page.hits)
        columns: list[Any] = [("rank", "Rang"), ("doc_id", "Id")]
        others = [k for k in field_keys if k not in picks]
        columns += [(f"f_{k}", self.labels.get(k, k)) for k in picks + others]
        columns += [(k, SCORE_LABELS[k], "right") for k in score_keys]
        if request.mode != "vector":
            columns.append(("matched", "Trouvé dans"))
        rows = [
            {
                "rank": hit.rank + 1,
                "doc_id": hit.doc_id,
                "matched": matched_label(hit.matched, self.labels),
                **{k: score(hit.scores[k]) if k in hit.scores else "" for k in score_keys},
                **{f"f_{k}": cell(v) for k, v in hit.fields.items()},
            }
            for hit in page.hits
        ]
        table = theme.table(columns, rows, "rank").classes("wng-table--pick").mark("hits")
        # A real button in the id cell: the sheet opens from the keyboard too.
        table.add_slot(
            "body-cell-doc_id",
            '<q-td :props="props"><q-btn flat dense no-caps color="secondary" '
            ':label="props.value" @click.stop="$parent.$emit(\'open\', props.row)" /></q-td>',
        )
        table.on("open", lambda e: self.open(e.args["rank"] - 1 - request.offset))
        table.on("rowClick", lambda e: self.open(e.args[1]["rank"] - 1 - request.offset))
        self.hits_table = table
        shown = {"rank", "doc_id", "matched", *score_keys[:1], *(f"f_{k}" for k in picks)}
        self._column_menu(table, [(c[0], c[1]) for c in columns[2:]], shown)
        _pager(request.offset, request.limit, len(page.hits), page.total, self._move)

    def _column_menu(self, table: ui.table, columns: list[tuple[str, str]], shown: set) -> None:
        """Let the user pick the columns; the choice holds until the index changes."""
        visible = shown if self.columns is None else self.columns

        def apply() -> None:
            names = ["rank", "doc_id", *(name for name, _ in columns if name in visible)]
            table.props["visible-columns"] = names
            table.update()

        def change(name: str, on: bool) -> None:
            visible.add(name) if on else visible.discard(name)
            self.columns = visible
            apply()

        with (
            self.column_button,
            ui.menu().props("auto-close=false"),
            ui.column().classes("p-3 gap-1"),
        ):
            for name, label in columns:
                ui.checkbox(
                    label,
                    value=name in visible,
                    on_change=lambda e, n=name: change(n, bool(e.value)),
                ).props("dense").mark(f"column-{name}")
        apply()

    # -- sheet of a result -------------------------------------------------------------

    def open(self, position: int) -> None:
        """Open the sheet of the hit at ``position`` in the page, beside the table."""
        if self.page is None or self.request is None or not 0 <= position < len(self.page.hits):
            return
        self.picked = position
        hit = self.page.hits[position]
        self._mark_row(hit.rank + 1)
        self.split.classes(add="wng-split--open")
        self.side.set_visibility(True)
        self.side.clear()
        with self.side, ui.column().classes("wng-section").mark("detail"):
            with ui.row().classes("items-start justify-between w-full no-wrap"):
                with ui.column().classes("gap-0 min-w-0"):
                    ui.label(f"Résultat {hit.rank + 1}").classes("caption text-muted")
                    ui.label(hit.doc_id).classes("h4 break-all")
                with ui.row().classes("gap-0 no-wrap"):
                    last = len(self.page.hits) - 1
                    for icon, label, target, off, marker in (
                        ("expand_less", "Résultat précédent", position - 1, position == 0, "up"),
                        ("expand_more", "Résultat suivant", position + 1, position == last, "down"),
                    ):
                        button = ui.button(icon=icon, on_click=lambda _, t=target: self.open(t))
                        button.props("flat dense round color=white").mark(f"detail-{marker}")
                        button.props["aria-label"] = label
                        button.set_enabled(not off)
                    close = ui.button(icon="close", on_click=self._close)
                    close.props("flat dense round color=white").mark("detail-close")
                    close.props["aria-label"] = "Fermer la fiche"
            if self.images:
                _picture(hit)
            _hit_detail(self.backend, self.index, self.request, hit, self.labels)

    def _close(self) -> None:
        self.picked = None
        self.side.clear()
        self.side.set_visibility(False)
        self.split.classes(remove="wng-split--open")
        self._mark_row(0)

    def _mark_row(self, rank: int) -> None:
        if self.hits_table is not None:
            self.hits_table.props[":table-row-class-fn"] = (
                f"row => row.rank === {rank} ? 'wng-row--on' : ''"
            )
            self.hits_table.update()


def query_page(
    backend: StudioBackend,
    name: str | None = None,
    q: str | None = None,
    *,
    images: bool = False,
    scenarios: Mapping[str, Sequence[Scenario]] | None = None,
    labels: Mapping[str, Mapping[str, str]] | None = None,
) -> None:
    """Query Studio: run lexical, vector or hybrid searches on one index.

    ``q`` is a query to run at once. ``images`` shows the picture at a stored
    ``image_url`` in the sheet of a result. ``scenarios`` are the ready-made
    searches of each index, by index name, and ``labels`` the names to show
    for its fields.
    """
    with theme.page():
        theme.page_head("Requête")
        picked = pick_index(backend, name)
        if picked is not None:
            examples = (scenarios or {}).get(picked[1], ())
            names = (labels or {}).get(picked[1], {})
            _QueryStudio(backend, *picked, q or "", images, examples, names)


def _can_run(scenario: Scenario, caps: Capabilities) -> bool:
    """Tell whether the index has what ``scenario`` needs (vectors, language)."""
    return (scenario.mode == "lexical" or caps.semantic) and (
        scenario.language is None or scenario.language in caps.languages
    )


def _scenario_note(scenario: Scenario) -> str:
    """Say how ``scenario`` searches, then what it shows."""
    how = MODES[scenario.mode]
    if scenario.language is not None:
        how += f", {_LANGUAGES.get(scenario.language, scenario.language).lower()}"
    return f"{how}. {scenario.hint}" if scenario.hint else how


def _hit_detail(
    backend: StudioBackend,
    index: str,
    request: QueryRequest,
    hit: QueryHit,
    labels: Mapping[str, str],
) -> None:
    """Show why ``hit`` ranks there, the stages that scored it and its stored fields."""
    explanation = load(
        "Impossible d'expliquer ce résultat", lambda: backend.explain(index, request, hit)
    )
    if explanation is not None:
        with ui.column().classes("gap-2").mark("summary-lines"):
            for line in summarize(explanation, labels):
                ui.label(line).classes("body-sm")
    elif request.mode == "vector":
        ui.label(
            "Recherche vectorielle : le score est la similarité donnée par le fournisseur."
        ).classes("body-sm").mark("no-explanation")
    stages = [k for k in SCORE_LABELS if k in hit.scores]
    if request.mode == "hybrid":
        stages += [k for k in ("lexical", "vector") if k not in hit.scores]
    theme.table(
        [("stage", "Étape"), ("score", "Score", "right"), ("rank", "Rang dans l'étape", "right")],
        [
            {
                "stage": SCORE_LABELS[k],
                "score": score(hit.scores[k]) if k in hit.scores else "hors des premiers",
                "rank": hit.ranks[k] + 1 if k in hit.ranks else "",
            }
            for k in stages
        ],
        "stage",
    ).mark("channels")
    if hit.fields:
        with ui.element("div").classes("wng-kv").mark("stored-fields"):
            for name in label_order(hit.fields, labels):
                value = hit.fields[name]
                ui.label(labels.get(name, name))
                if _is_web_address(value):
                    ui.link(value, value, new_tab=True).classes("wng-link").props(
                        'rel="noopener noreferrer"'
                    )
                else:
                    ui.label(str(value))
    if explanation is None:
        return
    with ui.expansion("Détail technique (arbre de score du moteur)").classes("w-full"):
        if explanation.lexical_tree is not None:
            ui.tree([_tree_node(explanation.lexical_tree, "0")], label_key="label").props(
                "dense"
            ).classes("w-full").mark("score-tree").expand()
        with ui.expansion("Texte brut").classes("w-full"):
            ui.label(str(explanation)).classes("code-sm whitespace-pre-wrap break-all").mark(
                "explanation"
            )


def _is_web_address(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("https://") and " " not in value


def _picture(hit: QueryHit) -> None:
    """Show the picture of a document that stores its address in ``image_url``."""
    address = hit.fields.get("image_url")
    if _is_web_address(address):
        picture = ui.element("img").classes("wng-picture").mark("picture")
        picture.props["src"] = address
        picture.props["alt"] = ""  # the name is right above
        picture.props["referrerpolicy"] = "no-referrer"
        picture.on("error", js_handler="(e) => e.target.remove()")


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


# -- facets ------------------------------------------------------------------------------


def _facets(
    facets: dict[str, list[tuple[str, int]]],
    active: tuple[tuple[str, str], ...],
    expanded: set[str],
    toggle: Callable[[tuple[str, str]], None],
    labels: Mapping[str, str],
) -> None:
    """Facet panel: the engine's counts per value; a click filters on it.

    "Afficher plus" swaps the top values for the whole list in a scroll area,
    in the browser (no new search); "Afficher moins" brings the top back.
    """
    with theme.facets_panel().mark("facets"):
        for name in label_order(facets, labels):
            values = facets[name]
            if not values:  # no document of these results has the field
                continue
            with ui.column().classes("gap-1 w-full items-stretch").mark(f"facet-{name}"):
                ui.label(labels.get(name, name)).classes("label")
                with ui.column().classes("gap-0 items-stretch") as top:
                    _facet_values(name, values[:_FACET_SHOWN], active, toggle)
                if len(values) <= _FACET_SHOWN:
                    continue
                with ui.scroll_area().classes("h-56 w-full border rounded") as everything:
                    _facet_values(name, values, active, toggle)
                button = ui.button().props("flat dense no-caps color=secondary align=left")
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
        with ui.element("div").classes("wng-nopt"):
            ui.checkbox(
                value, value=pair in active, on_change=lambda _, pair=pair: toggle(pair)
            ).props("dense").mark("facet-value")
            ui.label(theme.fr_count(count)).classes("wng-facet__count")


def _show(full: bool, top: Any, everything: Any, button: Any) -> None:
    top.set_visibility(not full)
    everything.set_visibility(full)
    button.set_text("Afficher moins" if full else "Afficher plus")


def _swap(name: str, top: Any, everything: Any, button: Any, expanded: set[str]) -> None:
    expanded ^= {name}
    if name not in expanded:
        everything.scroll_to(percent=0)
    _show(name in expanded, top, everything, button)


# -- comparison --------------------------------------------------------------------------


def _side(page: QueryResults, other: QueryResults, marker: str) -> None:
    """One column of the comparison: hits, main score and rank on the other side."""
    elsewhere = {hit.doc_id: hit.rank + 1 for hit in other.hits}
    if not page.hits:
        theme.empty("Aucun résultat.").mark(f"{marker}-empty")
        return
    main = next((k for k in SCORE_LABELS if any(k in h.scores for h in page.hits)), None)
    titles = {h.doc_id: default_fields([h])[:1] for h in page.hits}
    rows = [
        {
            "rank": hit.rank + 1,
            "doc_id": hit.doc_id,
            "title": cell(hit.fields[titles[hit.doc_id][0]]) if titles[hit.doc_id] else "",
            "score": score(hit.scores[main]) if main in hit.scores else "",
            "other": elsewhere.get(hit.doc_id, "absent"),
        }
        for hit in page.hits
    ]
    columns: list[Any] = [("rank", "Rang"), ("doc_id", "Id")]
    if any(row["title"] for row in rows):
        columns.append(("title", "Document"))
    columns += [
        ("score", SCORE_LABELS[main] if main else "Score", "right"),
        ("other", "Rang en face", "right"),
    ]
    theme.table(columns, rows, "rank").mark(f"{marker}-hits")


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
    with theme.page():
        theme.page_head("Comparer deux stratégies")
        picked = pick_index(backend, name)
        if picked is None:
            return
        names, index = picked
        caps = load("Impossible de lire l'index", lambda: backend.capabilities(index))
        if caps is None:
            return
        with ui.element("div").classes("wng-bar"):
            index_select(names, index, lambda value: ui.navigate.to(url("compare", value)))
            box = (
                theme.search_field("Votre requête", value=q or "")
                .classes("wng-bar__query")
                .mark("query-input")
            )
            box.props["aria-label"] = "Votre requête"
            box.on("keydown.enter", lambda: run())
            theme.primary_button("Comparer", on_click=lambda: run()).mark("run")
        with ui.element("div").classes("wng-pair"):
            left = strategy(caps, "Stratégie A", "lexical", "left", preset(a))
            right = strategy(
                caps,
                "Stratégie B",
                "hybrid" if caps.semantic else "lexical",
                "right",
                preset(b),
            )

        @ui.refreshable
        def results(text: str | None = None) -> None:
            if text is None:
                return
            if not text.strip():
                theme.empty("Saisissez une requête, puis Entrée.").mark("no-query")
                return
            try:
                pages = [
                    backend.query(index, strategy_request(text, widgets))
                    for widgets in (left, right)
                ]
            except QueryTooCostlyError as exc:
                _too_costly(exc)
                return
            except Exception as exc:
                show_error("La recherche a échoué", exc)
                return
            with ui.element("div").classes("wng-pair"):
                for marker, page, other in (
                    ("left", pages[0], pages[1]),
                    ("right", pages[1], pages[0]),
                ):
                    with ui.element("div"):
                        _side(page, other, marker)

        def run() -> None:
            results.refresh(box.value or "")

        results(q)
