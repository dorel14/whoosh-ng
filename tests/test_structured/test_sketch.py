"""Codes described from examples, and kept in a directory."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path

import pytest

from whoosh_modern.analysis.structured import (
    CodePart,
    CodeSketch,
    CustomAnalyzer,
    DefinitionStore,
    StructuredAnalyzerRegistry,
    detect_identifier,
    sketch_from_definition,
    sketch_from_examples,
)
from whoosh_modern.analysis.structured.registry import AnalyzerConfigError, AnalyzerConflictError

LOCATIONS = ["WH-01 A-123", "wh-02 b-007", "WH-01 C-040"]


def _forms(examples: list[str]) -> list[tuple[str, object]]:
    return [(p.kind, p.text or (p.min, p.max)) for p in sketch_from_examples(examples).parts]


@pytest.mark.parametrize(
    ("examples", "forms"),
    [
        (
            LOCATIONS,
            [("fixed", "WH"), ("digits", (2, 2)), ("letters", (1, 1)), ("digits", (3, 3))],
        ),
        (
            LOCATIONS[:2],  # too few to say that WH never changes
            [("letters", (2, 2)), ("digits", (2, 2)), ("letters", (1, 1)), ("digits", (3, 3))],
        ),
        (
            ["VIS-M6-20", "ECR-M8-5"],
            [("letters", (3, 3)), ("letters", (1, 1)), ("digits", (1, 1)), ("digits", (1, 2))],
        ),
        (["AB-12C", "X9-D4"], [("alphanumeric", (2, 2)), ("alphanumeric", (2, 3))]),
        (["A1", "B-2-3"], [("alphanumeric", (2, 3))]),
        (["2024", None, "", "2025"], [("digits", (4, 4))]),
    ],
)
def test_examples(examples: list, forms: list) -> None:
    assert _forms(examples) == forms
    sketch = sketch_from_examples(examples)
    analyzer = CustomAnalyzer(sketch.definition("code"))
    for example in examples:
        if example:
            assert analyzer.validate(example).valid, example
    assert sketch_from_definition(analyzer.definition).definition("code") == analyzer.definition


@pytest.mark.parametrize("examples", [[], [None, " "], ["é€"], ["--"], ["A" * 300]])
def test_no_example(examples: list) -> None:
    with pytest.raises(ValueError, match="no example"):
        sketch_from_examples(examples)


def test_separators_are_kept_when_nothing_else_ends_a_part() -> None:
    sketch = sketch_from_examples(["AB-12C", "ABC-3", "1-2D"])
    assert sketch.keeps_separators
    analyzer = CustomAnalyzer(sketch.definition("code"))
    assert analyzer.analyze("ab 12c").components == {"part_1": "AB", "part_2": "12C"}
    assert analyzer.normalize("ab/12c") == "AB-12C"
    fixed = sketch_from_examples(LOCATIONS)
    assert not fixed.keeps_separators
    assert CustomAnalyzer(fixed.definition("code")).normalize("wh 01 a123") == "WH01A123"


def test_options_and_back() -> None:
    sketch = CodeSketch(
        (CodePart("fixed", text="wh"), CodePart("digits", min=2, max=3, name="site")),
        searchable=("site",),
        facet="site",
        checksum="luhn",
        sensitive=True,
    )
    definition = json.loads(json.dumps(sketch.definition("code", "Un code")))
    back = sketch_from_definition(definition)
    assert back == CodeSketch(
        (CodePart("fixed", text="WH"), sketch.parts[1]), ("site",), "site", "luhn", True
    )
    for other in (
        {"name": "a"},
        {"name": "a", "pattern": "[0-9]+"},
        {"name": "a", "pattern": "(?P<x>[0-9]{1,2}"},
        {"name": "a", "pattern": "AB"},  # other operations than those of a sketch
        {**definition, "length": 5},
    ):
        assert sketch_from_definition(other) is None, other


@pytest.mark.parametrize(
    ("parts", "message"),
    [
        ((), "at least one"),
        ((CodePart("fixed", text="a-b"),), "letters or digits"),
        ((CodePart("fixed"),), "letters or digits"),
        ((CodePart("digits", min=3, max=2),), "lengths"),
        ((CodePart("emoji"),), "unknown kind"),
        ((CodePart("digits", name="a"), CodePart("letters", name="a")), "same name"),
        ((CodePart("digits", name="a b"),), "pattern"),
    ],
)
def test_wrong_sketches(parts: tuple, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        CodeSketch(parts).definition("code")


def test_detection_of_described_codes() -> None:
    registry = StructuredAnalyzerRegistry()
    registry.define(sketch_from_examples(LOCATIONS).definition("location", "Emplacement"))
    registry.define(sketch_from_examples(["1234", "5678"]).definition("batch", "N° de lot"))

    def kind(values: list[str], name: str = "") -> str | None:
        found = detect_identifier(values, name, registry=registry)
        return found and found.type

    assert kind(LOCATIONS) == "location"
    assert kind(LOCATIONS[:1]) is None
    assert kind(LOCATIONS[:1], "emplacement") == "location"
    assert kind(["1111", "2222", "3333"]) is None  # any number looks like it
    assert kind(["1111", "2222"], "N° de lot") == "batch"
    assert kind(["A-1", "B-2", "C-3"], "location") is None


def test_options_of_a_described_code_reach_the_mapping() -> None:
    registry = StructuredAnalyzerRegistry()
    sketch = sketch_from_examples(LOCATIONS)
    registry.define(replace(sketch, facet="part_2").definition("location"))
    registry.define(replace(sketch, sensitive=True).definition("secret"))
    assert (registry.facet("location"), registry.is_sensitive("location")) == ("part_2", False)
    assert (registry.facet("secret"), registry.is_sensitive("secret")) == ("", True)
    assert (registry.facet("email"), registry.is_sensitive("nir")) == ("domain", True)


def test_store(tmp_path: Path, caplog) -> None:
    registry = StructuredAnalyzerRegistry()
    store = DefinitionStore(tmp_path / "codes", registry)
    assert store.list() == [] == list(store.load())
    definition = store.save(sketch_from_examples(LOCATIONS).definition("location", "Étagère"))
    assert registry.create("location").validate("WH01A123").valid
    assert store.get("location") == definition
    assert store.get("other") is None
    changed = store.save({**definition, "label": "Rack"})
    assert registry.definition("location") == changed

    other = StructuredAnalyzerRegistry()
    (tmp_path / "codes" / "broken.json").write_text("{")
    (tmp_path / "codes" / "moved.json").write_text(json.dumps({"name": "x"}))
    (tmp_path / "codes" / "email.json").write_text(json.dumps({"name": "email"}))
    with caplog.at_level(logging.WARNING):
        assert DefinitionStore(tmp_path / "codes", other).load() == ("location",)
    for name in ("broken", "moved", "email"):
        assert name in caplog.text

    with pytest.raises(AnalyzerConflictError):
        store.save({"name": "email"})
    with pytest.raises(AnalyzerConfigError):
        store.save({"name": "É"})
    with pytest.raises(AnalyzerConfigError):
        store.delete("../location")
    store.delete("location")
    assert not registry.has("location")
    assert store.get("location") is None
    assert not list((tmp_path / "codes").glob("*.part"))


def test_a_definition_that_cannot_be_written_changes_nothing(tmp_path: Path) -> None:
    (tmp_path / "codes").write_text("a file, not a directory")
    registry = StructuredAnalyzerRegistry()
    store = DefinitionStore(tmp_path / "codes", registry)
    with pytest.raises(OSError, match="codes"):
        store.save({"name": "location"})
    assert not registry.has("location")
    registry.define({"name": "location"})
    with pytest.raises(OSError, match="codes"):
        store.save({"name": "location", "label": "x"})
    assert registry.definition("location") == {"name": "location", "normalize": [{"op": "strip"}]}
