"""Tests for the CJK bigram tokenizer and analyzer."""

from __future__ import annotations

import pickle

import pytest

from whoosh import fields
from whoosh.analysis import CJKAnalyzer, CJKBigramTokenizer
from whoosh.analysis.cjk import is_cjk
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser


def _texts(analyzer, text: str) -> list[str]:
    return [t.text for t in analyzer(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "東京は日本の首都です",
            ["東京", "京は", "は日", "日本", "本の", "の首", "首都", "都で", "です"],
        ),
        ("我们喜欢搜索引擎", ["我们", "们喜", "喜欢", "欢搜", "搜索", "索引", "引擎"]),
        ("한국어 검색 엔진", ["한국", "국어", "검색", "엔진"]),
        ("東京タワー and Tokyo 3.14", ["東京", "京タ", "タワ", "ワー", "and", "tokyo", "3.14"]),
        ("日", ["日"]),
        ("", []),
        ("Ünïcödé café", ["ünïcödé", "café"]),
    ],
)
def test_analyzer_tokens(text: str, expected: list[str]) -> None:
    """CJK runs become bigrams, other scripts become lowercase words."""
    assert _texts(CJKAnalyzer(), text) == expected


def test_positions_and_offsets() -> None:
    """Each bigram takes one position; offsets point into the original text."""
    tokens = [
        (t.text, t.pos, t.startchar, t.endchar)
        for t in CJKBigramTokenizer()(
            "ab 日本語", positions=True, chars=True, start_pos=5, start_char=10
        )
    ]
    assert tokens == [("ab", 5, 10, 12), ("日本", 6, 13, 15), ("本語", 7, 14, 16)]


def test_keeporiginal_and_no_tokenize() -> None:
    """``keeporiginal`` stores the text; ``tokenize=False`` yields the value whole."""
    tok = CJKBigramTokenizer()
    assert [t.original for t in tok("日本", keeporiginal=True)] == ["日本"]
    whole = [
        (t.text, t.pos, t.startchar, t.endchar)
        for t in tok("日本語", tokenize=False, positions=True, chars=True, start_pos=2)
    ]
    assert whole == [("日本語", 2, 0, 3)]


def test_stoplist_keeps_single_characters() -> None:
    """The stop filter removes listed words but keeps one-character CJK tokens."""
    analyzer = CJKAnalyzer(stoplist=frozenset({"the"}))
    assert _texts(analyzer, "the 日 cat") == ["日", "cat"]


def test_is_cjk() -> None:
    """Han, kana and Hangul are CJK; Latin letters and digits are not."""
    assert all(is_cjk(c) for c in "日ひカ한ー𠀋")
    assert not any(is_cjk(c) for c in "aZ9é ")


def _index(texts: list[str], **field_kwargs) -> RamStorage:
    storage = RamStorage()
    schema = fields.Schema(
        id=fields.ID(stored=True), body=fields.TEXT(analyzer=CJKAnalyzer(), **field_kwargs)
    )
    ix = storage.create_index(schema)
    with ix.writer() as writer:
        for i, text in enumerate(texts):
            writer.add_document(id=str(i), body=text)
    return storage


def _search(storage: RamStorage, query: str) -> list[str]:
    ix = storage.open_index()  # reopens through the safe unpickler
    with ix.searcher() as searcher:
        parsed = QueryParser("body", ix.schema).parse(query)
        return sorted(hit["id"] for hit in searcher.search(parsed))


def test_search_words_inside_cjk_sentences() -> None:
    """A word inside an unsegmented sentence is found after reopening the index."""
    storage = _index(["東京は日本の首都です", "我们喜欢搜索引擎", "한국어 검색 엔진"])
    assert _search(storage, "日本") == ["0"]
    assert _search(storage, "首都") == ["0"]
    assert _search(storage, "搜索") == ["1"]
    assert _search(storage, "검색") == ["2"]
    assert _search(storage, "北京") == []


def test_phrase_multitoken_query_requires_adjacent_bigrams() -> None:
    """With multitoken_query="phrase", a long query word must match in sequence."""
    texts = ["日本の首都", "首都の日本"]
    default = _index(texts)
    phrase = _index(texts, multitoken_query="phrase")
    # "日本の" gives the bigrams 日本 + 本の: both documents contain 日本,
    # only the first contains 本の.
    assert _search(default, "日本の") == ["0"]
    assert _search(phrase, "日本の") == ["0"]
    # "首都日本" gives 首都 + 都日 + 日本: no document has 都日.
    assert _search(phrase, "首都日本") == []


def test_analyzer_pickles() -> None:
    """The analyzer survives a pickle round trip unchanged."""
    analyzer = CJKAnalyzer()
    assert pickle.loads(pickle.dumps(analyzer)) == analyzer
