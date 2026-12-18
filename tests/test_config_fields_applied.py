"""Tests that the configuration's fields shape the index: analyzers, stem overrides, sortable."""

from __future__ import annotations

import pickle
from typing import Any

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern import SearchApplication
from whoosh_modern.config.engines.analyzer import AnalyzerEngine
from whoosh_modern.config.engines.schema import SchemaEngine
from whoosh_modern.config.models import FieldConfig, WhooshNGConfig
from whoosh_modern.linguistics.dictionary_stem_override import (
    DictionaryStemOverride,
    OverrideStemFilter,
)
from whoosh_modern.storage import FileStorage


def _texts(analyzer: Any, text: str) -> list[str]:
    return [t.text for t in analyzer(text)]


def test_french_stemming_and_stopwords() -> None:
    config = WhooshNGConfig(
        fields={"title": FieldConfig(language="fr", stemming=True, stopwords=True)}
    )
    analyzer = AnalyzerEngine(config).build()["title"]
    # "les" is not in the Snowball French stop list; "des" is.
    assert _texts(analyzer, "Des chevaux mangeaient") == ["cheval", "mang"]


def test_stopwords_only_and_default_language() -> None:
    config = WhooshNGConfig(
        languages={"default": "fr"},
        fields={
            "a": FieldConfig(stopwords=True, language="auto"),
            "b": FieldConfig(stemming=True),
            "c": FieldConfig(stopwords=True, language="xx"),
        },
    )
    engine = AnalyzerEngine(config)
    analyzers = engine.build()
    assert _texts(analyzers["a"], "des chevaux") == ["chevaux"]
    assert engine.language_for(config.fields["b"]) == "fr"
    assert _texts(analyzers["c"], "the horses") == ["horses"]  # generic English stoplist
    assert engine.language_for(FieldConfig()) == "fr"
    assert AnalyzerEngine(WhooshNGConfig()).language_for(FieldConfig()) == "en"


def test_unknown_stemming_language_raises() -> None:
    config = WhooshNGConfig(fields={"t": FieldConfig(stemming=True, language="xx")})
    with pytest.raises(ValueError, match="no stemmer for language 'xx'"):
        AnalyzerEngine(config).build()


def test_stem_overrides_field_wins_over_global() -> None:
    config = WhooshNGConfig(
        fields={
            "t": FieldConfig(
                language="en", stemming=True, dictionary_stem_overrides={"mice": "mouse"}
            )
        }
    )
    analyzer = AnalyzerEngine(config, {"mice": "rodent", "geese": "goose"}).build()["t"]
    assert _texts(analyzer, "Mice geese running") == ["mouse", "goose", "run"]


def test_override_filter_pickles_and_compares() -> None:
    f = OverrideStemFilter(lang="en", overrides={"mice": "mouse"}, ignore=["running"])
    clone = pickle.loads(pickle.dumps(f))
    assert clone == f
    assert hash(clone) == hash(f)
    assert f != OverrideStemFilter(lang="en")
    assert f != "x"
    from whoosh.analysis import Token

    tokens = [Token(text=w) for w in ("mice", "running", "jumped")]
    stopped = Token(text="cats")
    stopped.stopped = True
    assert [t.text for t in clone([*tokens, stopped])] == ["mouse", "running", "jump", "cats"]


def test_schema_engine_types_and_options() -> None:
    config = WhooshNGConfig(
        fields={
            "title": FieldConfig(type="text", language="en", stemming=True),
            "plain": FieldConfig(type="text", sortable=True),
            "tags": FieldConfig(type="keyword", sortable=True),
            "price": FieldConfig(type="numeric", sortable=True, stored=False),
            "when": FieldConfig(type="datetime", sortable=True),
            "ok": FieldConfig(type="boolean"),
            "sku": FieldConfig(type="id", sortable=True),
            "other": FieldConfig(type="mystery"),
        }
    )
    schema = SchemaEngine(config).build()
    assert _texts(schema["title"].analyzer, "running") == ["run"]
    for name in ("plain", "tags", "price", "when", "sku"):
        assert schema[name].column_type is not None, name
    assert not schema["price"].stored
    assert isinstance(schema["other"], TEXT)


class _Source:
    name = "articles"

    def discover_schema(self) -> Schema:
        return Schema(id=ID(stored=True), body=TEXT(stored=True))

    def iter_documents(self) -> Any:
        return iter(
            [
                {"id": "1", "body": "Les chevaux courent"},
                {"id": "2", "body": "Un cheval blanc"},
                {"id": "3", "body": "Des souris grises"},
            ]
        )

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield list(self.iter_documents())

    def health_check(self) -> bool:
        return True


def test_application_applies_configured_fields(tmp_path: Any) -> None:
    config = WhooshNGConfig(
        fields={"body": FieldConfig(type="text", language="fr", stemming=True, stopwords=True)}
    )
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        config=config,
        dictionary_stem_overrides={"souris": "rongeur"},
    )
    app.build()
    try:
        # "chevaux" and "cheval" share the stem "cheval" only with French stemming.
        assert sorted(hit["id"] for hit in app.search("body:chevaux")) == ["1", "2"]
        assert [hit["id"] for hit in app.search("body:souris")] == ["3"]
        with app.index.searcher() as searcher:
            assert b"rongeur" in set(searcher.lexicon("body"))
    finally:
        app.close()


def test_constructor_fields_win_over_config(tmp_path: Any) -> None:
    config = WhooshNGConfig(fields={"body": FieldConfig(language="fr", stemming=True)})
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        config=config,
        fields={"body": TEXT(stored=True)},
    )
    app.build()
    try:
        assert [hit["id"] for hit in app.search("body:chevaux")] == ["1"]
    finally:
        app.close()


def test_dictionary_stem_override_rules_copy() -> None:
    override = DictionaryStemOverride({"a": "b"})
    rules = override.rules
    rules["x"] = "y"
    assert override.rules == {"a": "b"}


def test_filter_inequality_does_not_recurse() -> None:
    from whoosh.analysis import LowercaseFilter, StopFilter

    assert LowercaseFilter() != StopFilter()
    assert not (LowercaseFilter() != LowercaseFilter())  # noqa: SIM202 (tests __ne__)


def _build_app(tmp_path: Any, language: str) -> SearchApplication:
    config = WhooshNGConfig(fields={"body": FieldConfig(language=language, stemming=True)})
    return SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path)), config=config)


def test_rebuild_with_same_config_keeps_index(tmp_path: Any) -> None:
    first = _build_app(tmp_path, "fr")
    first.build()
    first.close()
    second = _build_app(tmp_path, "fr")
    second.build()  # the pickled analyzer compares equal: no mismatch
    second.close()


def test_analyzer_only_change_raises_mismatch(tmp_path: Any) -> None:
    from whoosh_modern.exceptions import SchemaMismatchError

    first = _build_app(tmp_path, "fr")
    first.build()
    first.close()
    second = _build_app(tmp_path, "en")
    try:
        with pytest.raises(SchemaMismatchError, match="analysis"):
            second.build()
    finally:
        second.close()


def test_schema_compare_ignores_snowball_bookkeeping() -> None:
    from whoosh.analysis import LanguageAnalyzer
    from whoosh_modern.schema_discovery import compare_schemas

    old = Schema(t=TEXT(analyzer=LanguageAnalyzer("fr")))
    new = Schema(t=TEXT(analyzer=LanguageAnalyzer("fr")))
    # Old pickles predate the per-instance snowball_version attribute.
    for component in old["t"].analyzer.items:
        vars(component).pop("snowball_version", None)
    assert not compare_schemas(old, new)
    assert compare_schemas(old, Schema(t=TEXT(analyzer=LanguageAnalyzer("de"))))


def test_override_keys_match_case_insensitively() -> None:
    config = WhooshNGConfig(
        fields={"t": FieldConfig(stemming=True, dictionary_stem_overrides={"Paris": "paris"})}
    )
    analyzer = AnalyzerEngine(config).build()["t"]
    assert _texts(analyzer, "Paris") == ["paris"]


def test_schema_compare_sees_other_filter_settings() -> None:
    from whoosh.analysis import CharsetFilter, IntraWordFilter, RegexTokenizer, StopFilter
    from whoosh.support.charset import accent_map
    from whoosh_modern.schema_discovery import compare_schemas

    def schema(analyzer: Any) -> Schema:
        return Schema(t=TEXT(analyzer=analyzer))

    tok = RegexTokenizer
    assert compare_schemas(
        schema(tok() | StopFilter(renumber=True)), schema(tok() | StopFilter(renumber=False))
    )
    assert compare_schemas(
        schema(tok() | IntraWordFilter(mergewords=False)),
        schema(tok() | IntraWordFilter(mergewords=True)),
    )
    assert compare_schemas(
        schema(tok() | CharsetFilter(accent_map)), schema(tok() | CharsetFilter({}))
    )
