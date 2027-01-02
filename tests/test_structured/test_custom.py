"""Identifiers described by data, and analyzers installed as packages."""

from __future__ import annotations

import json
import logging
import pickle
import sys
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.analysis.structured import (
    AnalyzerPlugin,
    CustomAnalyzer,
    EmailAnalyzer,
    PluginError,
    StructuredAnalyzer,
    StructuredAnalyzerBuilder,
    StructuredAnalyzerRegistry,
    installed_plugins,
    load_plugins,
    plugins,
)
from whoosh_modern.analysis.structured.registry import (
    AnalyzerConfigError,
    AnalyzerConflictError,
    get_registry,
)
from whoosh_modern.datasets.mapping import FieldMapping
from whoosh_modern.searching.parsing import parse_query

EXAMPLE = Path(__file__).parents[2] / "examples/whoosh-ng-analyzer-warehouse"


def _location() -> StructuredAnalyzerBuilder:
    return (
        StructuredAnalyzerBuilder("location", "Emplacement")
        .strip()
        .uppercase()
        .remove(" -")
        .pattern(r"WH(?P<site>\d{2})(?P<aisle>[A-Z])(?P<rack>\d{3})")
        .search_by("aisle")
        .facet("site")
    )


def test_builder() -> None:
    analyzer = _location().build()
    result = analyzer.analyze(" wh-01 a-123 ")
    assert result.normalized == "WH01A123"
    assert result.validation.valid
    assert result.components == {"site": "01", "aisle": "A", "rack": "123"}
    assert result.identifier_type == "location"
    assert [t.text for t in analyzer("wh-01 a-123")] == ["wh01a123", "a"]
    assert analyzer.validate("WH1").errors == ("format",)
    assert analyzer.facet == "site"
    definition = json.loads(json.dumps(_location().definition()))
    assert CustomAnalyzer(definition) == analyzer == pickle.loads(pickle.dumps(analyzer))


def test_every_operation() -> None:
    build = StructuredAnalyzerBuilder("code")
    build.strip().lowercase().replace("/", "-").remove_prefix("ref-").remove_suffix("-fr")
    build.zero_pad(6).add_prefix("x").add_suffix("z")
    analyzer = build.build()
    assert analyzer.normalize(" REF-1/2-FR ") == "x0001-2z"
    assert analyzer.normalize("x1z") == "x000x1z"
    assert analyzer.normalize("") == ""
    assert str(analyzer.validate("1").status) == "not_applicable"


@pytest.mark.parametrize(
    ("checksum", "good", "bad"),
    [
        ("gs1", "3017620422003", "3017620422004"),
        ("luhn", "79927398713", "79927398710"),
        ("mod97", "123482", "123483"),
    ],
)
def test_checks(checksum: str, good: str, bad: str) -> None:
    if checksum == "mod97":
        good = next(str(n) for n in range(123400, 123497) if n % 97 == 1)
        bad = str(int(good) + 1)
    analyzer = (
        StructuredAnalyzerBuilder("code")
        .length(len(good))
        .charset("digits")
        .checksum(checksum)
        .extract(head=r"^..", tail=r"(.)$")
        .build()
    )
    assert analyzer.validate(good).valid
    assert analyzer.validate(bad).errors == ("check_digit",)
    assert analyzer.validate("12A").errors == ("length", "characters")
    assert analyzer.validate("").errors == ("empty",)
    assert analyzer.extract(good) == {"head": good[:2], "tail": good[-1]}


@pytest.mark.parametrize(
    ("definition", "message"),
    [
        ({}, "name"),
        ({"name": "A b"}, "name"),
        ({"name": "a", "code": "x"}, "unknown key 'code'"),
        ({"name": "a", "normalize": [{"op": "eval"}]}, "unknown operation"),
        ({"name": "a", "normalize": ["upper"]}, "unknown operation"),
        ({"name": "a", "normalize": [{"op": "remove"}]}, "needs: characters"),
        ({"name": "a", "normalize": [{"op": "remove", "characters": 1}]}, "wrong characters"),
        ({"name": "a", "normalize": [{"op": "zero_pad", "length": 9999}]}, "at most"),
        ({"name": "a", "pattern": "("}, "pattern"),
        ({"name": "a", "pattern": ""}, "regular expression"),
        ({"name": "a", "pattern": "(a+)+b"}, "too many ways"),
        ({"name": "a", "pattern": "((?:x|[a-z]*)y?){2,}"}, "too many ways"),
        ({"name": "a", "components": {"x": "(a*)*"}}, "too many ways"),
        ({"name": "a", "searchable": ["x"]}, "no component 'x'"),
        ({"name": "a", "facet": "x"}, "no component 'x'"),
        ({"name": "a", "length": 0}, "length"),
        ({"name": "a", "length": [True]}, "length"),
        ({"name": "a", "charset": "emoji"}, "charset"),
        ({"name": "a", "checksum": "md5"}, "checksum"),
        ({"name": "a", "facet": object()}, "JSON"),
    ],
)
def test_wrong_definitions(definition: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        CustomAnalyzer(definition)
    with pytest.raises(AnalyzerConfigError):
        StructuredAnalyzerRegistry().define(definition)


def test_expressions_that_are_accepted() -> None:
    for pattern in (
        r"(a+)b+",
        r"[(+)]+x*",
        r"\(+\)+",
        r"(ab){2,3}c*",
        r"(a+){2}",
        r"(?:AB|CD)[0-9]{2,8}",
        r"(?i)(x)?(?(1)a|b)(?=c)c",
    ):
        CustomAnalyzer({"name": "a", "pattern": pattern})


def test_expressions_that_could_never_end() -> None:
    for pattern in (
        "(a|a)*b",
        "(a|ab)+c",
        "((a{1,9}){1,9}){1,9}",
        "a?" * 30 + "a" * 30,
        ".*.*.*.*x",
        "(?:(?:a{1,2}){9}){9}",
    ):
        with pytest.raises(ValueError, match="too many ways"):
            CustomAnalyzer({"name": "a", "pattern": pattern})
    with pytest.raises(ValueError, match="too many ways"):  # tried at each position
        CustomAnalyzer({"name": "a", "components": {"x": ".*a.*b.*c"}})


def test_values_are_bounded() -> None:
    growing = [{"op": "replace", "old": "a", "new": "a" * 50}] * 10
    analyzer = CustomAnalyzer({"name": "a", "normalize": growing})
    assert analyzer.normalize("a") == "a"
    assert analyzer.normalize("b" * 1000) == "b" * 1000
    assert analyzer.validate("b" * 1000).errors == ("too_long",)
    assert analyzer.extract("b" * 1000) == {}


def test_definitions_in_a_registry() -> None:
    registry = StructuredAnalyzerRegistry()
    definition = _location().definition()
    registry.define(definition)
    registry.define(definition)  # the same again is fine
    assert registry.create("location").validate("WH01A123").valid
    assert registry.create("location", {"components": []}).components == ()
    assert registry.definition("location") == definition
    assert registry.definition("email") is None
    with pytest.raises(AnalyzerConfigError, match="no option 'definition'"):
        registry.create("location", {"definition": {}})
    other = {**definition, "label": "x"}
    with pytest.raises(AnalyzerConflictError):
        registry.define(other)
    with pytest.raises(AnalyzerConflictError):
        registry.define({"name": "email"})
    registry.define(other, replace=True)
    registry.unregister("location")
    assert not registry.has("location")


def test_in_a_mapping_and_an_index() -> None:
    mapping = FieldMapping(
        "loc",
        role="text",
        analyzer="custom",
        analyzer_options={"definition": _location().definition()},
    )
    mapping = FieldMapping.from_dict(json.loads(json.dumps(mapping.to_dict())))
    schema = Schema(key=ID(stored=True), loc=mapping.whoosh_field())
    storage = RamStorage()
    writer = storage.create_index(schema).writer()
    writer.add_document(key="1", loc="wh-01 a-123")
    writer.commit()
    with storage.open_index().searcher() as searcher:
        for text in ("WH01A123", "wh-01 a-123", "a"):
            assert len(searcher.search(parse_query(text, searcher.schema))) == 1, text


def test_sensitive_identifiers_are_not_found_by_a_part() -> None:
    private = StructuredAnalyzerBuilder("file").pattern(r"\d{6}").sensitive().build()
    schema = Schema(file=TEXT(analyzer=private), title=TEXT)
    index = RamStorage().create_index(schema)
    writer = index.writer()
    writer.add_document(file="123456", title="123456")
    writer.commit()
    with index.searcher() as searcher:
        for text, count in (
            ("file:123456", 1),
            ("file:1234*", 0),
            ("file:?23456", 0),
            ("file:[123000 TO 124000]", 0),
            ("title:1234*", 1),
            ("1234*", 1),  # by the title
        ):
            assert len(searcher.search(parse_query(text, schema))) == count, text


class _Versioned(StructuredAnalyzer):
    name = "versioned"
    version = "1.2.0"


def test_an_index_remembers_the_version(monkeypatch, caplog) -> None:
    saved = pickle.dumps(_Versioned())
    with caplog.at_level(logging.WARNING):
        monkeypatch.setattr(_Versioned, "version", "1.9.0")
        assert pickle.loads(saved) == _Versioned()
        assert not caplog.records
        monkeypatch.setattr(_Versioned, "version", "2.0.0")
        pickle.loads(saved)
    assert "rebuild the index" in caplog.text


# -- plugins ---------------------------------------------------------------


@pytest.fixture
def warehouse(monkeypatch):
    """Make the example package importable, without installing it."""
    monkeypatch.syspath_prepend(str(EXAMPLE))
    yield "whoosh_ng_analyzer_warehouse:plugin"
    sys.modules.pop("whoosh_ng_analyzer_warehouse", None)


def _install(monkeypatch, **targets: str) -> None:
    points = [EntryPoint(n, t, plugins.ENTRY_POINT_GROUP) for n, t in targets.items()]
    monkeypatch.setattr(plugins.metadata, "entry_points", lambda group: points)


def test_example_package(monkeypatch, warehouse) -> None:
    _install(monkeypatch, warehouse=warehouse)
    assert [p.name for p in installed_plugins()] == ["warehouse"]
    assert "whoosh_ng_analyzer_warehouse" not in sys.modules  # known, not run
    registry = StructuredAnalyzerRegistry()
    with pytest.raises(AnalyzerConfigError, match="installed but not loaded"):
        registry.create("warehouse")
    assert load_plugins(registry, ["warehouse"]) == ("warehouse_location", "warehouse_bin")
    assert registry.create("warehouse_location").validate("WH-01 A-123").valid
    analyzer = registry.create("warehouse_bin")
    good = f"4711-{analyzer.letters[4711 % 23]}"
    assert analyzer.validate(good).valid
    assert analyzer.extract(good) == {"number": "4711"}


def test_plugins_named_by_the_environment(monkeypatch, warehouse, caplog) -> None:
    _install(monkeypatch, warehouse=warehouse, broken="no_such_module:x")
    for value, loaded in (("", False), ("warehouse", True), ("all", True), ("other", False)):
        monkeypatch.setenv(plugins.PLUGINS_VARIABLE, value)
        get_registry.cache_clear()
        assert get_registry().has("warehouse_bin") is loaded, value
    assert "'broken' skipped" in caplog.text
    assert "'other' is not installed" in caplog.text
    get_registry.cache_clear()


class _Bad(StructuredAnalyzer):
    name = "email"


@pytest.mark.parametrize(
    ("target", "message"),
    [
        (object(), "is expected"),
        (AnalyzerPlugin("", "1", (EmailAnalyzer,)), "name and a version"),
        (AnalyzerPlugin("p", "x", (EmailAnalyzer,)), "name and a version"),
        (AnalyzerPlugin("p", "1", ()), "no analyzer"),
        (AnalyzerPlugin("p", "1", (_Versioned,), min_version="99"), "99 or later"),
        (AnalyzerPlugin("p", "1", (_Versioned,), max_version="7.0"), "before 7.0"),
        (AnalyzerPlugin("p", "1", (_Versioned,), requires=("no-such-package",)), "not installed"),
        (AnalyzerPlugin("p", "1", (_Versioned, _Bad)), "already"),
        (AnalyzerPlugin("p", "1", (_Versioned, {"name": "é"})), "definition"),
    ],
)
def test_plugins_that_are_refused(monkeypatch, target, message: str) -> None:
    monkeypatch.setattr(plugins, "_own_version", lambda: "8.0.0")
    monkeypatch.setattr(EntryPoint, "load", lambda self: target)
    _install(monkeypatch, p="x:y")
    registry = StructuredAnalyzerRegistry()
    before = registry.list()
    with pytest.raises(PluginError, match=message):
        load_plugins(registry, ["p"])
    assert registry.list() == before  # all of it or nothing
    assert load_plugins(registry) == ()  # "all" skips it


def test_simple_targets(monkeypatch) -> None:
    for target, name in ((_Versioned, "versioned"), (_location().definition(), "location")):
        monkeypatch.setattr(EntryPoint, "load", lambda self, t=target: t)
        _install(monkeypatch, p="x:y")
        registry = StructuredAnalyzerRegistry()
        assert load_plugins(registry, ["p"]) == (name,)


def test_versions() -> None:
    assert plugins._numbers("8.2.0rc1") == (8, 2)
    assert plugins._numbers("8") < plugins._numbers("8.0.1")
