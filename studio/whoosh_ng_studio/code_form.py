"""Form that describes a code of the company, in a page or in a dialog.

Two ways to write the same description: *simple*, from examples and parts, and
*expert*, with the cleaning steps, the regular expressions and the JSON. The
engine does the rest: it proposes the parts
(:func:`~whoosh_modern.analysis.structured.sketch_from_examples`), checks the
description and stores it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from nicegui import ui

from whoosh_modern.analysis.structured import (
    CodePart,
    CodeSketch,
    CustomAnalyzer,
    DefinitionStore,
    sketch_from_definition,
    sketch_from_examples,
)
from whoosh_ng_studio import theme
from whoosh_ng_studio.components import cell
from whoosh_ng_studio.query import fold_accents

__all__ = ["MAX_EXAMPLES", "CodeForm", "code_name", "describe"]

#: Examples kept: more would not say more.
MAX_EXAMPLES = 50
#: Examples shown in the trial, the refused ones first.
SHOWN = 6

KINDS = {
    "fixed": "Texte fixe",
    "digits": "Chiffres",
    "letters": "Lettres",
    "alphanumeric": "Chiffres et lettres",
}
CHECKSUMS = {
    "": "Aucune",
    "luhn": "Luhn (SIREN, cartes)",
    "gs1": "GS1 (EAN, SSCC)",
    "mod97": "Modulo 97 (RIB, IBAN)",
}
CHARSETS = {
    "": "Tous les caractères",
    "digits": "Chiffres",
    "letters": "Lettres",
    "alphanumeric": "Chiffres et lettres",
}
#: Cleaning steps: label, then the label of each argument.
STEPS: dict[str, tuple[str, dict[str, str]]] = {
    "strip": ("Ôter les espaces autour", {}),
    "upper": ("Mettre en majuscules", {}),
    "lower": ("Mettre en minuscules", {}),
    "remove": ("Ôter des caractères", {"characters": "Caractères"}),
    "replace": ("Remplacer un texte", {"old": "Texte", "new": "Par"}),
    "remove_prefix": ("Ôter un préfixe", {"text": "Préfixe"}),
    "remove_suffix": ("Ôter un suffixe", {"text": "Suffixe"}),
    "add_prefix": ("Ajouter un préfixe", {"text": "Préfixe"}),
    "add_suffix": ("Ajouter un suffixe", {"text": "Suffixe"}),
    "zero_pad": ("Compléter par des zéros", {"length": "Longueur"}),
}
_REASONS = {
    "length": "longueur",
    "characters": "caractères",
    "format": "forme",
    "check_digit": "clé de contrôle",
    "empty": "vide",
    "too_long": "trop long",
}
#: What the engine says -> what the user reads.
_MESSAGES = (
    (r"no example", "Donnez au moins un exemple, fait de lettres et de chiffres."),
    (r"at least one part", "Ajoutez au moins une partie."),
    (r"two parts have the same name|redefinition of group", "Deux parties ont le même nom."),
    (r"a fixed part needs", "Un texte fixe contient des lettres ou des chiffres, sans séparateur."),
    (r"lengths of a part", "Les longueurs d'une partie ne conviennent pas."),
    (
        r"too many ways",
        "L'expression a trop de répétitions sans limite et pourrait bloquer la recherche. "
        "Donnez des longueurs : {1,10} au lieu de + ou *.",
    ),
    (r"^(pattern|component '(?P<n>.*)'): a regular", "Une expression régulière est vide."),
    (r"^(pattern|component .*?): (?P<why>.*)", "Expression régulière incorrecte : {why}."),
    (r"no component '(?P<n>.*?)'", "La partie « {n} » n'existe pas dans l'expression."),
    (r"^name:", "Le nom technique accepte des minuscules sans accent, des chiffres et _."),
    (r"^length:", "Les longueurs sont des nombres de 1 à 256."),
    (r"^operation '(?P<n>.*?)'", "Une étape du nettoyage est incomplète."),
    (r"already|exists", "Ce nom est déjà pris par un autre type de code."),
    (r"unknown key '(?P<n>.*?)'", "Clé inconnue dans le JSON : {n}."),
)


def code_name(text: str) -> str:
    """Return ``text`` as a technical name: ``N° de lot`` -> ``n_de_lot``."""
    plain = re.sub(r"[^a-z0-9]+", "_", fold_accents(text).lower()).strip("_")
    return (plain if plain[:1].isalpha() or not plain else f"c_{plain}")[:64].strip("_")


def explain(exc: Exception) -> str:
    """Return the reason of a refusal, in the words of the page."""
    text = str(exc)
    for pattern, message in _MESSAGES:
        if match := re.search(pattern, text):
            found = {k: v for k, v in match.groupdict().items() if v is not None}
            return message.format(**found) if "{1,10}" not in message else message
    return text


def describe(definition: dict[str, Any]) -> str:
    """Return the form of a code in a few words."""
    sketch = sketch_from_definition(definition)
    if sketch is None:
        return "Expression régulière" if "pattern" in definition else "Description avancée"
    words = {"digits": "chiffre{s}", "letters": "lettre{s}"}
    words["alphanumeric"] = "chiffre{s} ou lettre{s}"
    found = []
    for part in sketch.parts:
        if part.kind == "fixed":
            found.append(part.text)
            continue
        count = str(part.max) if part.min == part.max else f"{part.min} à {part.max}"
        found.append(f"{count} {words[part.kind].format(s='s' if part.max > 1 else '')}")
    return " + ".join(found)


def _choice(options: dict[str, str], value: str, on_change: Callable[[Any], None]) -> ui.select:
    """Return a list without a visible label, for the rows of a grid."""
    return ui.select(options, value=value, on_change=on_change).props(
        "outlined dense options-dense"
    )


class CodeForm:
    """State and widgets of one form.

    Args:
        store: Where descriptions are kept.
        examples: Values of the code, to start from.
        definition: The description to change; a new one if omitted.
        on_saved: Called with the description once it is saved.
        on_cancel: Shows a button that calls it.
        label: Name proposed for a new code.
    """

    def __init__(
        self,
        store: DefinitionStore,
        *,
        examples: Sequence[str] = (),
        definition: dict[str, Any] | None = None,
        on_saved: Callable[[dict[str, Any]], Any] | None = None,
        on_cancel: Callable[[], Any] | None = None,
        label: str = "",
    ) -> None:
        self.store = store
        self.editing = definition
        self.on_saved = on_saved
        self._offering = False
        self.sketch = CodeSketch(())
        self.data: dict[str, Any] = {k: v for k, v in (definition or {}).items() if k != "label"}
        self.touched = definition is not None  # the parts are the user's: do not guess again
        simple = sketch_from_definition(definition) if definition else None
        if simple is not None:
            self.sketch = simple
        self.mode = "simple" if definition is None or simple is not None else "expert"

        with ui.element("div").classes("wng-bar"):
            self.label = (
                ui.input(
                    "Nom du code",
                    value=(definition or {}).get("label")
                    or (definition or {}).get("name")
                    or label,
                    placeholder="Emplacement d'entrepôt",
                )
                .props("outlined dense stack-label")
                .classes("min-w-72")
                .mark("code-label")
            )
            self.modes = theme.segmented(
                {"simple": "Simple", "expert": "Expert"}, self.mode, on_change=self._change_mode
            ).mark("code-mode")
        self.examples = (
            ui.textarea(
                "Exemples, un par ligne",
                value="\n".join(list(dict.fromkeys(examples))[:MAX_EXAMPLES]),
                placeholder="WH-01 A-123\nWH-02 B-007\nWH-01 C-040",
                on_change=self._examples_changed,
            )
            .props("outlined dense stack-label debounce=400 rows=4")
            .classes("w-full")
            .mark("code-examples")
        )
        self.body = ui.column().classes("w-full gap-4")
        self.trial = ui.column().classes("w-full gap-2").mark("code-trial")
        with ui.element("div").classes("wng-bar"):
            theme.primary_button("Enregistrer le code", on_click=self._save).mark("code-save")
            if on_cancel is not None:
                theme.secondary_button("Annuler", on_click=on_cancel).mark("code-cancel")
        self.result = ui.column().classes("w-full")
        if not self.touched:
            self._guess()
        self._show()

    # -- state ------------------------------------------------------------------

    def _values(self) -> list[str]:
        lines = (line.strip() for line in (self.examples.value or "").splitlines())
        return list(dict.fromkeys(line for line in lines if line))[:MAX_EXAMPLES]

    def _guess(self) -> None:
        """Propose the parts from the examples; keep what was there if they say nothing."""
        try:
            found = sketch_from_examples(self._values())
            parts = [replace(p, name=p.name.replace("part_", "partie_")) for p in found.parts]
            self.sketch = replace(found, parts=tuple(parts))
        except ValueError:
            if not self._values():
                self.sketch = CodeSketch(())

    def _name(self) -> str:
        return self.editing["name"] if self.editing else code_name(self.label.value or "")

    def definition(self) -> dict[str, Any]:
        """Return the description as the form stands.

        Raises:
            ValueError: If it is not correct.
        """
        name, label = self._name() or "code", (self.label.value or "").strip()
        if self.mode == "simple":
            return self.sketch.definition(name, label)
        data = {k: v for k, v in self.data.items() if v not in ("", [], {}, None, False)}
        data["normalize"] = self.data.get("normalize", [])
        data["name"] = name
        if label:
            data["label"] = label
        return CustomAnalyzer(data).definition

    def _examples_changed(self) -> None:
        if self.mode == "simple" and not self.touched:
            self._guess()
            self._show()
        else:
            self._try()

    def _change_mode(self, event: Any) -> None:
        """Show the same description the other way, when it can be."""
        if event.value == self.mode:
            return
        if event.value == "expert":
            try:
                self.data = self.definition()
            except ValueError:  # nothing correct yet: start from the usual cleaning
                self.data = {"normalize": [{"op": "strip"}, {"op": "upper"}]}
        else:
            try:
                sketch = sketch_from_definition(self.definition())
            except ValueError:
                sketch = None
            if sketch is None and self.data.get("pattern"):
                ui.notify(
                    "Cette description va plus loin que le mode simple : elle reste en expert.",
                    type="warning",
                )
                self.modes.value = "expert"
                return
            if sketch is not None:
                self.sketch, self.touched = sketch, True
        self.mode = event.value
        self._show()

    def _show(self) -> None:
        self.body.clear()
        with self.body:
            if self.mode == "simple":
                self._simple()
            else:
                self._expert()
        self._try()

    # -- simple --------------------------------------------------------------------

    def _simple(self) -> None:
        if not self.sketch.parts:
            theme.empty("Collez quelques codes ci-dessus : Studio en déduit la forme.").mark(
                "code-empty"
            )
            return
        with ui.element("div").classes("wng-parts").mark("code-parts"):
            for title in ("Partie", "Longueur ou texte", "Nom", "Cherchée seule", ""):
                ui.label(title).classes("label")
            for position, part in enumerate(self.sketch.parts):
                with ui.element("div").classes("wng-part"):
                    self._part_row(position, part)
        with ui.element("div").classes("wng-bar"):
            theme.secondary_button("Ajouter une partie", on_click=self._add_part).mark("part-add")
            theme.secondary_button("Proposer à nouveau", on_click=self._guess_again).mark(
                "code-guess"
            )
        with ui.element("div").classes("wng-bar"):
            self.simple_facet = (
                theme.select(
                    self._facets(),
                    "Facette proposée",
                    value=self.sketch.facet,
                    on_change=lambda e: self._sketch(facet=e.value or ""),
                )
                .classes("min-w-48")
                .mark("code-facet")
            )
            theme.select(
                CHECKSUMS,
                "Clé de contrôle",
                value=self.sketch.checksum,
                on_change=lambda e: self._sketch(checksum=e.value),
            ).classes("min-w-56").mark("code-checksum")
            self._sensitive(self.sketch.sensitive, lambda v: self._sketch(sensitive=v))

    def _sensitive(self, value: bool, changed: Callable[[bool], None]) -> None:
        ui.switch("Donnée sensible", value=value, on_change=lambda e: changed(e.value)).mark(
            "code-sensitive"
        ).tooltip("Trouvée entière seulement, et ignorée par défaut dans un dataset.")

    def _facets(self) -> dict[str, str]:
        names = [part.name for part in self.sketch.parts if part.name]
        return {"": "Aucune"} | {name: name for name in names}

    def _sketch(self, **changes: Any) -> None:
        self.touched = True
        self.sketch = replace(self.sketch, **changes)
        self._try()

    def _set_part(self, position: int, **changes: Any) -> None:
        parts = list(self.sketch.parts)
        before = parts[position].name
        parts[position] = replace(parts[position], **changes)
        after, found = parts[position].name, {}
        if after != before:  # the options follow the name
            names = tuple(after if n == before else n for n in self.sketch.searchable)
            found["searchable"] = tuple(n for n in names if n)
            if self.sketch.facet == before:
                found["facet"] = after
        self._sketch(parts=tuple(parts), **found)
        if after != before:
            self.simple_facet.set_options(self._facets(), value=self.sketch.facet)

    def _part_row(self, position: int, part: CodePart) -> None:
        def change_kind(event: Any) -> None:
            fixed = event.value == "fixed"
            self._set_part(
                position,
                kind=event.value,
                text=part.text if fixed else "",
                name="" if fixed else part.name or f"partie_{position + 1}",
            )
            self._show()

        def change_name(event: Any) -> None:
            self._set_part(position, name=code_name(event.value or ""))

        def change_search(event: Any) -> None:
            name = self.sketch.parts[position].name
            names = [n for n in self.sketch.searchable if n != name]
            self._sketch(searchable=tuple(names + ([name] if event.value and name else [])))

        def change_length(key: str, event: Any) -> None:
            if event.value is not None:
                self._set_part(position, **{key: int(event.value)})

        _choice(KINDS, part.kind, change_kind).mark(f"part-kind-{position}").props["aria-label"] = (
            f"Partie {position + 1}"
        )
        if part.kind == "fixed":
            ui.input(
                value=part.text, on_change=lambda e: self._set_part(position, text=e.value or "")
            ).props("outlined dense").mark(f"part-text-{position}").props[
                "aria-label"
            ] = f"Texte de la partie {position + 1}"
            ui.element("div")
            ui.element("div")
        else:
            with ui.row().classes("items-center gap-2 no-wrap"):
                for key, label in (("min", "de"), ("max", "à")):
                    ui.number(
                        label,
                        value=getattr(part, key),
                        min=1,
                        max=256,
                        precision=0,
                        on_change=lambda e, k=key: change_length(k, e),
                    ).props("outlined dense stack-label").classes("w-20").mark(
                        f"part-{key}-{position}"
                    )
            ui.input(value=part.name, on_change=change_name).props(
                "outlined dense debounce=300"
            ).mark(f"part-name-{position}").props["aria-label"] = f"Nom de la partie {position + 1}"
            ui.checkbox(
                value=bool(part.name) and part.name in self.sketch.searchable,
                on_change=change_search,
            ).mark(f"part-search-{position}").props[
                "aria-label"
            ] = f"Chercher par la partie {position + 1} seule"
        self._remove_button(
            lambda: self._remove_part(position), f"part-remove-{position}", "cette partie"
        )

    @staticmethod
    def _remove_button(action: Callable[[], None], marker: str, what: str) -> None:
        button = ui.button(icon="o_delete", on_click=action, color=None)
        button.props("flat dense round").mark(marker).props["aria-label"] = f"Ôter {what}"

    def _remove_part(self, position: int) -> None:
        name = self.sketch.parts[position].name
        self._sketch(
            parts=tuple(p for n, p in enumerate(self.sketch.parts) if n != position),
            searchable=tuple(n for n in self.sketch.searchable if n != name),
            facet="" if self.sketch.facet == name else self.sketch.facet,
        )
        self._show()

    def _add_part(self) -> None:
        taken = {part.name for part in self.sketch.parts}
        number = next(n for n in range(1, 300) if f"partie_{n}" not in taken)
        part = CodePart("digits", name=f"partie_{number}", separated=True)
        self._sketch(parts=(*self.sketch.parts, part))
        self._show()

    def _guess_again(self) -> None:
        self.touched = False
        self._guess()
        self._show()

    # -- expert --------------------------------------------------------------------

    def _set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self._try()

    def _expert(self) -> None:
        steps = self.data.setdefault("normalize", [])
        ui.label("Nettoyage, dans l'ordre").classes("label")
        with ui.element("div").classes("wng-steps").mark("code-steps"):
            for position, step in enumerate(steps):
                self._step_row(position, step)
        theme.secondary_button("Ajouter une étape", on_click=self._add_step).mark("step-add")
        ui.input(
            "Expression régulière de tout le code nettoyé",
            value=self.data.get("pattern", ""),
            placeholder=r"WH(?P<site>\d{2})(?P<allee>[A-Z])",
            on_change=lambda e: self._set("pattern", (e.value or "").strip()),
        ).props("outlined dense stack-label debounce=400 input-class=code").classes("w-full").mark(
            "code-pattern"
        )
        ui.label(
            "Un groupe nommé, (?P<site>…), devient une partie du code : on peut le chercher seul "
            "ou en faire une facette."
        ).classes("caption text-muted")
        ui.label("Autres parties, chacune avec son expression").classes("label")
        with ui.element("div").classes("wng-steps").mark("code-components"):
            for name, pattern in self.data.get("components", {}).items():
                self._component_row(name, pattern)
        theme.secondary_button("Ajouter une partie", on_click=self._add_component).mark(
            "component-add"
        )
        self._expert_options()
        with ui.expansion("JSON").classes("w-full").mark("code-json-panel"):
            self.json = (
                ui.textarea(value=self._json())
                .props("outlined dense autogrow input-class=code")
                .classes("w-full")
                .mark("code-json")
            )
            self.json.props["aria-label"] = "Description en JSON"
            theme.secondary_button("Appliquer ce JSON", on_click=self._apply_json).mark(
                "code-json-apply"
            )

    def _expert_options(self) -> None:
        lengths = self.data.get("length", [])
        lengths = lengths if isinstance(lengths, list) else [lengths]
        with ui.element("div").classes("wng-bar"):
            ui.input(
                "Longueurs acceptées",
                value=", ".join(map(str, lengths)),
                placeholder="8, 13",
                on_change=self._lengths,
            ).props("outlined dense stack-label debounce=300").mark("code-lengths")
            theme.select(
                CHARSETS,
                "Caractères",
                value=self.data.get("charset", ""),
                on_change=lambda e: self._set("charset", e.value),
            ).classes("min-w-48").mark("code-charset")
            theme.select(
                CHECKSUMS,
                "Clé de contrôle",
                value=self.data.get("checksum", ""),
                on_change=lambda e: self._set("checksum", e.value),
            ).classes("min-w-56").mark("code-checksum")
        with ui.element("div").classes("wng-bar"):
            self.searchable = (
                theme.select(
                    [],
                    "Parties cherchées seules",
                    multiple=True,
                    on_change=lambda e: self._set("searchable", list(e.value or ())),
                )
                .props("use-chips")
                .classes("min-w-72")
                .mark("code-searchable")
            )
            self.facet = (
                theme.select(
                    {"": "Aucune"},
                    "Facette proposée",
                    value="",
                    on_change=lambda e: self._set("facet", e.value),
                )
                .classes("min-w-48")
                .mark("code-facet")
            )
            self._sensitive(bool(self.data.get("sensitive")), lambda v: self._set("sensitive", v))

    def _offer_names(self) -> None:
        """Offer the parts that the expressions name, and drop those that are gone."""
        if self._offering:  # called by its own changes
            return
        found = re.findall(r"\(\?P<([^>]+)>", self.data.get("pattern", ""))
        names = list(dict.fromkeys([*found, *self.data.get("components", {})]))
        kept = [name for name in self.data.get("searchable", []) if name in names]
        facet = self.data.get("facet", "")
        self.data["searchable"] = kept
        self.data["facet"] = facet = facet if facet in names else ""
        self._offering = True
        try:
            self.searchable.set_options(names, value=kept)
            self.facet.set_options({"": "Aucune"} | {n: n for n in names}, value=facet)
        finally:
            self._offering = False

    def _lengths(self, event: Any) -> None:
        self._set("length", [int(n) for n in re.findall(r"\d+", event.value or "")])

    def _step_row(self, position: int, step: dict[str, Any]) -> None:
        def change(event: Any) -> None:
            arguments = STEPS[event.value][1]
            blank = {key: 8 if key == "length" else "" for key in arguments}
            self.data["normalize"][position] = {"op": event.value, **blank}
            self._show()

        def argument(key: str, event: Any) -> None:
            value = event.value
            if key == "length":
                value = int(value) if value is not None else 0
            self.data["normalize"][position][key] = value if value is not None else ""
            self._try()

        _choice({op: label for op, (label, _) in STEPS.items()}, step["op"], change).mark(
            f"step-{position}"
        ).props["aria-label"] = f"Étape {position + 1}"
        with ui.row().classes("items-center gap-2"):
            for key, label in STEPS[step["op"]][1].items():
                make = ui.number if key == "length" else ui.input
                make(label, value=step.get(key), on_change=lambda e, k=key: argument(k, e)).props(
                    "outlined dense stack-label"
                ).mark(f"step-{key}-{position}")

        def remove() -> None:
            del self.data["normalize"][position]
            self._show()

        self._remove_button(remove, f"step-remove-{position}", "cette étape")

    def _add_step(self) -> None:
        self.data["normalize"].append({"op": "strip"})
        self._show()

    def _component_row(self, name: str, pattern: str) -> None:
        box = ui.input("Nom", value=name).props("outlined dense stack-label")
        box.mark(f"component-name-{name}")

        def renamed() -> None:
            new = code_name(box.value or "")
            components = self.data["components"]
            if new and (new == name or new not in components):
                self.data["components"] = {
                    new if k == name else k: v for k, v in components.items()
                }
            self._show()

        box.on("blur", renamed)

        def change(event: Any) -> None:
            self.data["components"][name] = (event.value or "").strip()
            self._try()

        ui.input("Expression régulière", value=pattern, on_change=change).props(
            "outlined dense stack-label debounce=400 input-class=code"
        ).classes("w-full").mark(f"component-{name}")

        def remove() -> None:
            del self.data["components"][name]
            self._show()

        self._remove_button(remove, f"component-remove-{name}", "cette partie")

    def _add_component(self) -> None:
        components = self.data.setdefault("components", {})
        number = next(n for n in range(1, 300) if f"partie_{n}" not in components)
        components[f"partie_{number}"] = "^(.{2})"
        self._show()

    def _json(self) -> str:
        try:
            return json.dumps(self.definition(), indent=2, ensure_ascii=False)
        except ValueError:
            return json.dumps(self.data, indent=2, ensure_ascii=False)

    def _apply_json(self) -> None:
        try:
            data = json.loads(self.json.value or "")
            if not isinstance(data, dict):
                raise ValueError("un objet JSON est attendu")
            checked = CustomAnalyzer({**data, "name": self._name() or "code"}).definition
        except ValueError as exc:  # JSONDecodeError is one
            ui.notify(f"JSON refusé : {explain(exc)}", type="negative")
            return
        if checked.get("label"):
            self.label.value = checked["label"]
        self.data = {k: v for k, v in checked.items() if k not in ("name", "label")}
        self._show()

    # -- trial and saving ----------------------------------------------------------

    def _try(self) -> None:
        """Show what the description makes of the examples."""
        if self.mode == "expert":
            self._offer_names()
        self.trial.clear()
        values = self._values()
        with self.trial:
            if self.mode == "simple" and not self.sketch.parts:
                return
            try:
                analyzer = CustomAnalyzer(self.definition())
            except ValueError as exc:
                ui.label(explain(exc)).classes("body-sm text-negative").mark("code-problem")
                return
            if not values:
                ui.label("Ajoutez des exemples pour essayer.").classes("body-sm text-muted")
                return
            rows, good = [], 0
            for position, value in enumerate(values):
                result = analyzer.analyze(value)
                known = str(result.validation.status) != "invalid"
                good += known
                reasons = ", ".join(_REASONS.get(e, e) for e in result.validation.errors)
                rows.append(
                    {
                        "row": position,
                        "value": cell(value),
                        "state": "Reconnu" if known else f"Refusé : {reasons}",
                        "normal": cell(result.normalized) if known else "",
                        "parts": ", ".join(f"{k} = {v}" for k, v in result.components.items()),
                    }
                )
            rows.sort(key=lambda row: row["state"] == "Reconnu")  # what is refused comes first
            plural = "s" if good > 1 else ""
            ui.label(f"{good} exemple{plural} reconnu{plural} sur {len(values)}").classes(
                "body-sm " + ("text-positive" if good == len(values) else "text-warning")
            ).mark("code-score")
            theme.table(
                [
                    ("value", "Exemple"),
                    ("state", "Résultat"),
                    ("normal", "Forme indexée"),
                    ("parts", "Parties"),
                ],
                rows[:SHOWN],
                "row",
            ).mark("code-table")
            if len(rows) > SHOWN:
                ui.label(f"et {len(rows) - SHOWN} autres").classes("caption text-muted")

    def _save(self) -> None:
        self.result.clear()
        problem, saved = "", {}
        if not self._name():
            problem = "Donnez un nom à ce code."
        elif self.editing is None and self.store.get(self._name()) is not None:
            problem = "Un code porte déjà ce nom."
        else:
            try:
                saved = self.store.save(self.definition())
            except (OSError, ValueError) as exc:
                problem = explain(exc)
        if problem:
            with self.result:
                ui.label(problem).classes("body-sm text-negative").props("role=alert").mark(
                    "code-error"
                )
            return
        if self.on_saved is not None:
            self.on_saved(saved)
