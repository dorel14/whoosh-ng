"""Describe an identifier of your own without writing an analyzer.

A definition is plain data, so it can sit in a configuration file, in a mapping
or in a form. Nothing in it is executed: it names operations of a closed list,
and regular expressions.

Example::

    location = (
        StructuredAnalyzerBuilder("warehouse_location")
        .strip()
        .uppercase()
        .remove(" -")
        .pattern(r"WH(?P<site>\\d{2})(?P<aisle>[A-Z])(?P<rack>\\d{3})")
        .search_by("site", "aisle")
        .build()
    )
    location.normalize("wh-01 a-123")  # "WH01A123"
"""

from __future__ import annotations

import importlib
import json
import math
import re
from collections.abc import Callable, Iterable, Mapping
from functools import lru_cache
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import MAX_LENGTH, StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import (
    gs1_check_digit,
    is_digits,
    iso7064_mod97,
    luhn_check_digit,
)
from whoosh_modern.analysis.structured.results import ValidationResult, ValidationStatus

__all__ = [
    "CHARSETS",
    "CHECKSUMS",
    "MAX_CUSTOM_LENGTH",
    "CustomAnalyzer",
    "StructuredAnalyzerBuilder",
]

#: Longest value of an identifier described by a definition: its expressions
#: are run on every value of a source.
MAX_CUSTOM_LENGTH = 256

#: Sets of characters for ``charset``.
CHARSETS: dict[str, str] = {
    "digits": r"[0-9]+",
    "letters": r"[A-Za-z]+",
    "alphanumeric": r"[0-9A-Za-z]+",
}


def _mod97(text: str) -> bool:
    return text.isascii() and text.isalnum() and iso7064_mod97(text) == 1


#: Check digits for ``checksum``: whether a whole canonical form is right.
CHECKSUMS: dict[str, Callable[[str], bool]] = {
    "gs1": lambda t: is_digits(t) and len(t) > 1 and gs1_check_digit(t[:-1]) == int(t[-1]),
    "luhn": lambda t: is_digits(t) and len(t) > 1 and luhn_check_digit(t[:-1]) == int(t[-1]),
    "mod97": _mod97,
}

#: Arguments of each operation of ``normalize``.
_OPERATIONS: dict[str, tuple[str, ...]] = {
    "strip": (),
    "upper": (),
    "lower": (),
    "remove": ("characters",),
    "replace": ("old", "new"),
    "remove_prefix": ("text",),
    "remove_suffix": ("text",),
    "add_prefix": ("text",),
    "add_suffix": ("text",),
    "zero_pad": ("length",),
}
_KEYS = {
    "name",
    "label",
    "normalize",
    "pattern",
    "length",
    "charset",
    "checksum",
    "components",
    "searchable",
    "facet",
    "sensitive",
}
#: The parser of the regular expressions of Python: reading them by hand misses cases.
_sre: Any = importlib.import_module("re._parser")
#: Most ways to match a value: three open-ended repetitions.
_MAX_WAYS = (MAX_CUSTOM_LENGTH + 1) ** 3
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


@lru_cache(maxsize=256)
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _expression(pattern: Any, what: str, *, anywhere: bool = False) -> re.Pattern[str]:
    """Return a regular expression, or refuse it with a clear message.

    Args:
        pattern: The expression.
        what: What it is for, in the message.
        anywhere: Whether it is searched in the value, and so tried at each position.
    """
    if not isinstance(pattern, str) or not pattern or len(pattern) > 1000:
        raise ValueError(f"{what}: a regular expression is needed")
    try:
        compiled = _compiled(pattern)
        ways = _ways(_sre.parse(pattern))
    except (re.error, RecursionError, OverflowError) as exc:
        raise ValueError(f"{what}: {exc}") from exc
    if ways * (MAX_CUSTOM_LENGTH if anywhere else 1) > _MAX_WAYS:
        raise ValueError(f"{what}: too many ways to match, give lengths such as {{1,10}}")
    return compiled


def _ways(tree: Any) -> float:
    """Return a bound on the ways an expression can match a value.

    The engine of Python tries them one after the other when a value does not
    match: ``(a+)+`` never ends on 40 characters. A repetition has one way per
    length, a choice the sum of its branches, and a sequence their product.
    """
    total = 1.0
    for operation, argument in tree:
        name = str(operation)
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            low, high, inner = argument
            high = min(int(high), MAX_CUSTOM_LENGTH)
            one = _ways(inner)
            if one > 1 and high * math.log2(one) > 64:
                return math.inf
            total *= max(high - min(int(low), high) + 1, 1) * one**high
        elif name == "SUBPATTERN":
            total *= _ways(argument[-1])
        elif name == "ATOMIC_GROUP":
            total *= _ways(argument)
        elif name in ("ASSERT", "ASSERT_NOT"):
            total *= _ways(argument[1])
        elif name == "BRANCH":
            total *= sum(_ways(branch) for branch in argument[1])
        elif name == "GROUPREF_EXISTS":
            total *= _ways(argument[1]) + (_ways(argument[2]) if argument[2] else 1)
    return total


def check_definition(definition: Mapping[str, Any]) -> dict[str, Any]:
    """Return a checked copy of a definition.

    Raises:
        ValueError: With what is wrong in it.
    """
    try:
        data = json.loads(json.dumps(dict(definition)))
    except (TypeError, ValueError) as exc:
        raise ValueError("a definition must be JSON data") from exc
    if unknown := sorted(set(data) - _KEYS):
        raise ValueError(f"unknown key {unknown[0]!r}, accepted: {', '.join(sorted(_KEYS))}")
    if not _NAME.match(str(data.get("name", ""))):
        raise ValueError("name: lower case letters, digits and _ are needed")
    for step in data.setdefault("normalize", [{"op": "strip"}]):
        _check_step(step)
    names = []
    if "pattern" in data:
        names += _expression(data["pattern"], "pattern").groupindex
    for name, pattern in data.get("components", {}).items():
        _expression(pattern, f"component {name!r}", anywhere=True)
        names.append(name)
    for name in (*data.get("searchable", ()), *filter(None, [data.get("facet")])):
        if name not in names:
            raise ValueError(f"no component {name!r}, known: {', '.join(names) or 'none'}")
    lengths = data.get("length", [])
    lengths = lengths if isinstance(lengths, list) else [lengths]
    if not all(type(n) is int and 0 < n <= MAX_CUSTOM_LENGTH for n in lengths):
        raise ValueError(f"length: numbers from 1 to {MAX_CUSTOM_LENGTH} are needed")
    for key, known in (("charset", CHARSETS), ("checksum", CHECKSUMS)):
        if key in data and data[key] not in known:
            raise ValueError(f"unknown {key} {data[key]!r}, known: {', '.join(known)}")
    return data


def _check_step(step: Any) -> None:
    if not isinstance(step, dict) or step.get("op") not in _OPERATIONS:
        raise ValueError(f"normalize: unknown operation, known: {', '.join(_OPERATIONS)}")
    wanted = _OPERATIONS[step["op"]]
    if set(step) != {"op", *wanted}:
        raise ValueError(f"operation {step['op']!r} needs: {', '.join(wanted) or 'nothing'}")
    for key in wanted:
        kind: type = int if key == "length" else str
        if type(step[key]) is not kind or (not step[key] and key != "new"):
            raise ValueError(f"operation {step['op']!r}: wrong {key}")
        if kind is int and step[key] > MAX_CUSTOM_LENGTH:
            raise ValueError(f"operation {step['op']!r}: {key} is at most {MAX_CUSTOM_LENGTH}")


class CustomAnalyzer(StructuredAnalyzer):
    """An identifier described by a definition.

    Args:
        definition: The description, with these keys; only ``name`` is needed.

            - ``name``: type of the identifier, ``warehouse_location``;
            - ``label``: its name for people;
            - ``normalize``: operations in order, ``{"op": "upper"}``, among
              ``strip``, ``upper``, ``lower``, ``remove`` (``characters``),
              ``replace`` (``old``, ``new``), ``remove_prefix``,
              ``remove_suffix``, ``add_prefix``, ``add_suffix`` (``text``) and
              ``zero_pad`` (``length``); ``strip`` alone by default. A prefix
              or suffix that is there already is not added again;
            - ``pattern``: expression that the whole canonical form must
              match; its named groups are components;
            - ``length``: length, or list of lengths, of the canonical form;
            - ``charset``: one of :data:`CHARSETS`;
            - ``checksum``: one of :data:`CHECKSUMS`;
            - ``components``: expressions by name, searched in the canonical
              form; the first group counts if there is one;
            - ``searchable``: components found by their value alone;
            - ``facet``: component that groups values well;
            - ``sensitive``: see
              :attr:`~whoosh_modern.analysis.structured.StructuredAnalyzer.sensitive`.
        components: Names of the components to index, instead of
            ``searchable``.

    Raises:
        ValueError: If the definition is wrong.
    """

    name: ClassVar[str] = "custom"

    def __init__(
        self, definition: Mapping[str, Any], *, components: Iterable[str] | None = None
    ) -> None:
        self.definition = check_definition(definition)
        super().__init__(
            components=self.definition.get("searchable", ()) if components is None else components
        )
        self.name = self.definition["name"]  # type: ignore[misc]
        self.facet = self.definition.get("facet") or ""  # type: ignore[misc]
        self.sensitive = bool(self.definition.get("sensitive"))  # type: ignore[misc]

    def normalize(self, value: str) -> str:
        """Apply the operations in order."""
        if len(value) > MAX_CUSTOM_LENGTH:
            return value
        text = value
        for step in self.definition["normalize"]:
            text = _apply(step, text)
            if len(text) > MAX_LENGTH:  # replacements that grow without end
                return value
        return text

    def validate(self, value: str) -> ValidationResult:
        """Check length, characters, pattern and check digit."""
        if len(value) > MAX_CUSTOM_LENGTH:
            return ValidationResult.invalid("too_long")
        text, rules = self.normalize(value), self.definition
        if not text or len(text) > MAX_CUSTOM_LENGTH:
            return ValidationResult.invalid("too_long" if text else "empty")
        lengths = rules.get("length", [])
        errors = []
        if lengths and len(text) not in (lengths if isinstance(lengths, list) else [lengths]):
            errors.append("length")
        if "charset" in rules and not _compiled(CHARSETS[rules["charset"]]).fullmatch(text):
            errors.append("characters")
        if "pattern" in rules and not _compiled(rules["pattern"]).fullmatch(text):
            errors.append("format")
        if "checksum" in rules and not errors and not CHECKSUMS[rules["checksum"]](text):
            errors.append("check_digit")
        if errors:
            return ValidationResult.invalid(*errors)
        if not {"length", "charset", "pattern", "checksum"} & set(rules):
            return ValidationResult(ValidationStatus.NOT_APPLICABLE)
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the named groups of the pattern, and the components."""
        if len(value) > MAX_CUSTOM_LENGTH:
            return {}
        text = self.normalize(value)
        found: dict[str, Any] = {}
        if "pattern" in self.definition:
            match = _compiled(self.definition["pattern"]).fullmatch(text)
            found.update({k: v for k, v in match.groupdict().items() if v} if match else {})
        for name, pattern in self.definition.get("components", {}).items():
            match = _compiled(pattern).search(text)
            if match and (part := match[1] if match.re.groups else match[0]):
                found[name] = part
        return found


def _apply(step: Mapping[str, Any], value: str) -> str:
    """Apply one operation."""
    op = step["op"]
    text = step.get("text", "")
    if op == "strip":
        return value.strip()
    if op == "upper":
        return value.upper()
    if op == "lower":
        return value.lower()
    if op == "remove":
        return value.translate({ord(c): None for c in step["characters"]})
    if op == "replace":
        return value.replace(step["old"], step["new"])
    if op == "remove_prefix":
        return value.removeprefix(text)
    if op == "remove_suffix":
        return value.removesuffix(text)
    if op == "add_prefix":
        return value if not value or value.startswith(text) else text + value
    if op == "add_suffix":
        return value if not value or value.endswith(text) else value + text
    return value.zfill(step["length"]) if value else value


class StructuredAnalyzerBuilder:
    """Write a definition step by step; each method returns the builder.

    Args:
        name: Type of the identifier, ``warehouse_location``.
        label: Its name for people.
    """

    def __init__(self, name: str, label: str = "") -> None:
        self._data: dict[str, Any] = {"name": name, "normalize": []}
        if label:
            self._data["label"] = label

    def _step(self, op: str, **arguments: Any) -> StructuredAnalyzerBuilder:
        self._data["normalize"].append({"op": op, **arguments})
        return self

    def _set(self, key: str, value: Any) -> StructuredAnalyzerBuilder:
        self._data[key] = value
        return self

    def strip(self) -> StructuredAnalyzerBuilder:
        """Remove the spaces around the value."""
        return self._step("strip")

    def uppercase(self) -> StructuredAnalyzerBuilder:
        """Use capitals."""
        return self._step("upper")

    def lowercase(self) -> StructuredAnalyzerBuilder:
        """Use small letters."""
        return self._step("lower")

    def remove(self, characters: str) -> StructuredAnalyzerBuilder:
        """Remove every one of these characters, such as separators."""
        return self._step("remove", characters=characters)

    def replace(self, old: str, new: str) -> StructuredAnalyzerBuilder:
        """Replace a text by another, everywhere."""
        return self._step("replace", old=old, new=new)

    def remove_prefix(self, text: str) -> StructuredAnalyzerBuilder:
        """Remove ``text`` from the beginning."""
        return self._step("remove_prefix", text=text)

    def remove_suffix(self, text: str) -> StructuredAnalyzerBuilder:
        """Remove ``text`` from the end."""
        return self._step("remove_suffix", text=text)

    def add_prefix(self, text: str) -> StructuredAnalyzerBuilder:
        """Put ``text`` at the beginning unless it is there."""
        return self._step("add_prefix", text=text)

    def add_suffix(self, text: str) -> StructuredAnalyzerBuilder:
        """Put ``text`` at the end unless it is there."""
        return self._step("add_suffix", text=text)

    def zero_pad(self, length: int) -> StructuredAnalyzerBuilder:
        """Add zeros on the left up to ``length``."""
        return self._step("zero_pad", length=length)

    def pattern(self, expression: str) -> StructuredAnalyzerBuilder:
        """Ask the canonical form to match; named groups are components."""
        return self._set("pattern", expression)

    def length(self, *lengths: int) -> StructuredAnalyzerBuilder:
        """Ask for one of these lengths."""
        return self._set("length", list(lengths))

    def charset(self, name: str) -> StructuredAnalyzerBuilder:
        """Ask for the characters of one of :data:`CHARSETS`."""
        return self._set("charset", name)

    def checksum(self, name: str) -> StructuredAnalyzerBuilder:
        """Check the check digit with one of :data:`CHECKSUMS`."""
        return self._set("checksum", name)

    def extract(self, **expressions: str) -> StructuredAnalyzerBuilder:
        """Add components, as expressions searched in the canonical form."""
        return self._set("components", {**self._data.get("components", {}), **expressions})

    def search_by(self, *components: str) -> StructuredAnalyzerBuilder:
        """Find values by these components alone too."""
        return self._set("searchable", list(components))

    def facet(self, component: str) -> StructuredAnalyzerBuilder:
        """Say which component groups values well."""
        return self._set("facet", component)

    def sensitive(self) -> StructuredAnalyzerBuilder:
        """Mark the identifier as one that must not be found by a part of it."""
        return self._set("sensitive", True)

    def definition(self) -> dict[str, Any]:
        """Return the checked definition, as JSON data.

        Raises:
            ValueError: If it is wrong.
        """
        return check_definition(self._data)

    def build(self) -> CustomAnalyzer:
        """Return the analyzer.

        Raises:
            ValueError: If the definition is wrong.
        """
        return CustomAnalyzer(self._data)
