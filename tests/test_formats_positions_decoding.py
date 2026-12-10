"""Regression tests for posting value decoding in ``whoosh.formats``.

The varint value written by ``Positions.encode`` ends with ``b"."`` (0x2E)
whenever the last delta is 46; it used to be taken for a legacy pickled
value, which broke phrase queries on large enough indexes.
"""

from __future__ import annotations

import random
from pickle import dumps

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.formats import Characters, Positions
from whoosh.qparser import QueryParser
from whoosh.system import pack_uint


@pytest.mark.parametrize(
    "positions",
    [[0, 46], [5, 51], [46], [0, 1, 2, 48], [100, 146, 300, 346], [0, 46 + 128 * 3]],
)
def test_positions_roundtrip_when_value_ends_with_dot(positions: list[int]) -> None:
    fmt = Positions()
    value = fmt.encode(positions)
    assert fmt.decode_positions(value) == positions
    assert fmt.decode_frequency(value) == len(positions)


def test_positions_roundtrip_random() -> None:
    rng = random.Random(7)
    fmt = Positions()
    for _ in range(2000):
        positions = sorted(rng.sample(range(5000), rng.randint(1, 30)))
        assert fmt.decode_positions(fmt.encode(positions)) == positions


def test_characters_roundtrip_when_value_ends_with_dot() -> None:
    fmt = Characters()
    # Last encoded varint is endchar - startchar == 46.
    poslist = [(0, 0, 3), (4, 10, 56)]
    value = fmt.encode(poslist)
    assert value.endswith(b".")
    assert fmt.decode_characters(value) == poslist
    assert fmt.decode_positions(value) == [0, 4]


@pytest.mark.parametrize("strip_dot", [False, True])
def test_positions_legacy_pickled_value(strip_dot: bool) -> None:
    deltas = [3, 4, 46]
    value = pack_uint(len(deltas)) + dumps(deltas, 2)
    if strip_dot:
        value = value[:-1]
    assert Positions().decode_positions(value) == [3, 7, 53]


@pytest.mark.parametrize("strip_dot", [False, True])
def test_characters_legacy_pickled_value(strip_dot: bool) -> None:
    codes = [(0, 0, 3), (4, 7, 46)]
    value = pack_uint(len(codes)) + dumps(codes, 2)
    if strip_dot:
        value = value[:-1]
    fmt = Characters()
    assert fmt.decode_characters(value) == [(0, 0, 3), (4, 10, 56)]
    assert fmt.decode_positions(value) == [0, 4]


def test_phrase_query_with_position_delta_46() -> None:
    schema = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT)
    ix = RamStorage().create_index(schema)
    filler = " ".join(["filler"] * 45)
    with ix.writer() as w:
        # "alpha" at positions 0 and 46: its last position delta is 46.
        w.add_document(id="hit", body=f"alpha {filler} alpha beta")
        w.add_document(id="miss", body=f"alpha {filler} beta alpha")
    with ix.searcher() as s:
        results = s.search(QueryParser("body", schema).parse('"alpha beta"'))
        assert [hit["id"] for hit in results] == ["hit"]
