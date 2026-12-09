"""Tests for whoosh.analysis.tokenizers (Charset, Path, Cached, helpers)."""

import pytest

from whoosh.analysis import (
    CharsetTokenizer,
    CommaSeparatedTokenizer,
    IDTokenizer,
    PathTokenizer,
    RegexTokenizer,
    SpaceSeparatedTokenizer,
)
from whoosh.analysis.tokenizers import CachedRegexTokenizer


def _texts(tok, value, **kw):
    return [t.text for t in tok(value, **kw)]


def _charmap():
    """Lowercase letters/digits map to themselves, uppercase folds, rest breaks."""
    m = {}
    for i in range(0x250):
        c = chr(i)
        if c.isalnum() and i < 128:
            m[i] = c.lower()
        else:
            m[i] = None
    return m


def test_charset_tokenizer_folds_and_splits():
    tok = CharsetTokenizer(_charmap())
    # tokenizers reuse one Token object: snapshot each yield
    toks = [
        (t.text, t.pos, t.startchar, t.endchar)
        for t in tok("Hello, World 42", positions=True, chars=True)
    ]
    assert [t[0] for t in toks] == ["hello", "world", "42"]
    assert [t[1] for t in toks] == [0, 1, 2]
    assert [t[2:] for t in toks] == [(0, 5), (7, 12), (13, 15)]


def test_charset_tokenizer_no_tokenize_and_start_offsets():
    tok = CharsetTokenizer(_charmap())
    (t,) = list(tok("A B", tokenize=False, positions=True, chars=True, start_pos=3, start_char=10))
    assert (t.text, t.pos, t.startchar, t.endchar) == ("A B", 3, 10, 13)


def test_charset_tokenizer_eq_and_non_unicode():
    m = _charmap()
    assert CharsetTokenizer(m) == CharsetTokenizer(dict(m))
    assert CharsetTokenizer(m) != CharsetTokenizer({})
    with pytest.raises(AssertionError):
        list(CharsetTokenizer(m)(b"bytes"))


def test_charset_tokenizer_keeporiginal_last_token():
    tok = CharsetTokenizer(_charmap())
    assert [t.original for t in tok("ab cd", keeporiginal=True)] == ["ab", "cd"]


def test_space_and_comma_separated():
    assert _texts(SpaceSeparatedTokenizer(), "hi there big-time, what's  up") == [
        "hi",
        "there",
        "big-time,",
        "what's",
        "up",
    ]
    assert _texts(CommaSeparatedTokenizer(), "hi there, what's , up") == [
        "hi there",
        "what's",
        "up",
    ]


def test_path_tokenizer_prefixes():
    tok = PathTokenizer()
    assert _texts(tok, "/a/b/c") == ["/a", "/a/b", "/a/b/c"]
    assert [(t.text, t.pos) for t in tok("/a/b", positions=True, start_pos=5)] == [
        ("/a", 5),
        ("/a/b", 6),
    ]
    with pytest.raises(AssertionError):
        list(tok(b"/a"))


def test_id_tokenizer_single_token():
    (t,) = list(IDTokenizer()("/a/b 123", positions=True, chars=True, start_pos=2, start_char=1))
    assert (t.text, t.pos, t.startchar, t.endchar) == ("/a/b 123", 3, 1, 9)  # pos is start_pos + 1


def test_cached_matches_regex_tokenizer():
    cached = CachedRegexTokenizer()
    plain = RegexTokenizer()
    text = "Alpha beta-gamma delta.epsilon"
    for _ in range(2):  # second pass served from cache
        a = [
            (t.text, t.pos, t.startchar, t.endchar)
            for t in cached(text, positions=True, chars=True)
        ]
        b = [
            (t.text, t.pos, t.startchar, t.endchar) for t in plain(text, positions=True, chars=True)
        ]
        assert a == b
        assert len(a) == 4


def test_cached_eviction_and_eq_repr():
    tok = CachedRegexTokenizer(maxsize=2)
    for s in ("one", "two", "three"):
        assert _texts(tok, s) == [s]
    assert len(tok._cache) == 2
    assert "one" not in tok._cache
    assert tok == CachedRegexTokenizer(maxsize=5)
    assert tok != RegexTokenizer()
    assert repr(tok).startswith("CachedRegexTokenizer(")


def test_cached_no_tokenize():
    tok = CachedRegexTokenizer()
    (t,) = list(tok("a b", tokenize=False, positions=True, chars=True, start_pos=1, start_char=4))
    assert (t.text, t.pos, t.startchar, t.endchar) == ("a b", 1, 4, 7)


def test_cached_keeporiginal_and_start_pos():
    tok = CachedRegexTokenizer()
    toks = [
        (t.text, t.original, t.pos)
        for t in tok("a b", positions=True, keeporiginal=True, start_pos=3)
    ]
    assert toks == [("a", "a", 3), ("b", "b", 4)]


def test_cached_start_char_not_doubled():
    tok = CachedRegexTokenizer()
    toks = [(t.startchar, t.endchar) for t in tok("ab cd", chars=True, start_char=10)]
    assert toks == [(10, 12), (13, 15)]


def test_cached_cache_ignores_flags():
    tok = CachedRegexTokenizer()
    list(tok("ab cd"))
    toks = [(t.startchar, t.endchar) for t in tok("ab cd", chars=True)]
    assert toks == [(0, 2), (3, 5)]


def test_cached_reuse_with_different_start_char_and_keeporiginal():
    tok = CachedRegexTokenizer()
    list(tok("ab cd", chars=True, start_char=10))
    toks = [
        (t.original, t.startchar, t.endchar)
        for t in tok("ab cd", chars=True, start_char=2, keeporiginal=True)
    ]
    assert toks == [("ab", 2, 4), ("cd", 5, 7)]
