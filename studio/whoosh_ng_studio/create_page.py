"""Search Studio pages that create a dataset from a file, a table or an API, or change one.

One page, three steps that appear in turn: the data, its fields, the name.
Every step stays on the page, so going back loses nothing. The
:class:`~whoosh_ng_studio.workspace.Workspace` reads the file and proposes the
fields; the page only lets the user change them. ``/dataset/NAME/edit`` is the
same page, filled with what the dataset already says.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from nicegui import events, run, ui

from whoosh_modern.analysis.structured import get_registry
from whoosh_modern.datasets import Dataset, FieldMapping, MappingSpec, SourceRef
from whoosh_modern.datasets.mapping import (
    LANGUAGE_ANALYZERS,
    component_field,
    composed_id,
    identifier_field,
    is_identifier,
)
from whoosh_modern.datasets.propose import SourcePreview, keep_choices, set_role
from whoosh_modern.discovery import FieldReport, check_key
from whoosh_modern.sync import SyncCounters, SyncRun
from whoosh_ng_studio import theme
from whoosh_ng_studio.api_choice import ApiChoice
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.code_form import MAX_EXAMPLES, CodeForm
from whoosh_ng_studio.components import LANGUAGES, cell, show_error, url
from whoosh_ng_studio.query import fold_accents

__all__ = ["create_page", "edit_page", "slug"]

logger = logging.getLogger(__name__)

#: What a field is used for, in the order offered.
ROLES = {
    "text": "Texte",
    "keyword": "Valeurs (facette)",
    "numeric": "Nombre",
    "date": "Date",
    "boolean": "Vrai / faux",
    "stored": "Affiché seulement",
    "exclude": "Ignoré",
}
#: Structured identifiers: analyzer -> what the user reads.
IDENTIFIERS = {
    "email": "Adresse e-mail",
    "url": "Adresse web",
    "phone": "Téléphone",
    "gtin": "Code produit (EAN)",
    "postal_code": "Code postal",
    "sscc": "Palette (SSCC)",
    "gs1": "Code-barres GS1-128",
    "uuid": "UUID",
    "ip": "Adresse IP",
    "sku": "Référence produit",
    "siren": "SIREN",
    "siret": "SIRET",
    "vat": "N° de TVA",
    "iban": "IBAN (donnée sensible)",
    "nir": "N° de sécurité sociale (donnée sensible)",
    "incoterm": "Incoterm",
    "customs_code": "Code douanier (SH, NC, TARIC)",
    "eori": "N° EORI",
    "mrn": "Déclaration en douane (MRN)",
    "container": "Conteneur",
    "isbn": "ISBN",
    "issn": "ISSN",
    "isrc": "ISRC",
    "vin": "N° de châssis (VIN)",
}
#: Choice that opens the description of a new code.
_NEW_CODE = "+code"
#: Part of an identifier offered as a facet.
_PARTS = {
    "domain": "Facette par domaine",
    "area": "Facette par département ou zone",
    "country": "Facette par pays",
    "siren": "Facette par entreprise",
    "rule": "Facette par règle",
    "chapter": "Facette par chapitre",
    "year": "Facette par année",
    "owner": "Facette par propriétaire",
    "wmi": "Facette par constructeur",
}
#: Option of an identifier that is a country.
_COUNTRY_OPTIONS = {"phone": "region", "postal_code": "country"}
_COUNTRIES = {
    "FR": "France",
    "BE": "Belgique",
    "CH": "Suisse",
    "LU": "Luxembourg",
    "DE": "Allemagne",
    "ES": "Espagne",
    "IT": "Italie",
    "NL": "Pays-Bas",
    "PT": "Portugal",
    "GB": "Royaume-Uni",
    "US": "États-Unis",
    "CA": "Canada",
}
_KINDS = {
    "string": "texte",
    "int": "nombre entier",
    "float": "nombre",
    "bool": "vrai / faux",
    "date": "date",
    "datetime": "date et heure",
    "json": "données imbriquées",
    "mixed": "types mélangés",
    "binary": "données binaires",
    "null": "toujours vide",
}
_DELIMITERS = {
    "auto": "Automatique",
    ",": "Virgule",
    ";": "Point-virgule",
    "\t": "Tabulation",
    "|": "Barre",
}
_ENCODINGS = {
    "": "Automatique",
    "utf-8": "UTF-8",
    "cp1252": "Windows (1252)",
    "iso-8859-15": "ISO 8859-15",
}
_DATES = {
    "": "AAAA-MM-JJ",
    "%d/%m/%Y": "JJ/MM/AAAA",
    "%m/%d/%Y": "MM/JJ/AAAA",
    "%d.%m.%Y": "JJ.MM.AAAA",
}
#: Language of texts that do not share one: each field keeps its analyzer.
_KEEP = "="
#: Rows shown as a preview.
PREVIEW_ROWS = 5
_ISSUES = {
    "empty_mapping": "Gardez au moins un champ.",
    "duplicate_target": "Deux champs ont le même nom.",
    "id_not_in_mapping": "Choisissez l'identifiant de chaque ligne.",
    "multiple_ids": "Un seul champ peut être l'identifiant.",
}


def slug(text: str) -> str:
    """Return ``text`` as a dataset name: lowercase letters, digits and dashes."""
    plain = fold_accents(text).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:64].strip("-")


def _table_name(schema: str | None, table: str) -> str:
    return f"{schema}.{table}" if schema else table


def _count(number: int, what: str) -> str:
    """Return ``"1 ligne refusée"`` or ``"2 lignes refusées"``: what comes before ":" agrees."""
    if number > 1:
        head, colon, tail = what.partition(" :")
        words = [
            word + "s"
            if word in ("document", "ligne", "valeur", "refusée", "illisible", "laissée")
            else word
            for word in head.split(" ")
        ]
        what = " ".join(words) + colon + tail
    return f"{theme.fr_count(number)} {what}"


def create_page(backend: StudioBackend) -> None:
    """Create a dataset and its index from a file, a database table or a web API."""
    with theme.page():
        theme.page_head("Nouveau dataset", back=("Tous les datasets", "/datasets"))
        if backend.workspace is None:
            theme.empty(
                "La création est désactivée. Lancez « whoosh-ng-studio --workspace DOSSIER » : "
                "Studio y rangera les fichiers et les index."
            ).mark("create-off")
            return
        _DatasetForm(backend, backend.workspace)


def edit_page(backend: StudioBackend, name: str) -> None:
    """Change the fields or the file of dataset ``name``, then index it again."""
    with theme.page():
        theme.page_head(f"Modifier « {name} »", back=("Retour au dataset", url("dataset", name)))
        if backend.workspace is None or not backend.can_change(name):
            theme.empty(
                f"« {name} » ne peut pas être modifié ici : il n'existe pas, ou n'a pas été créé "
                "dans ce Studio."
            ).mark("edit-off")
            return
        _DatasetForm(backend, backend.workspace, backend.dataset(name))


class _DatasetForm:
    """State and widgets of one open page; ``dataset`` is the one to change, if any."""

    def __init__(
        self, backend: StudioBackend, workspace: Any, dataset: Dataset | None = None
    ) -> None:
        self.backend = backend
        self.workspace = workspace
        self.dataset = dataset
        self.path: Path | None = None
        self.label = ""  # what is being read: a file or a table
        self.source: SourcePreview | None = None
        self.fields: list[FieldMapping] = []
        self.counters: SyncCounters | None = None
        self.busy = False
        remote = dataset is not None and "path" not in dataset.source_ref.options
        with theme.section("1. Données"):
            kinds = {"file": "Fichier"}
            if workspace.connections:
                kinds["table"] = "Base de données"
            if workspace.apis:
                kinds["api"] = "API web"
            if dataset is None and len(kinds) > 1:
                theme.segmented(
                    kinds,
                    "file",
                    on_change=lambda e: self._origin(e.value),
                ).mark("origin")
            self.origin = ui.column().classes("w-full gap-3")
            with self.origin:
                if not remote:
                    self._file()
            self.origin.set_visibility(not remote)
            self.settings = ui.element("div").classes("wng-bar").mark("settings")
            self.feedback = ui.column().classes("w-full gap-2")
        self.fields_box = ui.column().classes("w-full gap-6 items-stretch")
        if dataset is not None:
            ref = dataset.source_ref
            if ref.options.get("path"):
                self.path = Path(ref.options["path"])
                self.label = self.path.name
            elif "table" in ref.options:
                self.label = _table_name(ref.options.get("schema"), ref.options["table"])
            else:
                self.label = str(ref.options.get("url", ref.connector)).rpartition("/")[2]
            ui.timer(0, lambda: self._show(lambda: ref, ref.options), once=True)

    # -- 1. data -------------------------------------------------------------------------

    async def _origin(self, kind: str) -> None:
        """Show how to choose a file, or a table; forget what was chosen before."""
        if self.path is not None:
            self.workspace.discard(self.path)
        self.path = self.source = None
        for box in (self.origin, self.settings, self.feedback, self.fields_box):
            box.clear()
        with self.origin:
            if kind == "file":
                self._file()
            elif kind == "table":
                await self._database()
            else:
                ApiChoice(self)

    async def _database(self) -> None:
        names = list(self.workspace.connections)
        ui.label("Une table, lue sans jamais y écrire.").classes("body-sm text-muted")
        with ui.element("div").classes("wng-bar"):
            picker = theme.select(
                names, "Base", value=names[0], on_change=lambda: self._tables(picker.value, tables)
            )
            picker.classes("min-w-48").mark("connection")
            tables = theme.select({}, "Table", with_input=True)
            tables.classes("min-w-72").mark("table")

            async def chosen() -> None:
                if tables.value is None:
                    return
                schema, _, table = tables.value.rpartition(".")
                self.label = tables.value
                await self._show(
                    lambda: self.workspace.table_ref(picker.value, table, schema or None), None
                )

            tables.on_value_change(chosen)
        await self._tables(picker.value, tables)

    async def _tables(self, connection: str, tables: ui.select) -> None:
        """Offer the tables of ``connection``."""
        self.source = None
        self.feedback.clear()
        self.fields_box.clear()
        tables.set_options({}, value=None)
        tables.props("loading")
        try:
            found = await run.io_bound(self.workspace.tables, connection)
        except Exception as exc:  # no driver, no server, no such variable
            self._fail("Impossible de lire cette base", exc)
            return
        finally:
            tables.props(remove="loading")
        names = [_table_name(schema, table) for schema, table in found]
        tables.set_options({name: name for name in names}, value=None)
        if not names:
            with self.feedback:
                theme.empty("Aucune table dans cette base.").mark("no-tables")

    def _file(self) -> None:
        suffixes = [s for info in self.workspace.file_connectors() for s in info.suffixes]
        ui.label(f"Un tableau de données : {', '.join(suffixes)}.").classes("body-sm text-muted")
        ui.upload(
            label="Déposez un fichier ici, ou cliquez sur +"
            if self.dataset is None
            else "Pour remplacer les données, déposez un autre fichier",
            max_files=1,
            max_file_size=self.workspace.max_upload,
            auto_upload=True,
            on_upload=self._uploaded,
            on_rejected=lambda: ui.notify("Fichier refusé : type ou taille.", type="warning"),
        ).props(f'flat accept="{",".join(suffixes)}"').classes("wng-upload").mark("upload")
        if self.workspace.source_roots:
            with ui.element("div").classes("wng-bar"):
                box = (
                    theme.search_field("ou le chemin d'un fichier du serveur")
                    .classes("wng-bar__query")
                    .mark("server-path")
                )

                async def use() -> None:
                    try:
                        path = self.workspace.server_path(box.value or "")
                    except ValueError as exc:
                        self._fail("Fichier refusé", exc)
                        return
                    await self._read(path)

                box.on("keydown.enter", use)
                theme.secondary_button("Lire", on_click=use).mark("use-path")

    async def _uploaded(self, event: events.UploadEventArguments) -> None:
        try:
            path = self.workspace.upload_path(event.file.name)
        except ValueError as exc:
            self._fail("Fichier refusé", exc)
            return
        await event.file.save(path)
        previous = self.path
        await self._read(path)
        if previous is not None:
            self.workspace.discard(previous)

    def _fail(self, message: str, exc: Exception) -> None:
        self.feedback.clear()
        with self.feedback:
            show_error(message, exc)

    def _busy(self) -> None:
        """Forget what was read, and show that something is being read."""
        self.source = None
        self.feedback.clear()
        self.fields_box.clear()
        with self.feedback:
            ui.spinner()

    async def _read(self, path: Path, **settings: Any) -> None:
        """Read a sample of the file and show its fields."""
        self.path, self.label = path, path.name
        kept: dict[str, Any] = {}
        if self.dataset is not None:  # options that do not depend on the file itself
            own = ("path", "encoding", "delimiter")
            kept = {k: v for k, v in self.dataset.source_ref.options.items() if k not in own}
        await self._show(
            lambda: self.workspace.source_ref(path, **{**kept, **settings}),
            None if settings else kept,
        )

    async def _show(
        self, make_ref: Callable[[], SourceRef], settings: dict[str, Any] | None
    ) -> None:
        """Read a sample of a source and show its fields.

        Args:
            make_ref: Returns the source; called outside the event loop.
            settings: Values of the reading settings to offer, or ``None`` to
                leave those on the page.
        """
        self._busy()
        try:
            ref = await run.io_bound(make_ref)
            if settings is not None:
                self._reading_options(ref, settings)
            source = await run.io_bound(self.workspace.preview, ref)
        except Exception as exc:  # whatever an unreadable file raises
            self._fail("Lecture impossible", exc)
            return
        self.source = source
        mapping = source.mapping
        if self.dataset is not None:
            mapping = keep_choices(mapping, self.dataset.mapping)
        self._split_id(mapping)
        self.feedback.clear()
        with self.feedback:
            ui.label(
                f"{self.label} : {len(self.fields)} champs, "
                f"décrits à partir de {theme.fr_count(source.report.rows_seen)} lignes."
            ).classes("body-sm").mark("file-read")
            self._differences()
        with self.fields_box:
            with theme.section("2. Champs"):
                self._preview()
                self._mapping()
            with theme.section("3. Nom et création" if self.dataset is None else "3. Enregistrer"):
                self._creation()

    def _split_id(self, mapping: MappingSpec) -> None:
        """Keep the identifier of ``mapping`` apart: it may be made of several fields."""
        assert self.source is not None
        plain = MappingSpec.from_report(self.source.report, ()).fields
        natural = {field.source: field for field in plain if not field.component}
        self.fields, self.id_columns, self.id_target = [], [], "id"
        self.facets: dict[str, FieldMapping] = {}  # by source field
        for field in mapping.fields:
            if field.parts:
                self.id_columns, self.id_target = list(field.parts), field.target
                continue
            if field.component:
                self.facets[field.source] = field
                continue
            if field.role == "id":
                self.id_columns = [field.source]
                field = replace(natural[field.source], target=field.target)
                if not is_identifier(field.analyzer):
                    kind = self.source.report.field(field.source).normalized_type
                    field = set_role(field, field.role, kind)
            self.fields.append(field)

    def _with_id(self) -> list[FieldMapping]:
        """Return the fields with the chosen identifier."""
        assert self.source is not None
        facets = [f for f in self.facets.values() if self._identifier_of(f.source)]
        if len(self.id_columns) > 1:
            composed = composed_id(self.id_columns, [f.target for f in self.fields])
            if self.id_target not in {f.target for f in self.fields}:
                composed = replace(composed, target=self.id_target)
            return [*self.fields, *facets, composed]
        return [
            set_role(f, "id", self.source.report.field(f.source).normalized_type)
            if f.source in self.id_columns
            else f
            for f in self.fields
        ] + facets

    def _identifier_of(self, source: str) -> str | None:
        """Return the structured identifier that a source field is read as, if any."""
        field = next(f for f in self.fields if f.source == source)
        return field.analyzer if is_identifier(field.analyzer) else None

    def _differences(self) -> None:
        """Say which columns the dataset gains and loses with this file."""
        if self.dataset is None:
            return
        before = {f.source for f in self.dataset.mapping.fields if not f.parts}
        now = {f.source for f in self.fields}
        for names, text, marker in (
            (before - now, "Absents de la source, ces champs seront supprimés", "lost"),
            (now - before, "Nouveaux champs", "gained"),
        ):
            if names:
                ui.label(f"{text} : {', '.join(sorted(names))}.").classes(
                    "body-sm text-warning"
                ).mark(marker)

    def _reading_options(self, ref: SourceRef, settings: dict[str, Any]) -> None:
        """Offer the settings that a file may need, when its connector has them."""
        self.settings.clear()
        with self.settings:
            choices: dict[str, Any] = {}
            for key, options, label in (
                ("delimiter", _DELIMITERS, "Séparateur"),
                ("encoding", _ENCODINGS, "Encodage"),
                ("date_format", _DATES, "Dates"),
            ):
                if key == "date_format" and "infer_types" not in ref.options:
                    continue
                if key != "date_format" and key not in ref.options:
                    continue
                value = settings.get(key, "")
                if value not in options:
                    value = "auto" if key == "delimiter" else ""
                choices[key] = (
                    theme.select(options, label, value=value)
                    .classes("min-w-40")
                    .mark(f"setting-{key}")
                )

            async def again() -> None:
                assert self.path is not None
                chosen = {key: widget.value or None for key, widget in choices.items()}
                await self._read(self.path, **chosen)

            for widget in choices.values():
                widget.on_value_change(again)

    # -- 2. fields -----------------------------------------------------------------------

    def _preview(self) -> None:
        assert self.source is not None
        names = [field.name for field in self.source.report.fields]
        rows = [
            {
                "row": i,
                **{
                    f"c{n}": cell("" if row.get(name) is None else row[name])
                    for n, name in enumerate(names)
                },
            }
            for i, row in enumerate(self.source.rows[:PREVIEW_ROWS])
        ]
        theme.table([(f"c{n}", name) for n, name in enumerate(names)], rows, "row").mark("preview")

    def _mapping(self) -> None:
        assert self.source is not None
        self._identifier()
        self.role_widgets: dict[str, tuple[ui.select, ui.label]] = {}
        self.part_boxes: dict[str, ui.element] = {}
        ui.label(
            "« Texte » se cherche mot à mot. « Valeurs » sert de filtre ; plusieurs valeurs se "
            "séparent par des virgules. Une adresse, un téléphone ou un code se retrouve quelle "
            "que soit son écriture, et garde ses zéros."
        ).classes("body-sm text-muted")
        self._country()
        with ui.element("div").classes("wng-fields").mark("fields"):
            for title in ("Champ d'origine", "Exemples", "Utilisation", "Nom dans l'index"):
                ui.label(title).classes("label")
            for position, report in enumerate(self.source.report.fields):
                self._field_row(position, report)
        self._check_id()

    def _field_row(self, position: int, report: FieldReport) -> None:
        field = self.fields[position]
        with ui.column().classes("gap-0 min-w-0"):
            ui.label(report.name).classes("body-sm break-all")
            empty = f", vide {report.null_rate:.0%}" if report.null_rate else ""
            kind = _KINDS.get(report.normalized_type, report.normalized_type)
            ui.label(f"{kind}{empty}").classes("caption text-muted")
        ui.label(" · ".join(report.examples[:3])).classes("caption text-muted wng-clip")

        def change_role(event: Any) -> None:
            current = self.fields[position]
            if event.value == _NEW_CODE:
                used = current.analyzer if is_identifier(current.analyzer) else current.role
                role.value = used  # until the code is described
                self._describe_code(report.name)
                return
            if event.value == (current.analyzer or current.role):
                return
            if is_identifier(event.value):
                self.fields[position] = identifier_field(
                    current, event.value, self._country_option(event.value)
                )
            else:
                self.fields[position] = set_role(current, event.value, report.normalized_type)
            self._show_parts(report.name)

        def rename(event: Any) -> None:
            name = (event.value or "").strip() or field.target
            self.fields[position] = replace(self.fields[position], target=name)

        used = field.analyzer if is_identifier(field.analyzer) else field.role
        roles = self._roles()
        if used not in roles:
            roles |= {used: used}
        with ui.element("div"):  # one cell: the role, or what replaces it
            role = ui.select(roles, value=used, on_change=change_role).props(
                "outlined dense options-dense"
            )
            fixed = ui.label("Identifiant").classes("body-sm")
            self.part_boxes[report.name] = ui.element("div")
        self.role_widgets[report.name] = (role, fixed)
        self._show_parts(report.name)
        kind = report.logical_type
        if kind and field.role == "exclude" and get_registry().is_sensitive(kind):
            with self.part_boxes[report.name]:
                ui.label("Donnée sensible : ignorée, sauf si vous la choisissez.").classes(
                    "caption text-muted"
                )
        role.mark(f"role-{report.name}").props["aria-label"] = f"Utilisation de {report.name}"
        target = ui.input(value=field.target, on_change=rename).props("outlined dense")
        target.mark(f"target-{report.name}").props["aria-label"] = f"Nom de {report.name}"

    def _roles(self) -> dict[str, str]:
        """Return the uses of a field, a code to describe included."""
        return ROLES | self._identifiers() | {_NEW_CODE: "Décrire un nouveau code…"}

    def _describe_code(self, name: str) -> None:
        """Describe the code that the column ``name`` holds, then use it for this column."""
        assert self.source is not None
        values = dict.fromkeys(
            str(row[name]) for row in self.source.rows if row.get(name) not in (None, "")
        )

        def saved(definition: dict[str, Any]) -> None:
            dialog.close()
            for role, _ in self.role_widgets.values():
                role.set_options(self._roles(), value=role.value)
            self.role_widgets[name][0].value = definition["name"]

        with ui.dialog() as dialog, ui.card().classes("gap-4 w-full max-w-5xl").mark("code-dialog"):
            ui.label(f"Décrire le code de « {name} »").classes("h4")
            CodeForm(
                self.workspace.codes,
                examples=list(values)[:MAX_EXAMPLES],
                label=name.replace("_", " ").capitalize(),
                on_saved=saved,
                on_cancel=dialog.close,
            )
        dialog.open()

    @staticmethod
    def _identifiers() -> dict[str, str]:
        """Return the identifiers on offer, those of plugins included.

        Phone numbers need an optional package, and ``custom`` a definition.
        """
        registry = get_registry()
        hidden = {"custom"} if find_spec("phonenumbers") is not None else {"custom", "phone"}
        labels = {
            name: IDENTIFIERS.get(name) or (registry.definition(name) or {}).get("label") or name
            for name in registry.list()
            if name not in hidden
        }
        return dict(sorted(labels.items(), key=lambda item: item[1].casefold()))

    def _country_option(self, name: str) -> dict[str, str]:
        option = _COUNTRY_OPTIONS.get(name)
        return {option: self.country.value or "FR"} if option else {}

    def _show_parts(self, source: str) -> None:
        """Offer the facet that the identifier in ``source`` gives, and the country if needed."""
        box = self.part_boxes[source]
        box.clear()
        name = self._identifier_of(source)
        part = get_registry().facet(name) if name else ""
        if part:

            def changed(event: Any) -> None:
                if event.value:
                    field = next(f for f in self.fields if f.source == source)
                    taken = {f.target for f in (*self.fields, *self.facets.values())}
                    target, number = f"{field.target}_{part}", 2
                    while target in taken:
                        target, number = f"{field.target}_{part}_{number}", number + 1
                    self.facets[source] = component_field(field, part, target)
                else:
                    self.facets.pop(source, None)

            kept = self.facets.get(source)
            if kept is not None and kept.analyzer != name:
                del self.facets[source]
                kept = None
            with box:
                ui.checkbox(
                    _PARTS.get(part, f"Facette par {part}"),
                    value=kept is not None,
                    on_change=changed,
                ).props("dense").classes("caption").mark(f"part-{source}")
        needed = any(self._identifier_of(f.source) in _COUNTRY_OPTIONS for f in self.fields)
        self.country_row.set_visibility(needed)

    def _country(self) -> None:
        """Let the user say where national phone numbers and postal codes come from."""
        found = [
            value
            for field in self.fields
            for key, value in field.analyzer_options.items()
            if key == _COUNTRY_OPTIONS.get(field.analyzer or "")
        ]
        value = found[0] if found else "FR"
        self.country_row = ui.element("div").classes("wng-bar")
        with self.country_row:
            self.country = theme.select(
                _COUNTRIES | ({} if value in _COUNTRIES else {value: value}),
                "Pays des téléphones et codes postaux",
                value=value,
            )
            self.country.classes("min-w-72").mark("country")

    def _identifier(self) -> None:
        """Let the user choose the columns that tell the rows apart."""
        assert self.source is not None
        names = [field.name for field in self.source.report.fields]

        def changed(event: Any) -> None:
            self.id_columns = [name for name in event.value or () if name in names]
            self._check_id()

        ui.label("Identifiant de chaque ligne").classes("label")
        with ui.element("div").classes("wng-bar"):
            theme.select(
                names,
                "Une colonne, ou plusieurs ensemble",
                value=self.id_columns,
                multiple=True,
                on_change=changed,
            ).props("use-chips").classes("min-w-72").mark("id-columns")
        self.id_state = ui.label().classes("body-sm").mark("id-state")

    def _check_id(self) -> None:
        """Say how well the chosen columns identify the rows of the sample."""
        assert self.source is not None
        single = self.id_columns[0] if len(self.id_columns) == 1 else None
        for name, (role, fixed) in self.role_widgets.items():
            role.set_visibility(name != single)
            fixed.set_visibility(name == single)
        text, good = self._id_message()
        self.id_state.set_text(text)
        self.id_state.classes(
            add="text-positive" if good else "text-warning",
            remove="text-warning" if good else "text-positive",
        )

    def _id_message(self) -> tuple[str, bool]:
        assert self.source is not None
        report, columns = self.source.report, self.id_columns
        if not columns:
            return (
                "Studio n'a pas trouvé d'identifiant. Choisissez les colonnes qui, ensemble, "
                "distinguent deux lignes."
                if not report.key_candidates
                else _ISSUES["id_not_in_mapping"]
            ), False
        if report.is_declared_key(columns):
            return "C'est une clé de la table : deux lignes n'ont jamais la même valeur.", True
        check = check_key(self.source.rows, columns)
        total = theme.fr_count(len(self.source.rows))
        problems = []
        if check.repeated:
            problems.append(
                f"{_count(check.repeated, 'ligne')} sur {total} "
                f"{'ont' if check.repeated > 1 else 'a'} un identifiant déjà vu : seule la "
                "dernière ligne sera gardée."
            )
        if check.empty:
            problems.append(f"{_count(check.empty, 'ligne')} sans identifiant : refusée(s).")
        if problems:
            return " ".join([*problems, "Ajoutez ou changez une colonne."]), False
        sure = (
            "Toutes les lignes seront vérifiées avant l'indexation."
            if self._needs_key()
            else "Vérifiez que c'est bien ce qui distingue deux lignes."
        )
        return f"Unique sur les {total} lignes lues. {sure}", True

    def _needs_key(self) -> bool:
        """Tell whether the source is a table that declares no key."""
        assert self.source is not None
        return "table" in self.source.source_ref.options and not self.source.report.declared_keys

    # -- 3. creation ---------------------------------------------------------------------

    def _creation(self) -> None:
        languages = {"": "Aucune (mots exacts)"}
        languages |= {code: LANGUAGES[code] for code in LANGUAGE_ANALYZERS}
        before = self.dataset.mapping.fields if self.dataset is not None else ()
        used = {
            f.analyzer or "" for f in before if f.role == "text" and not is_identifier(f.analyzer)
        } or {""}
        language = used.pop() if len(used) == 1 else _KEEP
        if language not in languages:
            language = _KEEP
            languages = {_KEEP: "Inchangée"} | languages
        with ui.element("div").classes("wng-bar"):
            if self.dataset is None:
                stem = self.path.stem if self.path is not None else self.label.rpartition(".")[2]
                stem = stem.partition("?")[0]
                self.name = (
                    ui.input("Nom du dataset", value=slug(stem))
                    .props("outlined dense stack-label")
                    .classes("min-w-64")
                    .mark("name")
                )
            self.language = (
                theme.select(languages, "Langue des textes", value=language)
                .classes("min-w-48")
                .mark("language")
            )
            self._changes_field()
            label = "Créer et indexer" if self.dataset is None else "Enregistrer et réindexer"
            self.button = theme.primary_button(label, on_click=self._save)
            self.button.mark("create" if self.dataset is None else "save")
        ui.label(
            "Avec une langue, « chaises » trouve aussi « chaise », et les accents sont facultatifs."
            + ("" if self.dataset is None else " La recherche reste possible pendant l'indexation.")
        ).classes("caption text-muted")
        self.result = ui.column().classes("w-full gap-2")

    def _changes_field(self) -> None:
        """For a table, offer the column that tells which rows changed."""
        assert self.source is not None
        self.changes = None
        if "table" not in self.source.source_ref.options:
            return
        names = {
            f.name: f.name
            for f in self.source.report.fields
            if f.normalized_type in ("date", "datetime", "int")
        }
        current = self.source.source_ref.options.get("incremental_field", "")
        self.changes = (
            theme.select(
                {"": "Aucune"} | names,
                "Date de modification",
                value=current if current in names else "",
            )
            .classes("min-w-48")
            .mark("changes")
        )
        self.changes.tooltip(
            "Colonne qui augmente à chaque modification d'une ligne : la synchronisation "
            "incrémentale ne lit alors que les nouveautés."
        )

    def _source_ref(self) -> SourceRef:
        assert self.source is not None
        ref = self.source.source_ref
        if self.changes is None:
            return ref
        own = ("incremental_field", "key_columns")
        options = {k: v for k, v in ref.options.items() if k not in own}
        if self.changes.value:
            options["incremental_field"] = self.changes.value
        if self._needs_key():
            options["key_columns"] = list(self.id_columns)
        return replace(ref, options=options)

    def _dataset(self) -> Dataset:
        """Build the dataset from the page.

        Raises:
            ValueError: With a message for the user, if something is missing.
        """
        assert self.source is not None
        name = (self.name.value or "").strip() if self.dataset is None else self.dataset.name
        if self.dataset is None and (not name or slug(name) != name.replace("_", "-").strip("-")):
            raise ValueError("le nom n'accepte que des minuscules sans accent, chiffres et tirets")
        bad = [f.target for f in self.fields if not re.fullmatch(r"[^\W_]\w*", f.target)]
        if bad:
            raise ValueError(f"nom de champ refusé : {', '.join(bad)} (lettres, chiffres et _)")
        fields = [
            replace(f, analyzer_options={**f.analyzer_options, **self._country_option(f.analyzer)})
            if f.analyzer in _COUNTRY_OPTIONS
            else f
            for f in self._with_id()
        ]
        if self.language.value != _KEEP:
            language = self.language.value or None
            fields = [
                replace(f, analyzer=language)
                if f.role == "text" and not is_identifier(f.analyzer)
                else f
                for f in fields
            ]
        ids = [f.target for f in fields if f.role == "id"]
        dataset = replace(
            self.dataset or Dataset(name, self.source.source_ref, ""),
            source_ref=self._source_ref(),
            id_field=ids[0] if ids else "",
            mapping=MappingSpec(tuple(fields)),
        )
        issues = dataset.validate()
        if issues:
            messages = dict.fromkeys(_ISSUES.get(i.code, i.message) for i in issues)
            raise ValueError(" ".join(messages))
        return dataset

    async def _save(self) -> None:
        if self.busy:
            return
        self.result.clear()
        try:
            dataset = self._dataset()
        except ValueError as exc:
            with self.result:
                show_error("À corriger", exc)
            return
        self.busy, self.counters = True, None
        self.button.props("loading")
        with self.result:
            status = ui.label("Indexation…").classes("body-sm").mark("progress")
            timer = ui.timer(0.5, lambda: self._show_progress(status))
        try:
            act = (
                self.backend.create_dataset if self.dataset is None else self.backend.update_dataset
            )
            done = await run.io_bound(act, dataset, self._progress)
        except Exception as exc:  # the file or the index may fail in any way
            self.result.clear()
            with self.result:
                show_error(
                    "Création impossible, rien n'a été gardé"
                    if self.dataset is None
                    else "Modification impossible, le dataset est resté comme avant",
                    exc,
                )
            return
        finally:
            timer.cancel()
            self.busy = False
            self.button.props(remove="loading")
        self.button.disable()  # done: the same form would only be refused
        self.result.clear()
        with self.result:
            self._created(dataset.name, done)

    def _progress(self, counters: SyncCounters) -> None:
        self.counters = counters  # called from the indexing thread; the timer shows it

    def _show_progress(self, status: ui.label) -> None:
        if self.counters is not None:
            status.set_text(f"Indexation… {theme.fr_count(self.counters.read)} lignes lues")

    def _created(self, name: str, done: SyncRun) -> None:
        counters = done.counters
        # Not ``counters.created``: two rows of a batch may share an identifier.
        kept = next((s.doc_count for s in self.backend.indexes() if s.name == name), 0)
        ui.label(f"{_count(kept, 'document')} dans l'index « {name} ».").classes(
            "body text-positive"
        ).mark("created")
        for number, what, marker in (
            (
                counters.read - counters.errors - kept,
                "ligne de même identifiant qu'une autre : la dernière est gardée",
                "merged",
            ),
            (counters.errors, "ligne refusée", "rejected"),
            (counters.unreadable, "valeur illisible laissée de côté", "unreadable"),
        ):
            if number > 0:
                ui.label(f"{_count(number, what)}.").classes("body-sm text-warning").mark(marker)
        if counters.unreadable:
            ui.label("Les lignes de ces valeurs sont bien indexées.").classes("body-sm")
        samples = list(dict.fromkeys(done.error_samples))[:5]
        if samples:
            with ui.expansion("Détail (messages du moteur)").classes("w-full"):
                for message in samples:
                    ui.label(message).classes("caption text-muted")
        with ui.row().classes("items-center gap-3"):
            theme.primary_button(
                "Rechercher", on_click=lambda: ui.navigate.to(url("query", name))
            ).mark("go-query")
            theme.secondary_button(
                "Voir l'index", on_click=lambda: ui.navigate.to(url("index", name))
            )
