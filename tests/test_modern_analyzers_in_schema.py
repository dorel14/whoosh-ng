"""Modern analyzers used as schema field analyzers (index, reopen, search)."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh import fields
from whoosh.analysis import LanguageAnalyzer
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser
from whoosh_modern.analysis import (
    AutoCompleteAnalyzer,
    CachedStemmingAnalyzer,
    EdgeNgramAnalyzer,
)
from whoosh_modern.analysis.presets import AnalyzerPresets
from whoosh_modern.linguistics.analyzers import MultiLanguageAnalyzer

_PRESETS = [
    "autocomplete",
    "partial_match",
    "fuzzy",
    "code_search",
    "documentation",
    "ecommerce",
    "blog",
    "multilingual",
]

_CASES: list[tuple[str, Any, str]] = [
    ("cached", lambda: CachedStemmingAnalyzer(LanguageAnalyzer("en")), "cats"),
    ("autocomplete_cls", AutoCompleteAnalyzer, "runn"),
    ("edge_ngram", EdgeNgramAnalyzer, "runn"),
    ("multilang", MultiLanguageAnalyzer, "cats"),
    *[
        (
            f"preset_{n}",
            getattr(AnalyzerPresets, n),
            "runn" if n in ("autocomplete", "partial_match") else "cats",
        )
        for n in _PRESETS
    ],
]


@pytest.mark.parametrize(("name", "factory", "term"), _CASES, ids=[c[0] for c in _CASES])
def test_analyzer_roundtrip_in_schema(name: str, factory: Any, term: str) -> None:
    storage = RamStorage()
    ix = storage.create_index(fields.Schema(body=fields.TEXT(analyzer=factory())))
    w = ix.writer()
    w.add_document(body="running cats")
    w.commit()
    ix2 = storage.open_index()
    with ix2.searcher() as s:
        q = QueryParser("body", ix2.schema).parse(term)
        assert len(s.search(q)) == 1


@pytest.mark.parametrize(
    "factory", [AutoCompleteAnalyzer, EdgeNgramAnalyzer, MultiLanguageAnalyzer]
)
def test_positions_and_mode(factory: Any) -> None:
    analyzer = factory()
    toks = list(analyzer("hello world", positions=True, mode="index"))
    assert toks
    assert all(hasattr(t, "pos") for t in toks)
    assert list(analyzer("hello world", mode="query"))
    assert list(analyzer("hello")) is not None


def test_cached_positions_and_plain_call() -> None:
    analyzer = CachedStemmingAnalyzer(LanguageAnalyzer("en"))
    assert analyzer("running cats") == analyzer("running cats")
    # Whoosh reuses one Token object, so read pos while iterating.
    assert [t.pos for t in analyzer("running cats", positions=True)] == [0, 1]
    assert CachedStemmingAnalyzer()("x", positions=True) == []


def test_cached_analyzer_keeps_every_token() -> None:
    """Plain calls return every token, not N copies of the last reused Token."""
    from whoosh.analysis import LanguageAnalyzer
    from whoosh_modern.analysis import CachedStemmingAnalyzer

    analyzer = CachedStemmingAnalyzer(LanguageAnalyzer("en"))
    assert analyzer("running cats quickly") == ["run", "cat", "quick"]
    assert analyzer("running cats quickly") == ["run", "cat", "quick"]  # cached


def test_multilingual_preset_indexes_every_word() -> None:
    """The multilingual analyzer indexes each word, not only the last one."""
    from whoosh import fields
    from whoosh.filedb.filestore import RamStorage
    from whoosh_modern.analysis import AnalyzerPresets

    storage = RamStorage()
    ix = storage.create_index(
        fields.Schema(body=fields.TEXT(analyzer=AnalyzerPresets.multilingual()))
    )
    with ix.writer() as writer:
        writer.add_document(body="running cats quickly")
    with storage.open_index().searcher() as searcher:
        lexicon = set(searcher.lexicon("body"))
    assert {b"run", b"cat"} <= lexicon
