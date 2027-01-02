"""Thème whoosh-ng pour NiceGUI.

Usage, avant ui.run() :

    from whoosh_ng_studio import theme
    theme.apply()
    ...
    ui.run(dark=True)

Puis dans les pages : theme.header(), theme.primary_button(...), etc.
"""

import builtins
import html
import inspect
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from nicegui import app, ui

DESIGN_DIR = Path(__file__).parent / "design" / "whoosh-ng-design-system"
STATIC = "/whoosh-ds"
RATIO = 4.021  # largeur / hauteur du logo recadré

# Couleurs Quasar, alignées sur tokens.json
COLORS = dict(
    primary="#2563eb",  # accent (blue-600)
    secondary="#06b6d4",  # accent-2 (cyan-500)
    accent="#22d3ee",  # sky-400
    dark="#0b1624",  # surface (navy-900)
    dark_page="#020815",  # bg (deep-navy)
    positive="#22c55e",
    negative="#ef4444",
    info="#06b6d4",
    warning="#f59e0b",
    muted="#94a3b8",  # text-muted, utilisable en color='muted'
)


def apply() -> None:
    """Charge les couleurs, les polices et les feuilles de style sur toutes les pages."""
    app.colors(**COLORS)
    app.add_static_files(STATIC, DESIGN_DIR)

    # ?v=<date de modification> : le navigateur recharge les feuilles dès qu'elles changent
    def url(name: str) -> str:
        return f"{STATIC}/{name}?v={int((DESIGN_DIR / name).stat().st_mtime)}"

    ui.add_head_html(
        f'<link rel="icon" href="{STATIC}/assets/whoosh-ng-icon.png">'
        f'<link rel="stylesheet" href="{url("tokens.css")}">'
        f'<link rel="stylesheet" href="{url("components.css")}">'
        f'<link rel="stylesheet" href="{url("nicegui.css")}">',
        shared=True,
    )


def logo(height: int = 40) -> ui.image:
    """Logo complet (W + wordmark + devise). Ne jamais le redessiner."""
    return (
        ui.image(f"{STATIC}/assets/whoosh-ng-logo-tight.png")
        .style(f"height:{height}px; width:{height * RATIO:.0f}px")
        .props("fit=contain no-spinner")
    )


def icon(size: int = 32) -> ui.image:
    """Le W seul, pour petites tailles."""
    return (
        ui.image(f"{STATIC}/assets/whoosh-ng-icon.png")
        .style(f"width:{size}px; height:{size}px")
        .props("no-spinner")
    )


def header(title: str | None = None) -> ui.header:
    """En-tête de l'application : icône + nom (ou titre de page)."""
    with ui.header().classes("items-center gap-3 px-4 py-2") as h:
        icon(32)
        ui.label(title or "whoosh-ng").classes("h4")
    return h


#: Navigation : (groupe, [(repère, libellé, icône, chemin, suit l'index courant)])
NAV = [
    (
        "Explorer",
        [
            ("indexes", "Index", "o_storage", "/", False),
            ("datasets", "Datasets", "o_dataset", "/datasets", False),
            ("codes", "Codes métier", "o_qr_code_2", "/codes", False),
        ],
    ),
    (
        "Rechercher",
        [
            ("query", "Requête", "o_search", "/query", True),
            ("compare", "Comparer", "o_compare_arrows", "/compare", True),
            ("evaluate", "Évaluer", "o_insights", "/evaluate", True),
        ],
    ),
    ("Administrer", [("operations", "Opérations", "o_sync", "/operations", False)]),
]
_SECTION_OF = {"": "indexes", "index": "indexes", "dataset": "datasets", "code": "codes"}


def navigation(path: str) -> None:
    """Contenu du menu latéral : entrées groupées, page courante marquée.

    path = chemin de la page. Sur la page d'un index, Requête, Comparer et Évaluer
    s'ouvrent sur ce même index."""
    parts = path.split("?")[0].strip("/").split("/")
    section = _SECTION_OF.get(parts[0], parts[0])
    index = (
        parts[1]
        if len(parts) > 1 and parts[0] not in ("dataset", "datasets", "code", "codes")
        else ""
    )
    with ui.element("nav").classes("wng-nav").props('aria-label="Navigation principale"'):
        for group, entries in NAV:
            ui.label(group).classes("wng-nav__group")
            for key, label, icon_name, target, follows in entries:
                url = f"{target}/{index}" if follows and index else target
                link = ui.link(target=url).classes("wng-nav__item").mark(f"nav-{key}")
                if key == section:
                    link.classes("wng-nav__item--on").props("aria-current=page")
                with link:
                    ui.icon(icon_name)
                    ui.label(label)


class SidePanel:
    """Panneau latéral : le menu, puis une zone que la page courante peut remplir.

    La zone appartient à la page : elle se vide quand on en change."""

    def __init__(self, drawer: ui.left_drawer, content: ui.element) -> None:
        self.drawer = drawer
        self.content = content
        app.storage.client["side-panel"] = self

    @staticmethod
    def current() -> "SidePanel":
        """Panneau de la fenêtre ouverte."""
        return app.storage.client["side-panel"]


def page() -> ui.column:
    """Conteneur d'une page : pleine largeur, bornée sur les très grands écrans."""
    return ui.column().classes("wng-page")


def page_head(title: str, subtitle: str = "", back: tuple[str, str] | None = None) -> ui.row:
    """Titre de page, sous-titre facultatif et lien de retour (libellé, chemin).

    Renvoie la zone d'actions, à droite du titre : with theme.page_head(...): bouton."""
    with ui.element("div").classes("wng-head"):
        with ui.column().classes("gap-1 min-w-0"):
            if back:
                ui.link(back[0], back[1]).classes("wng-back")
            ui.label(title).classes("h3").props("role=heading aria-level=1")
            if subtitle:
                ui.label(subtitle).classes("body-sm text-muted")
        actions = ui.row().classes("items-center gap-3")
    return actions


def section(title: str) -> ui.column:
    """Bloc titré sur une surface : with theme.section('Source'): ..."""
    with ui.column().classes("wng-section") as block:
        ui.label(title).classes("h4").props("role=heading aria-level=2")
    return block


def segmented(options, value, **kwargs) -> ui.toggle:
    """Choix exclusif court. Discret : le bleu plein reste à l'action principale."""
    return (
        ui.toggle(options, value=value, **kwargs)
        .props("unelevated no-caps toggle-color=wng-on toggle-text-color=wng-on")
        .classes("wng-seg")
    )


def select(options, label: str, **kwargs) -> ui.select:
    """Liste déroulante encadrée, de même hauteur que les champs de recherche."""
    return ui.select(options, label=label, **kwargs).props(
        "outlined dense stack-label options-dense"
    )


def table(columns: list[tuple[str, str] | tuple[str, str, str]], rows, row_key: str) -> ui.table:
    """Tableau dense. columns = [(clé, libellé[, 'right'])] ; les textes longs sont coupés."""
    specs = [
        {
            "name": c[0],
            "label": c[1],
            "field": c[0],
            "align": c[2] if len(c) > 2 else "left",
            "classes": f"wng-col-{c[0]}",
            "headerClasses": f"wng-col-{c[0]}",
        }
        for c in columns
    ]
    return (
        ui.table(columns=specs, rows=rows, row_key=row_key)
        .props('flat dense rows-per-page-label="Lignes par page"')
        .props(""":pagination-label='(first, last, total) => `${first}–${last} sur ${total}`'""")
        .classes("w-full wng-table")
    )


def empty(text: str) -> ui.label:
    """État vide : dit ce qui manque et quoi faire."""
    return ui.label(text).classes("wng-empty")


def primary_button(text: str, on_click=None, **kwargs) -> ui.button:
    """Action principale : une seule par vue."""
    return ui.button(text, on_click=on_click, color="primary", **kwargs).props("unelevated no-caps")


def secondary_button(text: str, on_click=None, **kwargs) -> ui.button:
    return ui.button(text, on_click=on_click, **kwargs).props("outline no-caps color=white")


def danger_button(text: str, on_click=None, **kwargs) -> ui.button:
    """Action sans retour (supprimer), dans la fenêtre qui la confirme seulement."""
    return ui.button(text, on_click=on_click, color="negative", **kwargs).props(
        "unelevated no-caps"
    )


def search_field(placeholder: str = "Rechercher…", **kwargs) -> ui.input:
    field = ui.input(placeholder=placeholder, **kwargs).props("outlined dense dark")
    with field.add_slot("prepend"):
        ui.icon("search").classes("text-muted")
    return field


def tag(text: str, selected: bool = False, on_change=None) -> ui.chip:
    """Tag sélectionnable (Plugin, Provider, Middleware…)."""
    chip = ui.chip(text, selectable=True, selected=selected, color=None)
    if on_change:
        chip.on_value_change(on_change)
    return chip


def eyebrow(text: str) -> ui.label:
    """Surtitre en capitales espacées (Montserrat)."""
    return ui.label(text).classes("eyebrow text-muted")


def code_block(code: str, language: str = "python") -> ui.code:
    return ui.code(code, language=language).classes("w-full")


# ---------------------------------------------------------------- Facettes
# Valeurs de date en ISO (AAAA-MM-JJ) dans le code ; affichage JJ/MM/AAAA.

FR_DATE_LOCALE = {
    "days": ["Dimanche", "Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"],
    "daysShort": ["Dim", "Lun", "Mar", "Mer", "Jeu", "Ven", "Sam"],
    "months": [
        "Janvier",
        "Février",
        "Mars",
        "Avril",
        "Mai",
        "Juin",
        "Juillet",
        "Août",
        "Septembre",
        "Octobre",
        "Novembre",
        "Décembre",
    ],
    "monthsShort": [
        "Janv",
        "Févr",
        "Mars",
        "Avr",
        "Mai",
        "Juin",
        "Juil",
        "Août",
        "Sept",
        "Oct",
        "Nov",
        "Déc",
    ],
    "firstDayOfWeek": 1,
}
DATE_PRESETS = {  # clé -> (libellé, fonction qui renvoie (début, fin))
    "7d": ("7 derniers jours", lambda today: (today - timedelta(days=6), today)),
    "30d": ("30 derniers jours", lambda today: (today - timedelta(days=29), today)),
    "year": ("Cette année", lambda today: (date(today.year, 1, 1), today)),
    "custom": ("Personnalisée", None),
}


_min, _max = builtins.min, builtins.max  # min / max sont aussi des noms de paramètres


def fr_date(iso: str | None) -> str:
    """'2026-12-15' -> '15/12/2026'."""
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def fr_datetime(iso: str | None) -> str:
    """'2026-12-15T09:05:00Z' -> '15/12/2026 09:05 UTC' ; texte inchangé s'il n'est pas ISO."""
    if not iso:
        return ""
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if moment.tzinfo is None:
        return moment.strftime("%d/%m/%Y %H:%M")
    return moment.astimezone(UTC).strftime("%d/%m/%Y %H:%M UTC")


def fr_count(n: int) -> str:
    return f"{n:,}".replace(",", "\u202f")


def facets_panel() -> ui.element:
    """Conteneur du panneau : with theme.facets_panel(): ..."""
    return ui.element("aside").classes("wng-facets").props('aria-label="Affiner les résultats"')


def active_filters(filters: list[tuple[str, str]], on_remove, on_clear) -> None:
    """Filtres actifs. filters = [(clé, 'Champ : valeur'), ...] ; on_remove(clé), on_clear()."""
    if not filters:
        return
    with ui.element("div").classes("wng-active"):
        with ui.element("div").classes("wng-active__title"):
            ui.label("Filtres actifs")
            ui.button("Tout effacer", on_click=on_clear).props(
                "flat dense no-caps color=secondary"
            ).classes("wng-active__clear")
        for key, text in filters:
            with ui.element("span").classes("wng-filter"):
                ui.label(text)
                remove = ui.button("×", on_click=lambda k=key: on_remove(k)).props("flat dense")
                remove.props["aria-label"] = f"Retirer {text}"  # dict : aucun échappement requis


def _facet_card(label: str, summary: str = "") -> ui.element:
    card = ui.element("section").classes("wng-facet")
    with card, ui.element("div").classes("wng-facet__head"):
        ui.label(label)
        if summary:
            ui.label(summary)
    return card


def terms_facet(
    label: str, options: list[tuple[str, int]], selected: set[str], on_change, limit: int = 5
) -> None:
    """Facette de termes. options = [(valeur, compte)] ; on_change(valeur, coché)."""
    options = sorted(options, key=lambda o: -o[1])
    summary = f"{len(selected)} sélectionné{'s' if len(selected) > 1 else ''}" if selected else ""
    with _facet_card(label, summary):
        shown = {"n": limit}

        @ui.refreshable
        def body():
            for value, count in options[: shown["n"]]:
                with ui.element("div").classes(
                    "wng-nopt" + (" wng-nopt--empty" if count == 0 else "")
                ):
                    cb = ui.checkbox(
                        value,
                        value=value in selected,
                        on_change=lambda e, v=value: on_change(v, e.value),
                    ).props("dense color=primary")
                    if count == 0 and value not in selected:
                        cb.disable()
                    ui.label(fr_count(count)).classes("wng-facet__count")
            rest = len(options) - shown["n"]
            if rest > 0:
                ui.button(
                    f"Voir plus ({rest})",
                    on_click=lambda: (shown.update(n=len(options)), body.refresh()),
                ).props("flat dense no-caps color=secondary").classes("wng-facet__more")

        body()


def range_facet(
    label: str,
    min: float,
    max: float,
    value: dict | None,
    on_change,
    *,
    step: float = 1,
    unit: str = "",
    count: int | None = None,
    buckets: list[int] | None = None,
) -> None:
    """Facette de plage de valeurs : curseur à deux poignées + champs min / max reliés.
    value = {'min': x, 'max': y} ou None (= toute l'étendue) ; on_change({'min', 'max'}) est appelé
    au relâchement de la poignée ou à la validation d'un champ, pas pendant le glissement ;
    count = nombre de résultats dans la plage, affiché sous les champs ;
    buckets = nombres de résultats par intervalle égal entre min et max (10 à 30) : affiche un
    histogramme cliquable (clic = cet intervalle, Maj+clic = étendre la plage jusqu'à lui)."""
    value = dict(value or {"min": min, "max": max})
    with _facet_card(label, unit):
        bars: list[tuple[ui.element, float, float]] = []

        def paint(a, b):
            for bar, x0, x1 in bars:
                bar.classes(add="wng-histo__bar--in") if (x0 < b and x1 > a) else bar.classes(
                    remove="wng-histo__bar--in"
                )

        def pick(x0, x1, extend):
            cur = rng.value or {"min": min, "max": max}
            a, b = (_min(cur["min"], x0), _max(cur["max"], x1)) if extend else (x0, x1)
            rng.value = {"min": a, "max": b}
            on_change({"min": a, "max": b})

        if buckets:
            top = _max(buckets) or 1
            width = (max - min) / len(buckets)
            with ui.element("div").classes("wng-histo"):
                for i, c in enumerate(buckets):
                    x0, x1 = min + i * width, min + (i + 1) * width
                    tip = f"{x0:g} – {x1:g} {unit} : {fr_count(c)} résultat{'s' if c > 1 else ''}".replace(
                        "  ", " "
                    )
                    bar = (
                        ui.element("button")
                        .classes("wng-histo__bar")
                        .style(f"height:{_max(6, c / top * 100):.0f}%")
                        .props(f'type=button title="{tip}" aria-label="Sélectionner {tip}"')
                    )
                    bar.on(
                        "click",
                        lambda e, x0=x0, x1=x1: pick(x0, x1, bool(e.args.get("shiftKey"))),
                        ["shiftKey"],
                    )
                    bars.append((bar, x0, x1))
        rng = (
            ui.range(min=min, max=max, step=step, value=value)
            .props("color=primary thumb-color=white track-color=grey-9 dense")
            .classes("wng-range")
        )
        with ui.element("div").classes("wng-slider__scale"):
            ui.label(fr_count(int(min)) if float(min).is_integer() else str(min))
            ui.label(fr_count(int(max)) if float(max).is_integer() else str(max))
        with ui.element("div").classes("wng-facet__range"):
            lo = (
                ui.number(value=value["min"], min=min, max=max, step=step)
                .props("outlined dense hide-bottom-space")
                .props(f'aria-label="{label} minimum"')
            )
            ui.label("à")
            hi = (
                ui.number(value=value["max"], min=min, max=max, step=step)
                .props("outlined dense hide-bottom-space")
                .props(f'aria-label="{label} maximum"')
            )
        if count is not None:
            ui.label(
                f"{fr_count(count)} résultat{'s' if count > 1 else ''} dans cette plage"
            ).classes("wng-facet__hint")

        def from_slider(e):  # pendant le glissement : met à jour les champs seulement
            v = e.value or {}
            lo.value, hi.value = v.get("min"), v.get("max")
            paint(v.get("min", min), v.get("max", max))

        def from_fields():
            a = lo.value if lo.value is not None else min
            b = hi.value if hi.value is not None else max
            a, b = sorted((float(a), float(b)))
            a, b = _clamp(a, min, max), _clamp(b, min, max)
            rng.value = {"min": a, "max": b}
            on_change({"min": a, "max": b})

        rng.on_value_change(from_slider)
        paint(value["min"], value["max"])
        rng.on("change", lambda: on_change(dict(rng.value)))
        for field in (lo, hi):
            field.on("blur", from_fields)
            field.on("keydown.enter", from_fields)


def _clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def _date_input(caption: str, value: str | None, on_change, range_mode: bool = False) -> ui.input:
    """Champ texte JJ/MM/AAAA + calendrier Quasar en français."""
    shown = (
        f"{fr_date(value['from'])} – {fr_date(value['to'])}"
        if range_mode and value
        else fr_date(value)
    )
    inp = (
        ui.input(caption, value=shown)
        .props("outlined dense readonly stack-label")
        .classes("w-full")
    )
    with inp.add_slot("append"):
        icon_btn = ui.icon("event").classes("cursor-pointer text-muted")
    with ui.menu().props("no-parent-event") as menu:

        def picked(e):
            v = e.value
            if range_mode and isinstance(v, str):  # un seul jour cliqué en mode plage
                v = {"from": v, "to": v}
            if not v:
                return
            inp.value = f"{fr_date(v['from'])} – {fr_date(v['to'])}" if range_mode else fr_date(v)
            menu.close()
            on_change(v)

        d = ui.date(value=value, on_change=picked).props(
            f":locale='{json.dumps(FR_DATE_LOCALE)}' minimal flat"
        )
        if range_mode:
            d.props("range")
    icon_btn.on("click", menu.open)
    inp.on("click", menu.open)
    return inp


def date_range_facet(
    label: str, value: dict | None, on_change, counts: dict[str, int] | None = None
) -> None:
    """Facette de plage de dates.
    value = {'from': 'AAAA-MM-JJ', 'to': 'AAAA-MM-JJ', 'preset': '7d'|'30d'|'year'|'custom'} ou None ;
    on_change reçoit un dict de même forme ; counts = compte par clé de DATE_PRESETS."""
    counts = counts or {}
    preset = (value or {}).get("preset", "custom")
    with _facet_card(label, "plage de dates"):
        radios: dict[str, ui.radio] = {}

        def choose(key):
            for k, r in radios.items():  # un seul choix actif, même sans rafraîchissement
                if k != key and r.value is not None:
                    r.set_value(None)
            fn = DATE_PRESETS[key][1]
            if fn:
                start, end = fn(date.today())
                custom.set_visibility(False)
                on_change({"from": start.isoformat(), "to": end.isoformat(), "preset": key})
            else:
                custom.set_visibility(True)

        for key, (text, _) in DATE_PRESETS.items():
            with ui.element("div").classes("wng-nopt"):
                radios[key] = ui.radio(
                    {key: text},
                    value=key if key == preset else None,
                    on_change=lambda e: e.value and choose(e.value),
                ).props("dense color=primary")
                ui.label(fr_count(counts[key]) if key in counts else "").classes("wng-facet__count")
        with ui.element("div").classes("wng-facet__dates") as custom:
            _date_input(
                "Du – Au", value, lambda v: on_change({**v, "preset": "custom"}), range_mode=True
            )
        custom.set_visibility(preset == "custom")


def date_facet(label: str, value: str | None, on_change) -> None:
    """Facette de date précise. value = 'AAAA-MM-JJ' ou None ; on_change('AAAA-MM-JJ')."""
    with _facet_card(label, "date"), ui.element("div").classes("wng-facet__dates"):
        _date_input("Date", value, on_change)


# ---------------------------------------------------------------- Recherche à la frappe

_SVG = {
    "q": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "r": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    "h": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
}


def _mark(text: str, q: str) -> str:
    """Texte échappé, avec la partie qui correspond à q dans <mark>."""
    i = text.lower().find(q.lower()) if q else -1
    if i < 0:
        return html.escape(text)
    return (
        html.escape(text[:i])
        + "<mark>"
        + html.escape(text[i : i + len(q)])
        + "</mark>"
        + html.escape(text[i + len(q) :])
    )


def search_suggest(
    fetch,
    on_search,
    on_open=None,
    *,
    recent: list[str] | None = None,
    on_forget=None,
    placeholder: str = "Rechercher…",
    min_chars: int = 2,
    delay: float = 0.2,
    max_queries: int = 4,
    max_results: int = 3,
    value: str = "",
) -> ui.input:
    """Barre de recherche avec propositions à la frappe.

    fetch(texte) -> {'queries': [str], 'results': [{'id', 'title', 'meta', 'score'}]} (peut être async) ;
    on_search(texte) : lancer la recherche ; on_open(résultat) : ouvrir un résultat ;
    recent : recherches récentes, montrées quand le champ est vide ; on_forget(texte) : en oublier une.
    """
    state = {
        "q": value.strip(),
        "data": {"queries": [], "results": []},
        "active": -1,
        "open": False,
        "seq": 0,
        "sent": value.strip(),  # texte déjà cherché : ne rouvre pas le panneau
    }
    recent = recent if recent is not None else []

    def items():  # liste à plat des propositions visibles, dans l'ordre d'affichage
        if not state["q"]:
            return [("h", t) for t in recent[:5]]
        d = state["data"]
        return [("q", t) for t in d.get("queries", [])[:max_queries]] + [
            ("r", r) for r in d.get("results", [])[:max_results]
        ]

    def choose(kind, value):
        state["open"] = False
        state["seq"] += 1  # oublie les propositions encore attendues
        if kind == "r":
            on_open and on_open(value)
        else:
            inp.value = value
            state["q"] = state["sent"] = value
            on_search(value)
        panel.refresh()

    with ui.element("div").classes("wng-suggest w-full"):
        inp = (
            ui.input(placeholder=placeholder, value=value)
            .props("outlined dense dark clearable autocomplete=off")
            .props("role=combobox aria-autocomplete=list")
            .classes("w-full")
        )
        with inp.add_slot("prepend"):
            ui.icon("search").classes("text-muted")

        @ui.refreshable
        def panel():
            rows = items()
            shown = not (
                not state["open"]
                or (state["q"] and len(state["q"]) < min_chars)
                or (not state["q"] and not rows)
            )
            inp.props["aria-expanded"] = "true" if shown else "false"
            inp.props.pop("aria-activedescendant", None)
            if not shown:
                inp.props.pop("aria-controls", None)
                return
            option_ids: dict[int, str] = {}
            box = (
                ui.element("div")
                .classes("wng-suggest__panel")
                .props('role=listbox aria-label="Propositions"')
            )
            inp.props["aria-controls"] = box.html_id
            with box:

                def row(i, kind, value):
                    act = " wng-suggest__item--active" if i == state["active"] else ""
                    el = ui.element("div").classes("wng-suggest__item" + act).props("role=option")
                    el.props["aria-selected"] = "true" if i == state["active"] else "false"
                    option_ids[i] = el.html_id
                    el.on(
                        "mousedown.prevent", lambda: choose(kind, value)
                    )  # .prevent : le champ garde le focus
                    with el:
                        ui.html(
                            f'<svg viewBox="0 0 24 24" aria-hidden="true">{_SVG[kind]}</svg>',
                            sanitize=False,
                        )
                        if kind == "r":
                            meta = f'<span class="wng-suggest__meta">{html.escape(value.get("meta", ""))}</span>'
                            ui.html(
                                f'<span class="wng-suggest__title">{_mark(value["title"], state["q"])}{meta}</span>',
                                sanitize=False,
                            )
                            score = value.get("score")
                            ui.label(
                                f"{score:.2f}".replace(".", ",")
                                if isinstance(score, int | float) and not isinstance(score, bool)
                                else ""
                            ).classes("wng-suggest__side")
                        else:
                            ui.html(
                                f'<span class="wng-suggest__title">{_mark(value, state["q"])}</span>',
                                sanitize=False,
                            )
                            if kind == "h" and on_forget:
                                forget = (
                                    ui.button(
                                        "×",
                                        on_click=lambda v=value: (on_forget(v), panel.refresh()),
                                    )
                                    .props("flat dense color=muted")
                                    .classes("wng-suggest__remove")
                                    .on("mousedown.prevent", lambda: None)
                                )
                                forget.props["aria-label"] = f"Oublier {value}"
                            else:
                                ui.label("")

                def group(label, entries, offset):
                    if entries:
                        with ui.element("div").classes("wng-suggest__group"):
                            ui.label(label).classes("wng-suggest__label")
                            for j, (kind, value) in enumerate(entries):
                                row(offset + j, kind, value)

                if not state["q"]:
                    group("Recherches récentes", rows, 0)
                elif not rows:
                    ui.label(f"Aucune proposition pour « {state['q']} »").classes(
                        "wng-suggest__state"
                    )
                else:
                    qs = [r for r in rows if r[0] == "q"]
                    group("Suggestions", qs, 0)
                    group("Résultats", [r for r in rows if r[0] == "r"], len(qs))
                ui.html(
                    '<div class="wng-suggest__footer"><span><span class="wng-kbd">↑</span><span class="wng-kbd">↓</span>'
                    'naviguer</span><span><span class="wng-kbd">↵</span>ouvrir</span>'
                    '<span><span class="wng-kbd">Échap</span>fermer</span></div>',
                    sanitize=False,
                )
            if state["active"] in option_ids:
                inp.props["aria-activedescendant"] = option_ids[state["active"]]

        panel()

    async def typed(e):
        q = (e.args or "").strip() if isinstance(e.args, str) else (inp.value or "").strip()
        if q == state["sent"]:
            return
        state.update(q=q, active=-1, open=True, sent=None)
        state["seq"] += 1
        seq = state["seq"]
        if len(q) >= min_chars:
            data = fetch(q)
            if inspect.isawaitable(data):
                data = await data
            if seq != state["seq"]:  # une frappe plus récente est arrivée entre-temps
                return
            state["data"] = data or {"queries": [], "results": []}
        panel.refresh()

    def move(step):
        n = len(items())
        if n:
            start = state["active"]
            # Sans proposition active, ↑ va à la dernière et ↓ à la première.
            state["active"] = (n - 1 if step < 0 else 0) if start < 0 else (start + step) % n
            state["open"] = True
            panel.refresh()

    def enter():
        rows = items()
        if 0 <= state["active"] < len(rows):
            choose(*rows[state["active"]])
        else:  # le texte du champ : la dernière frappe n'est peut-être pas encore traitée
            choose("q", (inp.value or "").strip())

    def close():
        state["open"] = False
        state["seq"] += 1
        panel.refresh()

    inp.on("update:model-value", typed, throttle=delay, leading_events=False)
    inp.on("keydown.down.prevent", lambda: move(1))
    inp.on("keydown.up.prevent", lambda: move(-1))
    inp.on("keydown.enter", enter)
    inp.on("keydown.esc", close)
    inp.on("focus", lambda: (state.update(open=True), panel.refresh()))
    inp.on("blur", close)
    return inp
