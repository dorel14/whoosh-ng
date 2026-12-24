"""Démo du thème whoosh-ng : python demo.py puis http://localhost:8080"""

from nicegui import ui

from whoosh_ng_studio import theme as wt

wt.apply()

DOCS = [
    {"id": 1, "title": "whoosh-ng-vector", "meta": "Plugin · modifié le 12/12/2026", "score": 0.94},
    {
        "id": 2,
        "title": "Recherche vectorielle hybride",
        "meta": "Documentation · 03/12/2026",
        "score": 0.81,
    },
    {"id": 3, "title": "VectorProvider", "meta": "Provider · 28/11/2026", "score": 0.77},
    {"id": 4, "title": "Analyzer français", "meta": "Plugin · 02/12/2026", "score": 0.72},
]
QUERIES = [
    "vector search",
    "vectorisation des documents",
    "vector store sqlite",
    "versionnement de l’index",
    "facettes par date",
    "analyzer français",
]
RECENT = ["index incrémental", "analyzer français"]


async def suggest(q: str) -> dict:
    """Ici, appeler whoosh-ng : complétion sur le champ title et top 3 de la recherche."""
    ql = q.lower()
    return {
        "queries": [t for t in QUERIES if ql in t.lower()],
        "results": [d for d in DOCS if ql in d["title"].lower()],
    }


TYPES = [
    ("Plugin", 1284),
    ("Provider", 642),
    ("Middleware", 318),
    ("Analyzer", 0),
    ("Storage", 97),
    ("Scorer", 56),
    ("Tokenizer", 41),
]


@ui.page("/")
def index():
    recent = list(RECENT)  # une copie par session : « oublier » ne touche pas les autres
    state = {
        "types": {"Plugin"},
        "modified": {"from": "2024-01-01", "to": "2026-12-15", "preset": "custom"},
        "published": None,
        "size": {"min": 120, "max": 480},
    }

    def set_type(value, checked):
        (state["types"].add if checked else state["types"].discard)(value)
        facets.refresh()

    def set_modified(v):
        state["modified"] = v
        facets.refresh()

    def set_published(v):
        state["published"] = v
        facets.refresh()

    def set_size(v):
        state["size"] = v
        facets.refresh()

    def remove(key):
        if key.startswith("type:"):
            state["types"].discard(key[5:])
        else:
            state[key] = None
        facets.refresh()

    def clear():
        state.update(types=set(), modified=None, published=None, size=None)
        facets.refresh()

    wt.header()
    with ui.row().classes("w-full max-w-6xl mx-auto p-8 gap-8 no-wrap items-start"):

        @ui.refreshable
        def facets():
            active = [(f"type:{t}", f"Type : {t}") for t in sorted(state["types"])]
            if state["size"]:
                sz = state["size"]
                active.append(("size", f"Taille : {sz['min']:g} – {sz['max']:g} Ko"))
            if state["modified"]:
                m = state["modified"]
                active.append(
                    ("modified", f"Modifié : {wt.fr_date(m['from'])} – {wt.fr_date(m['to'])}")
                )
            if state["published"]:
                active.append(("published", f"Publié le : {wt.fr_date(state['published'])}"))
            with wt.facets_panel():
                wt.active_filters(active, on_remove=remove, on_clear=clear)
                wt.terms_facet("Type", TYPES, state["types"], on_change=set_type)
                wt.range_facet(
                    "Taille",
                    0,
                    1000,
                    state["size"],
                    on_change=set_size,
                    step=10,
                    unit="Ko",
                    count=842,
                    buckets=[
                        12,
                        28,
                        64,
                        96,
                        138,
                        172,
                        150,
                        121,
                        98,
                        74,
                        61,
                        48,
                        40,
                        33,
                        27,
                        22,
                        18,
                        14,
                        10,
                        7,
                    ],
                )
                wt.date_range_facet(
                    "Modifié",
                    state["modified"],
                    on_change=set_modified,
                    counts={"7d": 38, "30d": 164, "year": 412, "custom": 1106},
                )
                wt.date_facet("Publié le", state["published"], on_change=set_published)

        facets()

        with ui.column().classes("flex-1 gap-6"):
            wt.eyebrow("Recherche")
            ui.label("Recherche full-text et vectorielle").classes("h2")
            wt.search_suggest(
                suggest,
                on_search=lambda q: ui.notify(f"Recherche : {q}"),
                on_open=lambda d: ui.notify(f"Ouvrir : {d['title']}"),
                recent=recent,
                on_forget=recent.remove,
            )
            ui.label("1 284 résultats").classes("body-sm text-muted")
            for title in ["whoosh-ng-plugin-fr", "whoosh-ng-vector", "whoosh-ng-sqlite"]:
                with ui.card().classes("w-full p-6 gap-2"):
                    ui.label(title).classes("h4")
                    ui.label("Plugin · modifié le 12/12/2026").classes("caption text-muted")
            with ui.card().classes("w-full p-6 gap-4"):
                ui.label("Démarrage rapide").classes("h4")
                wt.code_block(
                    "from whoosh_modern import SearchApplication, SQLSource\n"
                    "from whoosh_modern.storage import FileStorage\n\n"
                    "app = SearchApplication(\n"
                    "    source=SQLSource(\n"
                    '        query="SELECT * FROM docs", connection=db, allow_free_query=True\n'
                    "    ),\n"
                    '    storage=FileStorage("indexdir"),\n'
                    ")\n"
                    "app.build()\n"
                    'results = app.search("python search engine")'
                )
                with ui.row().classes("gap-2"):
                    wt.primary_button("Installer")
                    wt.secondary_button("Documentation")


ui.run(dark=True, title="whoosh-ng", reload=False, show=False)
