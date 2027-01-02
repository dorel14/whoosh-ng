"""Building blocks shared by the Search Studio pages.

Error display, index picking, value formatting and the strategy controls of
the comparison and evaluation pages. Looks belong in
:mod:`whoosh_ng_studio.theme`; these know about the backend.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from nicegui import ui

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.query import QueryRequest

__all__ = [
    "GROUPS",
    "LANGUAGES",
    "METHODS",
    "MODES",
    "SCORE_LABELS",
    "cell",
    "index_select",
    "load",
    "pick_index",
    "preset",
    "score",
    "show_error",
    "strategy",
    "strategy_request",
    "url",
    "weight_slider",
    "yes",
]

logger = logging.getLogger(__name__)

#: Longest cell text in a table; longer values are cut.
CELL_MAX = 120
#: Longest strategy settings read from an address (deeply nested JSON exhausts the parser).
PRESET_MAX = 1000
MODES = {"lexical": "Lexicale", "vector": "Vectorielle", "hybrid": "Hybride"}
GROUPS = {"and": "Tous les termes", "or": "Au moins un terme"}
METHODS = {"rrf": "RRF", "weighted": "Pondérée"}
#: Language codes with a name; another code is shown as it is.
LANGUAGES = {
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
#: Score names, the one that ranks the hits first.
SCORE_LABELS = {
    "rerank": "Score de reranking",
    "fusion": "Score fusionné",
    "lexical": "Score lexical",
    "vector": "Score vectoriel",
    "sparse": "Score sparse",
}


def show_error(message: str, exc: Exception) -> None:
    """Show a backend failure on the page (logged as a warning, not raised)."""
    logger.warning("Search Studio: %s", message, exc_info=True)
    ui.label(f"{message} : {exc}").classes("body text-negative").props("role=alert").mark("error")


def load(message: str, read: Callable[[], Any]) -> Any:
    """Call ``read``; on failure show ``message`` and return ``None``."""
    try:
        return read()
    except Exception as exc:  # any backend failure must show, not break the page
        show_error(message, exc)
        return None


def url(section: str, name: str) -> str:
    """Return the address of ``name`` in ``section`` (``/query/<name>``...)."""
    return f"/{section}/{quote(name, safe='')}"


def yes(flag: bool) -> str:
    """Return ``"oui"`` or an empty cell."""
    return "oui" if flag else ""


def cell(value: Any) -> str:
    """Return ``value`` as table text, cut at :data:`CELL_MAX`."""
    text = str(value)
    return text if len(text) <= CELL_MAX else text[: CELL_MAX - 1] + "…"


def score(value: float, digits: int = 4) -> str:
    """Return ``value`` with a decimal comma."""
    return f"{value:.{digits}f}".replace(".", ",")


def pick_index(backend: StudioBackend, name: str | None) -> tuple[list[str], str] | None:
    """Return every index name and the one to show, or say why there is none.

    Args:
        backend: Engine access.
        name: Index asked in the address; ``None`` for the first one.

    Returns:
        ``(names, index)``, or ``None`` once a message is on the page.
    """
    summaries = load("Impossible de lire les index", backend.indexes)
    if summaries is None:
        return None
    names = [s.name for s in summaries]
    if not names:
        theme.empty(
            "Aucun index. Lancez « whoosh-ng-studio DOSSIER » avec un dossier d'index."
        ).mark("empty")
        return None
    if name is not None and name not in names:
        theme.empty(f"Aucun index ne s'appelle « {name} ».").mark("not-found")
        return None
    return names, name or names[0]


def index_select(names: list[str], index: str, go: Callable[[str], None]) -> ui.select:
    """Index picker; ``go(name)`` opens the page on another index."""
    return (
        theme.select(names, "Index", value=index, on_change=lambda e: go(e.value))
        .classes("min-w-40")
        .mark("index-select")
    )


def weight_slider(value: float) -> tuple[ui.row, ui.slider]:
    """Lexical weight of weighted fusion, with its value written out."""
    with ui.row().classes("items-center gap-3 no-wrap") as row:
        text = ui.label().classes("body-sm whitespace-nowrap")
        slider = ui.slider(min=0, max=1, step=0.05, value=value).classes("w-32")
        slider.props["aria-label"] = "Poids lexical de la fusion"
        text.bind_text_from(
            slider, "value", lambda v: f"Poids lexical : {score(0.5 if v is None else v, 2)}"
        )
    return row, slider


def preset(raw: str | None) -> dict[str, Any]:
    """Read strategy settings given as JSON in a page URL (``{}`` when absent or invalid)."""
    if not raw or len(raw) > PRESET_MAX:
        return {}
    try:
        data = json.loads(raw)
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


def strategy(
    caps: Any, title: str, mode: str, marker: str, settings: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Controls of one strategy (comparison and evaluation pages).

    ``settings`` holds starting values (``mode``, ``group``, ``method``, ``alpha``, ``rerank``).
    """
    settings = settings or {}
    if settings.get("mode") in MODES and (caps.semantic or settings["mode"] == "lexical"):
        mode = settings["mode"]
    with ui.column().classes("wng-strategy").mark(marker):
        ui.label(title).classes("label")
        widgets: dict[str, Any] = {"mode": theme.segmented(MODES, mode).mark(f"{marker}-mode")}
        if not caps.semantic:
            widgets["mode"].props("disable")
        widgets["group"] = theme.segmented(
            GROUPS, "or" if settings.get("group") == "or" else "and"
        ).mark(f"{marker}-group")
        with (
            ui.row()
            .classes("items-center gap-3")
            .bind_visibility_from(widgets["mode"], "value", value="hybrid")
        ):
            method = settings.get("method")
            widgets["method"] = theme.segmented(METHODS, method if method in METHODS else "rrf")
            row, widgets["alpha"] = weight_slider(settings.get("alpha", 0.5))
            row.bind_visibility_from(widgets["method"], "value", value="weighted")
            widgets["rerank"] = ui.checkbox("Reranking", value=bool(settings.get("rerank", False)))
            widgets["rerank"].set_visibility(caps.rerank)
    return widgets


def strategy_request(text: str, widgets: dict[str, Any]) -> QueryRequest:
    """Return the request the controls of :func:`strategy` describe."""
    alpha = widgets["alpha"].value
    return QueryRequest(
        text=text,
        mode=widgets["mode"].value,
        group=widgets["group"].value,
        method=widgets["method"].value,
        alpha=float(alpha if alpha is not None else 0.5),
        rerank=bool(widgets["rerank"].value),
    )
