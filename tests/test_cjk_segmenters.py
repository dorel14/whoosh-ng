"""Tests for the dictionary segmenters (jieba, janome, kiwi) and their versioning."""

from __future__ import annotations

import sys
import types
import warnings
from pathlib import Path
from typing import Any

import pytest

from whoosh.analysis import segmenters
from whoosh.analysis.segmenters import (
    ChineseAnalyzer,
    JanomeTokenizer,
    JapaneseAnalyzer,
    JiebaTokenizer,
    KiwiTokenizer,
    KoreanAnalyzer,
    SegmenterVersionWarning,
)
from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in, open_dir
from whoosh.qparser import QueryParser

# -- stand-in libraries (CI does not install them) ----------------------------


def _fake_jieba() -> types.ModuleType:
    module = types.ModuleType("jieba")

    class Tokenizer:
        def tokenize(self, text: str, mode: str = "default", HMM: bool = True):  # noqa: N803
            words = ["北京", "清华", "大学", "，", " ", "OK"]
            pos = 0
            for word in words:
                start = text.find(word, pos)
                if start < 0:
                    continue
                pos = start + len(word)
                yield word, start, pos
                if mode == "search" and word == "清华":
                    yield "华", start + 1, start + 2

    module.Tokenizer = Tokenizer  # type: ignore[attr-defined]
    module.setLogLevel = lambda level: None  # type: ignore[attr-defined]
    return module


def _fake_janome() -> tuple[types.ModuleType, types.ModuleType]:
    package = types.ModuleType("janome")
    sub = types.ModuleType("janome.tokenizer")

    class Tok:
        def __init__(self, surface: str, base_form: str) -> None:
            self.surface = surface
            self.base_form = base_form

    class Tokenizer:
        def tokenize(self, text: str):
            for surface, base in (
                ("寿司", "寿司"),
                ("を", "を"),
                ("食べ", "食べる"),
                ("た", "た"),
                ("。", "*"),
            ):
                if surface in text:
                    yield Tok(surface, base)

    sub.Tokenizer = Tokenizer  # type: ignore[attr-defined]
    package.tokenizer = sub  # type: ignore[attr-defined]
    return package, sub


def _fake_kiwi() -> types.ModuleType:
    module = types.ModuleType("kiwipiepy")

    class Tok:
        def __init__(self, form: str, tag: str, start: int) -> None:
            self.form, self.tag, self.start, self.len = form, tag, start, len(form)

    class Kiwi:
        def tokenize(self, text: str):
            return [
                Tok("서울", "NNP", 0),
                Tok("에", "JKB", 2),
                Tok("가", "VV", 4),
                Tok("ㅂ니다", "EF", 5),
            ]

    module.Kiwi = Kiwi  # type: ignore[attr-defined]
    return module


@pytest.fixture
def fake_libs(monkeypatch: pytest.MonkeyPatch) -> None:
    janome, janome_tok = _fake_janome()
    monkeypatch.setitem(sys.modules, "jieba", _fake_jieba())
    monkeypatch.setitem(sys.modules, "janome", janome)
    monkeypatch.setitem(sys.modules, "janome.tokenizer", janome_tok)
    monkeypatch.setitem(sys.modules, "kiwipiepy", _fake_kiwi())


def _texts(analyzer: Any, text: str, **kwargs: Any) -> list[Any]:
    return [
        (t.text, t.pos, t.startchar, t.endchar)
        for t in analyzer(text, positions=True, chars=True, **kwargs)
    ]


def test_jieba_words_offsets_and_search_mode(fake_libs: None) -> None:
    text = "北京清华大学，OK"
    assert _texts(JiebaTokenizer(search=False), text) == [
        ("北京", 0, 0, 2),
        ("清华", 1, 2, 4),
        ("大学", 2, 4, 6),
        ("OK", 3, 7, 9),
    ]
    assert [t for t, *_ in _texts(JiebaTokenizer(), text)] == ["北京", "清华", "华", "大学", "OK"]


def test_janome_surface_and_base_form(fake_libs: None) -> None:
    text = "寿司を食べた。"
    assert _texts(JanomeTokenizer(), text) == [
        ("寿司", 0, 0, 2),
        ("を", 1, 2, 3),
        ("食べ", 2, 3, 5),
        ("た", 3, 5, 6),
    ]
    assert [t for t, *_ in _texts(JanomeTokenizer(base_form=True), text)] == [
        "寿司",
        "を",
        "食べる",
        "た",
    ]


def test_kiwi_content_only(fake_libs: None) -> None:
    assert [t for t, *_ in _texts(KiwiTokenizer(), "서울에 갑니다")] == ["서울", "가"]
    assert len(_texts(KiwiTokenizer(content_only=False), "서울에 갑니다")) == 4


def test_tokenize_false_keeps_value(fake_libs: None) -> None:
    [token] = list(JiebaTokenizer()("北京", tokenize=False, positions=True, chars=True))
    assert (token.text, token.pos, token.endchar) == ("北京", 0, 2)


def test_analyzers_lowercase_and_stoplist(fake_libs: None) -> None:
    assert [t.text for t in ChineseAnalyzer(search=False)("北京 OK")] == ["北京", "ok"]
    assert [t.text for t in ChineseAnalyzer(search=False, stoplist=["北京"])("北京 OK")] == ["ok"]
    assert [t.text for t in JapaneseAnalyzer(base_form=True)("食べた")] == ["食べる", "た"]
    assert [t.text for t in KoreanAnalyzer()("서울에 갑니다")] == ["서울", "가"]


def test_missing_library_says_which_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "kiwipiepy", None)
    with pytest.raises(ImportError, match=r"whoosh-ng\[korean\]"):
        list(KiwiTokenizer()("서울"))


def test_equality_ignores_versions_and_engine(fake_libs: None) -> None:
    a, b = JiebaTokenizer(), JiebaTokenizer()
    b.library_versions = {"jieba": "0.0"}
    list(a("北京"))
    assert a == b
    assert hash(a) == hash(b)
    assert a != JiebaTokenizer(search=False)
    assert "search=True" in repr(a)


def test_index_round_trip_and_version_warning(
    fake_libs: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(segmenters, "stemmer_library_version", lambda dist: "1.0")
    schema = Schema(id=ID(stored=True), body=TEXT(analyzer=ChineseAnalyzer()))
    ix = create_in(str(tmp_path), schema)
    with ix.writer() as writer:
        writer.add_document(id="1", body="北京清华大学")

    with warnings.catch_warnings():
        warnings.simplefilter("error", SegmenterVersionWarning)
        reopened = open_dir(str(tmp_path))  # same version: no warning
        with reopened.searcher() as searcher:
            q = QueryParser("body", reopened.schema).parse("大学")
            assert [hit["id"] for hit in searcher.search(q)] == ["1"]

    monkeypatch.setattr(segmenters, "stemmer_library_version", lambda dist: "2.0")
    with pytest.warns(SegmenterVersionWarning, match="jieba 1.0"):
        _ = open_dir(str(tmp_path)).schema


def test_unknown_saved_version_does_not_warn(fake_libs: None) -> None:
    tokenizer = JiebaTokenizer()
    state = tokenizer.__getstate__()
    state["library_versions"] = {"jieba": None}
    clone = JiebaTokenizer.__new__(JiebaTokenizer)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        clone.__setstate__(state)
    assert clone == tokenizer


# -- multi-language analyzer ---------------------------------------------------


def test_multilanguage_uses_bigrams_without_library(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.util

    from whoosh_modern.linguistics.analyzers import MultiLanguageAnalyzer, _CJKLanguageAnalyzer

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    analyzer = _CJKLanguageAnalyzer("zh")
    assert [t.text for t in analyzer("北京大学")] == ["北京", "京大", "大学"]
    assert MultiLanguageAnalyzer(["zh", "en"])


def test_multilanguage_uses_segmenter_with_library(
    fake_libs: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    from whoosh_modern.linguistics.analyzers import _CJKLanguageAnalyzer

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    analyzer = _CJKLanguageAnalyzer("ja")
    assert [t.text for t in analyzer("寿司を食べた。")] == ["寿司", "を", "食べ", "た"]
    assert analyzer.build() is analyzer.build()


# -- real libraries (when installed) -------------------------------------------


def test_real_jieba() -> None:
    pytest.importorskip("jieba")
    words = [t.text for t in ChineseAnalyzer(search=False)("我来到北京清华大学")]
    assert "清华大学" in words
    assert "北京" in words


def test_real_janome() -> None:
    pytest.importorskip("janome")
    words = [t.text for t in JapaneseAnalyzer(base_form=True)("寿司を食べた")]
    assert words[:3] == ["寿司", "を", "食べる"]
