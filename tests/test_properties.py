"""Property-based tests (Hypothesis) pour le noyau legacy ``whoosh``.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import io
import math

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from whoosh.fields import ID, NUMERIC, STORED, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser
from whoosh.query import Term
from whoosh.util.varints import (
    decode_signed_varint,
    read_varint,
    read_varint_at,
    signed_varint,
    varint,
    varint_to_int,
)

settings.register_profile(
    "default-props",
    max_examples=50,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "ci",
    max_examples=50,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("default-props")

VOCAB = [
    "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
    "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
    "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey",
    "xray", "yankee", "zulu", "red", "green", "blue", "black",
]  # fmt: skip


# --------------------------------------------------------------------------
# qparser
# --------------------------------------------------------------------------

_printable = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=0x2FF, blacklist_categories=("Cs",)),
    max_size=60,
)
_syntax = st.text(alphabet="()[]{}\"'~^*?:+-!&|<>= \ab1", max_size=40)


@given(st.one_of(_printable, _syntax))
def test_qparser_never_raises_and_normalize_idempotent(text):
    schema = Schema(content=TEXT)
    q = QueryParser("content", schema).parse(text)
    assert isinstance(str(q), str)
    assert isinstance(repr(q), str)
    n1 = q.normalize()
    n2 = n1.normalize()
    assert n1 == n2


# --------------------------------------------------------------------------
# Index roundtrip
# --------------------------------------------------------------------------

_docs = st.lists(
    st.lists(st.sampled_from(VOCAB), min_size=0, max_size=8),
    min_size=1,
    max_size=15,
)


def _expected_hits(schema, docs, words):
    analyzer = schema["content"].analyzer
    out = {}
    for w in words:
        out[w] = {i for i, text in docs.items() if w in {t.text for t in analyzer(text)}}
    return out


def _actual_hits(ix, words):
    out = {}
    with ix.searcher() as s:
        assert s.doc_count() == ix.doc_count()
        for w in words:
            res = s.search(Term("content", w), limit=None)
            out[w] = {hit["id"] for hit in res}
    return out


@given(_docs, st.data())
def test_index_roundtrip_and_delete(word_lists, data):
    schema = Schema(id=ID(stored=True, unique=True), content=TEXT)
    docs = {f"d{i}": " ".join(ws) for i, ws in enumerate(word_lists)}
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for k, text in docs.items():
            w.add_document(id=k, content=text)
    assert ix.doc_count() == len(docs)
    assert _actual_hits(ix, VOCAB) == _expected_hits(schema, docs, VOCAB)

    to_delete = data.draw(st.sets(st.sampled_from(sorted(docs))))
    with ix.writer() as w:
        for k in to_delete:
            w.delete_by_term("id", k)
    remaining = {k: v for k, v in docs.items() if k not in to_delete}
    assert ix.doc_count() == len(remaining)
    assert _actual_hits(ix, VOCAB) == _expected_hits(schema, remaining, VOCAB)


# --------------------------------------------------------------------------
# Encodings
# --------------------------------------------------------------------------


@given(st.integers(min_value=0, max_value=2**70))
def test_varint_roundtrip(n):
    enc = varint(n)
    assert varint_to_int(enc) == n
    assert read_varint(io.BytesIO(enc).read) == n
    assert read_varint_at(b"xy" + enc, 2) == (n, 2 + len(enc))


@given(st.integers(min_value=-(2**62), max_value=2**62))
def test_signed_varint_roundtrip(n):
    assert decode_signed_varint(varint_to_int(signed_varint(n))) == n


@given(st.integers(min_value=0, max_value=2**40), st.integers(min_value=0, max_value=2**40))
def test_varint_length_monotonic(a, b):
    if a <= b:
        assert len(varint(a)) <= len(varint(b))


@pytest.mark.parametrize("bits", [8, 16, 32, 64])
@given(data=st.data())
def test_numeric_int_roundtrip_and_order(bits, data):
    f = NUMERIC(int, bits=bits, signed=True)
    lim = 2 ** (bits - 1)
    ints = st.integers(min_value=-lim, max_value=lim - 1)
    a, b = data.draw(ints), data.draw(ints)
    ea, eb = f.to_bytes(a), f.to_bytes(b)
    assert f.from_bytes(ea) == a
    assert (a < b) == (ea < eb)
    assert (a == b) == (ea == eb)


@given(st.integers(min_value=0, max_value=2**32 - 1), st.integers(min_value=0, max_value=2**32 - 1))
def test_numeric_unsigned_roundtrip_and_order(a, b):
    f = NUMERIC(int, bits=32, signed=False)
    ea, eb = f.to_bytes(a), f.to_bytes(b)
    assert f.from_bytes(ea) == a
    assert (a < b) == (ea < eb)


_floats = st.floats(allow_nan=False, allow_infinity=False, width=64)


@given(_floats, _floats)
def test_numeric_float_roundtrip_and_order(a, b):
    f = NUMERIC(float, bits=64, signed=True)
    ea, eb = f.to_bytes(a), f.to_bytes(b)
    assert f.from_bytes(ea) == a
    if a < b:
        assert ea < eb
    elif a > b:
        assert ea > eb


# --------------------------------------------------------------------------
# Stored fields
# --------------------------------------------------------------------------

_stored_value = st.one_of(
    st.text(max_size=30),
    st.integers(min_value=-(2**63), max_value=2**63),
    st.floats(allow_nan=False, allow_infinity=True),
    st.lists(st.text(max_size=10), max_size=5),
)


@given(st.lists(_stored_value, min_size=1, max_size=8))
def test_stored_fields_roundtrip(values):
    schema = Schema(id=ID(stored=True), payload=STORED)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i, v in enumerate(values):
            w.add_document(id=str(i), payload=v)
    with ix.searcher() as s:
        got = {d["id"]: d["payload"] for d in s.all_stored_fields()}
    for i, v in enumerate(values):
        g = got[str(i)]
        assert g == v
        assert type(g) is type(v)
        if isinstance(v, float):
            assert math.copysign(1, g) == math.copysign(1, v)
