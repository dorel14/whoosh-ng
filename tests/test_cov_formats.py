"""Coverage tests for the posting formats in ``whoosh.formats``."""

from __future__ import annotations

from pickle import dumps

import pytest

from whoosh.analysis import StandardAnalyzer
from whoosh.formats import (
    CharacterBoosts,
    Characters,
    Existence,
    Format,
    Frequency,
    PositionBoosts,
    Positions,
    tokens,
)
from whoosh.system import pack_uint

AN = StandardAnalyzer(stoplist=None)


def test_format_base() -> None:
    f = Format(field_boost=2.0)
    assert f == Format(field_boost=2.0)
    assert f != Format(field_boost=3.0)
    assert "Format" in repr(f)
    assert f.fixed_value_size() is None
    assert not f.supports("frequency")
    with pytest.raises(NotImplementedError):
        f.word_values("x", AN)
    assert Frequency().fixed_value_size() == 4


def test_tokens_from_pretokenized() -> None:
    assert [t.text for t in tokens(["a", "b"], AN, {})] == ["a", "b"]


def test_existence() -> None:
    f = Existence(field_boost=2.0)
    vals = sorted(f.word_values("a b a", AN))
    assert [v[0] for v in vals] == ["a", "b"]
    assert f.encode(1) == b""
    assert f.decode_frequency(b"") == 1
    assert f.decode_weight(b"") == 2.0
    assert f.combine([b"", b""]) == b""
    assert f.decode_as("frequency", b"") == 1


def test_frequency() -> None:
    f = Frequency(field_boost=2.0)
    vals = {w: (fr, wt, v) for w, fr, wt, v in f.word_values("a b a", AN)}
    assert vals["a"][0] == 2
    assert vals["a"][1] == 4.0
    assert f.decode_frequency(vals["a"][2]) == 2
    assert f.decode_weight(vals["a"][2]) == 4.0
    assert f.decode_frequency(f.combine([pack_uint(2), pack_uint(3)])) == 5


def test_positions_word_values_and_combine() -> None:
    f = Positions(field_boost=2.0)
    vals = {w: (fr, wt, v) for w, fr, wt, v in f.word_values("a b a", AN)}
    assert f.decode_positions(vals["a"][2]) == [0, 2]
    assert vals["a"][1] == 4.0
    assert f.decode_weight(vals["a"][2]) == 4.0
    assert f.decode_position_boosts(vals["a"][2]) == [(0, 1), (2, 1)]
    merged = f.combine([f.encode([0, 5]), f.encode([5, 7])])
    assert f.decode_positions(merged) == [0, 5, 7]
    assert f.encode([]) == pack_uint(0)
    assert f.decode_positions(f.encode([])) == []


def test_positions_large_deltas_and_legacy() -> None:
    f = Positions()
    pos = [0, 300, 70000]
    assert f.decode_positions(f.encode(pos)) == pos
    legacy = pack_uint(2) + dumps([1, 2])
    assert f.decode_positions(legacy) == [1, 3]
    assert f.decode_positions(legacy[:-1]) == [1, 3]


def test_characters_word_values_combine_legacy() -> None:
    f = Characters(field_boost=2.0)
    vals = {w: (fr, wt, v) for w, fr, wt, v in f.word_values("ab cd ab", AN)}
    assert f.decode_characters(vals["ab"][2]) == [(0, 0, 2), (2, 6, 8)]
    assert f.decode_positions(vals["ab"][2]) == [0, 2]
    v1 = f.encode([(0, 0, 2)])
    v2 = f.encode([(1, 3, 5), (0, 1, 4)][1:])
    # Regression: combining overlapping positions used to raise TypeError.
    merged = f.combine([v1, v2])
    assert f.decode_characters(merged) == [(0, 0, 4)]
    legacy = pack_uint(1) + dumps([(1, 2, 3)])
    assert f.decode_characters(legacy) == [(1, 2, 5)]
    assert f.decode_positions(legacy) == [1]
    assert f.decode_characters(legacy[:-1]) == [(1, 2, 5)]


def test_position_boosts() -> None:
    f = PositionBoosts(field_boost=2.0)
    vals = {w: (fr, wt, v) for w, fr, wt, v in f.word_values("a b a", AN)}
    assert vals["a"][1] == 4.0
    v = vals["a"][2]
    assert f.decode_position_boosts(v) == [(0, 1.0), (2, 1.0)]
    assert f.decode_positions(v) == [0, 2]
    assert f.decode_weight(v) == 4.0
    assert f.decode_position_boosts(v[:-1]) == [(0, 1.0), (2, 1.0)]
    assert f.decode_positions(v[:-1]) == [0, 2]
    merged = f.combine([f.encode([(0, 1.0)]), f.encode([(0, 2.0), (3, 1.0)])])
    assert f.decode_position_boosts(merged) == [(0, 3.0), (3, 1.0)]


def test_character_boosts() -> None:
    f = CharacterBoosts(field_boost=2.0)
    vals = {w: (fr, wt, v) for w, fr, wt, v in f.word_values("ab cd ab", AN)}
    v = vals["ab"][2]
    assert vals["ab"][1] == 2.0
    assert f.decode_character_boosts(v) == [(0, 0, 2, 1.0), (2, 6, 8, 1.0)]
    assert f.decode_positions(v) == [0, 2]
    assert f.decode_characters(v) == [(0, 0, 2), (2, 6, 8)]
    assert f.decode_position_boosts(v) == [(0, 1.0), (2, 1.0)]
    assert f.decode_character_boosts(v[:-1]) == f.decode_character_boosts(v)
    # Regression: combining overlapping positions used to raise TypeError.
    a = f.encode([(0, 0, 2, 1.0)])[0]
    b = f.encode([(0, 1, 4, 2.0)])[0]
    merged = f.combine([a, b])
    assert f.decode_character_boosts(merged) == [(0, 0, 4, 3.0)]
