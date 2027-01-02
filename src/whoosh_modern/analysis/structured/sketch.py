"""Describe a code from examples of it, part by part.

A regular expression is hard to write and to read again. A :class:`CodeSketch`
says the same with parts that a form can show: two digits called ``site``, one
letter called ``aisle``. :func:`sketch_from_examples` proposes one,
:meth:`CodeSketch.definition` makes the definition of a
:class:`~whoosh_modern.analysis.structured.CustomAnalyzer`, and
:func:`sketch_from_definition` comes back from it.

Example::

    sketch = sketch_from_examples(["WH-01 A-123", "WH-02 B-007", "WH-01 C-040"])
    [(p.kind, p.text or (p.min, p.max)) for p in sketch.parts]
    # [("fixed", "WH"), ("digits", (2, 2)), ("letters", (1, 1)), ("digits", (3, 3))]
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from whoosh_modern.analysis.structured.custom import MAX_CUSTOM_LENGTH, check_definition

__all__ = [
    "PART_KINDS",
    "SEPARATORS",
    "CodePart",
    "CodeSketch",
    "sketch_from_definition",
    "sketch_from_examples",
]

#: Characters that may separate the parts of a code.
SEPARATORS = " -_/."
#: Kinds of parts.
PART_KINDS: tuple[str, ...] = ("fixed", "digits", "letters", "alphanumeric")

_CLASSES = {"digits": "[0-9]", "letters": "[A-Z]", "alphanumeric": "[0-9A-Z]"}
_KINDS = {text: kind for kind, text in _CLASSES.items()}
_MARK = "-"  # the separator of the canonical form, when one is kept
_PART = re.compile(
    r"(?P<mark>-)?"
    r"(?P<open>\(\?P<(?P<name>\w+)>)?"
    r"(?:(?P<set>\[0-9\]|\[A-Z\]|\[0-9A-Z\])\{(?P<min>\d+),(?P<max>\d+)\}|(?P<text>[0-9A-Z]+))"
    r"(?P<close>\))?",
    re.ASCII,
)


@dataclass(frozen=True)
class CodePart:
    """One part of a code.

    Attributes:
        kind: One of :data:`PART_KINDS`.
        text: The text of a ``fixed`` part, letters and digits only.
        min: Shortest length of another part.
        max: Longest one.
        name: Name of the component it gives; none if empty.
        separated: Whether a separator comes before it in the examples.
    """

    kind: str
    text: str = ""
    min: int = 1
    max: int = 1
    name: str = ""
    separated: bool = False

    def expression(self) -> str:
        """Return the regular expression of the part.

        Raises:
            ValueError: If its text, its kind or its lengths are wrong.
        """
        if self.kind == "fixed":
            text = self.text.upper()
            if not text.isascii() or not text.isalnum():
                raise ValueError("a fixed part needs letters or digits")
        elif self.kind not in _CLASSES:
            raise ValueError(f"unknown kind of part {self.kind!r}")
        elif not 1 <= self.min <= self.max <= MAX_CUSTOM_LENGTH:
            raise ValueError("the lengths of a part are wrong")
        else:
            text = f"{_CLASSES[self.kind]}{{{self.min},{self.max}}}"
        return f"(?P<{self.name}>{text})" if self.name else text

    def overlaps(self, other: CodePart) -> bool:
        """Return whether a character could belong to both parts."""
        kinds = {_content(self), _content(other)}
        return len(kinds) == 1 or "alphanumeric" in kinds


def _content(part: CodePart) -> str:
    """Return the class of characters of a part, a fixed one included."""
    if part.kind != "fixed":
        return part.kind
    return "digits" if part.text.isdigit() else "letters" if part.text.isalpha() else "alphanumeric"


@dataclass(frozen=True)
class CodeSketch:
    """The form of a code.

    Attributes:
        parts: Its parts, in order.
        searchable: Names of the parts found by their value alone.
        facet: Name of the part that groups values well.
        checksum: A check on the whole code, or nothing.
        sensitive: Whether it is private.
    """

    parts: tuple[CodePart, ...]
    searchable: tuple[str, ...] = ()
    facet: str = ""
    checksum: str = ""
    sensitive: bool = False

    @property
    def keeps_separators(self) -> bool:
        """Whether the canonical form keeps a separator between some parts.

        It does when nothing else tells where a part ends: ``AB-12C`` and
        ``AB1-2C`` are then two different codes.
        """
        return any(
            right.separated
            and left.kind != "fixed"
            and left.min != left.max
            and left.overlaps(right)
            for left, right in zip(self.parts, self.parts[1:], strict=False)
        )

    def definition(self, name: str, label: str = "") -> dict[str, Any]:
        """Return the definition of the analyzer.

        Args:
            name: Type of the identifier, ``warehouse_location``.
            label: Its name for people.

        Raises:
            ValueError: If a part, a name or an option is wrong.
        """
        if not self.parts:
            raise ValueError("a code needs at least one part")
        names = [part.name for part in self.parts if part.name]
        if len(set(names)) != len(names):
            raise ValueError("two parts have the same name")
        keep = self.keeps_separators
        pattern = "".join(
            (_MARK if keep and part.separated and position else "") + part.expression()
            for position, part in enumerate(self.parts)
        )
        steps: list[dict[str, Any]] = [{"op": "strip"}, {"op": "upper"}]
        if keep:
            others = SEPARATORS.replace(_MARK, "")
            steps += [{"op": "replace", "old": char, "new": _MARK} for char in others]
        else:
            steps.append({"op": "remove", "characters": SEPARATORS})
        data: dict[str, Any] = {"name": name, "normalize": steps, "pattern": pattern}
        if label:
            data["label"] = label
        for key, value in (
            ("searchable", list(self.searchable)),
            ("facet", self.facet),
            ("checksum", self.checksum),
            ("sensitive", self.sensitive),
        ):
            if value:
                data[key] = value
        return check_definition(data)


def _runs(text: str) -> list[tuple[str, str, bool]]:
    """Cut a code where a separator is, and between letters and digits.

    Returns:
        ``(kind, text, separated)`` for each piece.
    """
    return [
        ("digits" if match[2].isdigit() else "letters", match[2], bool(match[1]))
        for match in re.finditer(r"([ \-_/.]*)([0-9]+|[A-Z]+)", text)
    ]


def _pieces(text: str) -> list[tuple[str, str, bool]]:
    """Cut a code at its separators only."""
    found = []
    for position, piece in enumerate(re.findall(r"[0-9A-Z]+", text)):
        kind = "digits" if piece.isdigit() else "letters" if piece.isalpha() else "alphanumeric"
        found.append((kind, piece, position > 0))
    return found


def sketch_from_examples(examples: Iterable[Any]) -> CodeSketch:
    """Propose the form of a code from some of its values.

    Values that are cut in the same way give one part per piece: letters that
    never change over three values or more are a fixed text, the rest keeps its
    kind and its lengths. Values of different forms give wider parts. It is a
    proposal: a part that is fixed in the examples may vary elsewhere.

    Args:
        examples: Values, the more different the better; empty ones are ignored.

    Returns:
        The sketch, whose parts are called ``part_1``, ``part_2``...

    Raises:
        ValueError: If no example holds a code: letters and digits, with
            separators among :data:`SEPARATORS`.
    """
    texts = list(dict.fromkeys(str(e).strip().upper() for e in examples if e is not None))
    texts = [
        t
        for t in texts
        if len(t) <= MAX_CUSTOM_LENGTH
        and re.fullmatch(r"[0-9A-Z \-_/.]*[0-9A-Z][0-9A-Z \-_/.]*", t)
    ]
    if not texts:
        raise ValueError("no example of a code")
    for cut in (_runs, _pieces):
        rows = [cut(text) for text in texts]
        same_kinds = len({tuple(kind for kind, _, _ in row) for row in rows}) == 1
        if len({len(row) for row in rows}) == 1 and (same_kinds or cut is _pieces):
            return CodeSketch(_named([_part(column) for column in zip(*rows, strict=True)]))
    joined = [re.sub(r"[^0-9A-Z]", "", text) for text in texts]
    return CodeSketch(_named([_part([p for t in joined for p in _pieces(t)])]))


def _part(column: Sequence[tuple[str, str, bool]]) -> CodePart:
    """Return the part that holds all the pieces at one position."""
    kinds = {kind for kind, _, _ in column}
    texts = {text for _, text, _ in column}
    separated = any(mark for _, _, mark in column)
    if len(texts) == 1 and len(column) >= 3 and kinds == {"letters"}:
        return CodePart("fixed", text=next(iter(texts)), separated=separated)
    lengths = [len(text) for text in texts]
    kind = kinds.pop() if len(kinds) == 1 else "alphanumeric"
    return CodePart(kind, min=min(lengths), max=max(lengths), separated=separated)


def _named(parts: Sequence[CodePart]) -> tuple[CodePart, ...]:
    names = iter(range(1, len(parts) + 1))
    return tuple(p if p.kind == "fixed" else replace(p, name=f"part_{next(names)}") for p in parts)


def sketch_from_definition(definition: Mapping[str, Any]) -> CodeSketch | None:
    """Return the sketch of a definition made by :meth:`CodeSketch.definition`.

    Returns:
        The sketch, or ``None`` if the definition says more than a sketch can:
        another expression, other operations.
    """
    pattern = str(definition.get("pattern", ""))
    parts, position = [], 0
    while position < len(pattern):
        match = _PART.match(pattern, position)
        if match is None or bool(match["open"]) != bool(match["close"]):
            return None
        position = match.end()
        parts.append(
            CodePart(
                _KINDS[match["set"]] if match["set"] else "fixed",
                text=match["text"] or "",
                min=int(match["min"] or 1),
                max=int(match["max"] or 1),
                name=match["name"] or "",
                separated=bool(match["mark"]),
            )
        )
    sketch = CodeSketch(
        tuple(parts),
        tuple(definition.get("searchable", ())),
        definition.get("facet") or "",
        definition.get("checksum") or "",
        bool(definition.get("sensitive")),
    )
    try:
        again = sketch.definition(str(definition.get("name")), str(definition.get("label") or ""))
    except ValueError:
        return None
    return sketch if again == check_definition(definition) else None
