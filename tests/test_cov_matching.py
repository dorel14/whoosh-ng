"""Coverage tests for ``whoosh.matching`` (binary, wrappers, combo matchers).

Matchers are built from :class:`ListMatcher` and compared against plain Python
set/list computations.
"""

from __future__ import annotations

from typing import Any

import pytest

from whoosh.matching import (
    AndMaybeMatcher,
    AndNotMatcher,
    ArrayUnionMatcher,
    CoordMatcher,
    DisjunctionMaxMatcher,
    FilterMatcher,
    IntersectionMatcher,
    InverseMatcher,
    ListMatcher,
    MultiMatcher,
    NullMatcher,
    PreloadedUnionMatcher,
    ReadTooFar,
    RequireMatcher,
    UnionMatcher,
)
from whoosh.matching.binary import AdditiveBiMatcher, BiMatcher
from whoosh.matching.combo import CombinationMatcher
from whoosh.matching.mcore import Matcher, NoQualityAvailable
from whoosh.matching.wrappers import (
    ConstantScoreWrapperMatcher,
    ExcludeMatcher,
    SingleTermMatcher,
    WrappingMatcher,
)


class _Fmt:
    """Minimal format stand-in exposing ``supports``/``decoder``."""

    def supports(self, astype: str) -> bool:
        return astype in ("frequency", "weight")

    def decoder(self, astype: str) -> Any:
        return lambda v: (astype, v)


class BlockList(ListMatcher):
    """ListMatcher with per-posting block quality (quality == weight)."""

    def supports_block_quality(self) -> bool:
        return True

    def max_quality(self) -> float:
        return max(self._weights)

    def block_quality(self) -> float:
        return self._weights[self._i]

    def skip_to_quality(self, minquality: float) -> int:
        skipped = 0
        while self._i < len(self._ids) and self._weights[self._i] <= minquality:
            self._i += 1
            skipped = 1
        return skipped

    def spans(self) -> list[int]:
        return [self.id()]


class Stuck(BlockList):
    """BlockList whose skip_to_quality never makes progress."""

    def skip_to_quality(self, minquality: float) -> int:
        return 0


class Dying(BlockList):
    """BlockList that always replaces itself with the null matcher."""

    def replace(self, minquality: float = 0) -> Any:
        return NullMatcher


class Renewing(BlockList):
    """BlockList that replaces itself with an equivalent new matcher."""

    def replace(self, minquality: float = 0) -> Any:
        return BlockList(self._ids, self._weights, format=_Fmt())


def lm(ids: list[int], weights: list[float] | None = None, **kw: Any) -> ListMatcher:
    kw.setdefault("format", _Fmt())
    return ListMatcher(ids, weights, **kw)


def bl(ids: list[int], weights: list[float]) -> BlockList:
    return BlockList(ids, weights, format=_Fmt())


def stuck(ids: list[int], weights: list[float]) -> Stuck:
    return Stuck(ids, weights, format=_Fmt())


def ids_of(m: Any) -> list[int]:
    out = []
    while m.is_active():
        out.append(m.id())
        m.next()
    return out


def pairs_of(m: Any) -> list[tuple[int, float]]:
    out = []
    while m.is_active():
        out.append((m.id(), m.weight()))
        m.next()
    return out


A = [1, 3, 5, 7, 9, 20]
B = [2, 3, 6, 7, 21]
WA = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
WB = [10.0, 20.0, 30.0, 40.0, 50.0]


class TestListMatcher:
    def test_basics(self) -> None:
        m = lm([1, 4], [2.0, 3.0], values=[b"a", b"b"], term=("f", "t"))
        assert m.is_active()
        assert m.term() == ("f", "t")
        assert m.supports("frequency")
        assert m.value() == b"a"
        assert list(m.all_items()) == [(1, b"a"), (4, b"b")]
        m.next()
        assert m.weight() == 3.0
        assert m.score() == 3.0
        m.next()
        assert not m.is_active()
        m.reset()
        assert m.id() == 1
        assert "ListMatcher" in repr(m)

    def test_defaults(self) -> None:
        m = lm([1])
        assert m.weight() == 1.0
        assert m.value() == ""
        assert m.block_max_weight() == 1.0
        assert list(m.all_items()) == [(1, "")]

    def test_skip_to(self) -> None:
        m = lm(A)
        m.skip_to(0)
        assert m.id() == 1
        m.skip_to(6)
        assert m.id() == 7
        m.skip_to(100)
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.skip_to(5)

    def test_replace_and_copy(self) -> None:
        m = lm(A, WA)
        assert m.replace() is m
        assert m.replace(100) is NullMatcher
        assert m.max_quality() == 6.0
        m.next()
        c = m.copy()
        c.next()
        assert m.id() == 3
        assert c.id() == 5
        m.skip_to(100)
        assert m.replace() is NullMatcher

    def test_all_weights_and_misc(self) -> None:
        m = lm([1, 2], all_weights=2.5)
        assert m.weight() == 2.5
        assert m.block_max_weight() == 2.5
        assert not m.supports_block_quality()
        assert m.block_quality() == 2.5

    def test_skip_to_quality_default(self) -> None:
        m = lm(A, WA)
        assert m.skip_to_quality(1.0) == 0
        assert m.is_active()
        m.skip_to_quality(10.0)
        assert not m.is_active()

    def test_value_list_combined(self) -> None:
        class F(_Fmt):
            def combine(self, vs: list[bytes]) -> bytes:
                return b"".join(vs)

        m = lm([1, 2], values=[[b"x"], [b"y", b"z"]], format=F())
        assert m.value() == b"x"
        m.next()
        assert m.value() == b"yz"


class TestBiMatcherBase:
    def test_base_pieces(self) -> None:
        a, b = lm(A), lm(B)
        u = BiMatcher(a, b)
        assert u.children() == [a, b]
        assert u.depth() == 1
        assert "BiMatcher" in repr(u)
        assert u.supports("frequency")
        assert not u.supports("positions")
        assert not u.supports_block_quality()

    def test_base_skip_to(self) -> None:
        a, b = lm(A), lm(B)

        class Live(BiMatcher):
            def is_active(self) -> bool:
                return True

        u = Live(a, b)
        u.skip_to(4)
        assert a.id() == 5
        assert b.id() == 6

        class Dead(BiMatcher):
            def is_active(self) -> bool:
                return False

        with pytest.raises(ReadTooFar):
            Dead(a, b).skip_to(1)

    def test_additive_comparisons(self) -> None:
        u1, u2 = UnionMatcher(lm(A), lm(B)), UnionMatcher(lm(B), lm(A))
        i = IntersectionMatcher(lm(A), lm(B))
        assert u1 == u2
        assert (u1 != u2) is False
        assert u1 != i
        assert u1 < u2
        assert u1 <= u2
        assert u1 >= u2
        assert not (u1 > u2)
        assert u1 > i
        assert isinstance(u1, AdditiveBiMatcher)


class TestUnionMatcher:
    def test_union_ids_weights(self) -> None:
        m = UnionMatcher(lm(A, WA), lm(B, WB))
        exp: dict[int, float] = {}
        for i, w in zip(A, WA, strict=True):
            exp[i] = exp.get(i, 0) + w
        for i, w in zip(B, WB, strict=True):
            exp[i] = exp.get(i, 0) + w
        assert pairs_of(m) == sorted(exp.items())

    def test_score_and_all_ids(self) -> None:
        m = UnionMatcher(lm(A, WA), lm(B, WB))
        assert list(m.all_ids()) == sorted(set(A) | set(B))
        m = UnionMatcher(lm(A, WA), lm(B, WB))
        scores = {}
        while m.is_active():
            scores[m.id()] = m.score()
            m.next()
        assert scores[1] == 1.0  # only in A
        assert scores[2] == 10.0  # only in B
        assert scores[3] == 2.0 + 20.0  # in both

    def test_one_side_exhausted(self) -> None:
        m = UnionMatcher(lm([1]), lm([5, 6], [7.0, 8.0]))
        assert m.id() == 1
        m.next()
        assert m.id() == 5
        assert m.weight() == 7.0
        assert m.score() == 7.0
        m.next()
        m.next()
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.next()
        m2 = UnionMatcher(lm([5, 6], [7.0, 8.0]), lm([1]))
        m2.skip_to(2)
        assert m2.id() == 5
        assert m2.weight() == 7.0
        assert m2.score() == 7.0

    def test_skip_to(self) -> None:
        m = UnionMatcher(lm(A), lm(B))
        m.skip_to(8)
        assert m.id() == 9
        m.skip_to(21)
        assert m.id() == 21
        m.skip_to(100)
        assert not m.is_active()
        m.skip_to(200)  # inactive: no error

    def test_spans(self) -> None:
        m = UnionMatcher(bl([1, 3], [1.0, 1.0]), bl([2, 3], [1.0, 1.0]))
        assert m.spans() == [1]
        m.next()
        assert m.spans() == [2]
        m.next()
        assert m.spans() == [3]
        m = UnionMatcher(bl([1], [1.0]), bl([5], [1.0]))
        m.next()  # a exhausted
        assert m.spans() == [5]
        m = UnionMatcher(bl([1, 5], [1.0, 1.0]), bl([1], [1.0]))
        m.next()  # b exhausted
        assert m.spans() == [5]

    def test_copy_depth_reset_children(self) -> None:
        m = UnionMatcher(lm(A), UnionMatcher(lm(B), lm([100])))
        assert m.depth() == 2
        assert len(m.children()) == 2
        c = m.copy()
        m.next()
        assert c.id() == 1
        assert ids_of(c) == sorted(set(A) | set(B) | {100})
        m.reset()
        assert m.id() == 1
        assert "UnionMatcher" in repr(m)

    def test_block_quality_and_max_quality(self) -> None:
        m = UnionMatcher(bl([1, 2], [1.0, 5.0]), bl([3], [2.0]))
        assert m.supports_block_quality()
        assert m.max_quality() == 5.0 + 2.0
        assert m.block_quality() == 1.0 + 2.0
        m.skip_to(4)
        assert m.max_quality() == 0.0
        assert m.block_quality() == 0.0

    def test_skip_to_quality(self) -> None:
        a = bl([1, 2, 3, 4], [1.0, 1.0, 5.0, 5.0])
        b = bl([10, 11], [1.0, 6.0])
        m = UnionMatcher(a, b)
        assert m.skip_to_quality(6.0) >= 1

    def test_skip_to_quality_one_side(self) -> None:
        m = UnionMatcher(bl([1, 2], [1.0, 9.0]), bl([5], [1.0]))
        m.b.skip_to(100)
        assert m.skip_to_quality(5.0) == 1
        assert m.id() == 2
        m = UnionMatcher(bl([1], [1.0]), bl([5, 6], [1.0, 9.0]))
        m.a.skip_to(100)
        assert m.skip_to_quality(5.0) == 1
        assert m.id() == 6
        m = UnionMatcher(bl([1], [1.0]), bl([5], [1.0]))
        m.a.skip_to(100)
        m.b.skip_to(100)
        with pytest.raises(ReadTooFar):
            m.skip_to_quality(1.0)

    def test_skip_to_quality_no_progress_advances(self) -> None:
        m = UnionMatcher(stuck([1, 2], [1.0, 1.0]), stuck([3], [1.0]))
        m.skip_to_quality(10.0)
        assert not (m.a.is_active() and m.b.is_active())

    def test_replace_both_active_no_minquality(self) -> None:
        m = UnionMatcher(lm(A, WA), lm(B, WB))
        assert m.replace() is m

    def test_replace_inactive_sides(self) -> None:
        a, b = lm(A, WA), lm(B, WB)
        m = UnionMatcher(a, b)
        a.skip_to(1000)
        assert m.replace() is b
        a2, b2 = lm(A, WA), lm(B, WB)
        m = UnionMatcher(a2, b2)
        b2.skip_to(1000)
        assert m.replace() is a2
        a3, b3 = lm(A, WA), lm(B, WB)
        m = UnionMatcher(a3, b3)
        a3.skip_to(1000)
        b3.skip_to(1000)
        assert m.replace() is NullMatcher

    def test_replace_with_minquality(self) -> None:
        lo, hi = bl([1, 2], [1.0, 2.0]), bl([3, 4], [5.0, 9.0])
        r = UnionMatcher(lo, hi).replace(4.0)
        assert isinstance(r, AndMaybeMatcher)
        assert r.a is hi
        lo, hi = bl([1, 2], [1.0, 2.0]), bl([3, 4], [5.0, 9.0])
        r = UnionMatcher(hi, lo).replace(4.0)
        assert isinstance(r, AndMaybeMatcher)
        assert r.a is hi
        # both below minquality: becomes an intersection that cannot reach it
        r = UnionMatcher(bl([1], [1.0]), bl([1], [2.0])).replace(10.0)
        assert r is NullMatcher

    def test_replace_propagates_child_replacement(self) -> None:
        a = lm(A, WA)
        b = lm(B, WB)
        a.skip_to(1000)  # inactive child of a nested union
        inner = UnionMatcher(a, lm([4], [1.0]))
        m = UnionMatcher(inner, b)
        r = m.replace()
        assert isinstance(r, UnionMatcher)
        assert r is not m
        assert ids_of(r) == [2, 3, 4, 6, 7, 21]


class TestDisjunctionMaxMatcher:
    def test_score_is_max_on_shared_doc(self) -> None:
        m = DisjunctionMaxMatcher(lm([3], [2.0]), lm([3], [20.0]))
        assert m.score() == 20.0
        m = DisjunctionMaxMatcher(lm([3], [20.0]), lm([3], [2.0]))
        assert m.score() == 20.0

    @pytest.mark.xfail(
        strict=True,
        reason="score() takes max(a.score(), b.score()) even when b is positioned on a "
        "different (later) document, so a doc only in a gets b's score",
    )
    def test_score_on_non_shared_doc(self) -> None:
        m = DisjunctionMaxMatcher(lm([1], [1.0]), lm([2], [10.0]))
        assert m.id() == 1
        assert m.score() == 1.0

    def test_score_when_one_side_exhausted(self) -> None:
        m = DisjunctionMaxMatcher(lm([1], [4.0]), lm([5], [6.0]))
        m.next()
        assert m.score() == 6.0
        m = DisjunctionMaxMatcher(lm([5], [6.0]), lm([1], [4.0]))
        m.next()
        assert m.score() == 6.0

    def test_copy_keeps_tiebreak(self) -> None:
        m = DisjunctionMaxMatcher(lm(A), lm(B), tiebreak=0.3)
        c = m.copy()
        assert isinstance(c, DisjunctionMaxMatcher)
        assert c.tiebreak == 0.3
        assert c.a is not m.a

    def test_quality(self) -> None:
        m = DisjunctionMaxMatcher(bl([1, 2], [1.0, 5.0]), bl([3], [2.0]))
        assert m.max_quality() == 5.0
        assert m.block_quality() == 2.0

    def test_skip_to_quality(self) -> None:
        a = bl([1, 2, 3], [1.0, 1.0, 7.0])
        b = bl([10, 11], [1.0, 8.0])
        m = DisjunctionMaxMatcher(a, b)
        assert m.skip_to_quality(5.0) >= 1
        assert a.id() == 3
        assert b.id() == 11
        m = DisjunctionMaxMatcher(bl([1], [1.0]), bl([2, 3], [1.0, 9.0]))
        m.a.skip_to(50)
        assert m.skip_to_quality(5.0) == 1
        m = DisjunctionMaxMatcher(bl([1, 2], [1.0, 9.0]), bl([3], [1.0]))
        m.b.skip_to(50)
        assert m.skip_to_quality(5.0) == 1

    def test_skip_to_quality_stuck_sides(self) -> None:
        m = DisjunctionMaxMatcher(stuck([1, 2], [1.0, 1.0]), stuck([3, 4], [1.0, 1.0]))
        m.skip_to_quality(10.0)
        assert not (m.a.is_active() and m.b.is_active())

    def test_replace(self) -> None:
        lo, hi = bl([1], [1.0]), bl([2], [9.0])
        assert DisjunctionMaxMatcher(lo, hi).replace(5.0) is hi
        assert DisjunctionMaxMatcher(hi, lo).replace(5.0) is hi
        assert DisjunctionMaxMatcher(bl([1], [1.0]), bl([2], [2.0])).replace(5.0) is NullMatcher
        a, b = bl([1], [1.0]), bl([2], [2.0])
        a.skip_to(10)
        assert DisjunctionMaxMatcher(a, b).replace() is b
        a, b = bl([1], [1.0]), bl([2], [2.0])
        b.skip_to(10)
        assert DisjunctionMaxMatcher(a, b).replace() is a
        a, b = bl([1], [1.0]), bl([2], [2.0])
        a.skip_to(10)
        b.skip_to(10)
        assert DisjunctionMaxMatcher(a, b).replace() is NullMatcher
        m = DisjunctionMaxMatcher(bl([1], [1.0]), bl([2], [2.0]))
        assert m.replace(0) is m

    def test_replace_new_children(self) -> None:
        m = DisjunctionMaxMatcher(Renewing([1], [1.0], format=_Fmt()), bl([2], [2.0]))
        r = m.replace()
        assert isinstance(r, DisjunctionMaxMatcher)
        assert r is not m

    @pytest.mark.xfail(
        strict=True,
        reason="replace(): when one replaced child is inactive it returns NullMatcher "
        "instead of the other child ('not (a and b)' check precedes the elif branches)",
    )
    def test_replace_keeps_surviving_child(self) -> None:
        survivor = bl([2], [2.0])
        m = DisjunctionMaxMatcher(Dying([1], [1.0], format=_Fmt()), survivor)
        assert m.replace() is survivor


class TestIntersectionMatcher:
    def test_ids_weights(self) -> None:
        m = IntersectionMatcher(lm(A, WA), lm(B, WB))
        assert pairs_of(m) == [(3, 2.0 + 20.0), (7, 4.0 + 40.0)]

    @pytest.mark.parametrize(
        ("xs", "ys"),
        [([], [1, 2]), ([1, 2], []), ([1, 2, 3], [4, 5]), ([1, 2, 3], [1, 2, 3]), ([5], [1, 5, 9])],
    )
    def test_matches_set_intersection(self, xs: list[int], ys: list[int]) -> None:
        assert ids_of(IntersectionMatcher(lm(xs), lm(ys))) == sorted(set(xs) & set(ys))

    def test_all_ids_score_spans(self) -> None:
        m = IntersectionMatcher(bl([1, 3, 5], [1.0, 2.0, 3.0]), bl([3, 5], [10.0, 20.0]))
        assert list(m.all_ids()) == [3, 5]
        assert m.id() == 3
        assert m.score() == 12.0
        assert m.spans() == [3]

    def test_skip_to_and_read_too_far(self) -> None:
        m = IntersectionMatcher(lm(A), lm(B))
        m.skip_to(4)
        assert m.id() == 7
        m.skip_to(100)
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.skip_to(1)
        with pytest.raises(ReadTooFar):
            m.next()

    def test_next_to_exhaustion(self) -> None:
        m = IntersectionMatcher(lm(A), lm(B))
        m.next()
        m.next()
        assert not m.is_active()

    def test_reset_copy_depth(self) -> None:
        m = IntersectionMatcher(lm(A), lm(B))
        assert ids_of(m) == [3, 7]
        m.reset()
        assert m.id() == 3
        c = m.copy()
        m.next()
        assert c.id() == 3
        assert m.depth() == 1

    def test_skip_to_quality(self) -> None:
        a = bl([1, 2, 3, 4], [1.0, 1.0, 9.0, 9.0])
        b = bl([2, 3, 4], [1.0, 9.0, 9.0])
        m = IntersectionMatcher(a, b)
        assert m.id() == 2
        assert m.skip_to_quality(8.0) >= 1
        assert m.id() == 3

    def test_skip_to_quality_exhausts(self) -> None:
        m = IntersectionMatcher(bl([1, 2], [1.0, 1.0]), bl([1, 2], [1.0, 1.0]))
        m.skip_to_quality(100.0)
        assert not m.is_active()

    def test_skip_to_quality_stuck(self) -> None:
        m = IntersectionMatcher(stuck([1, 2, 3], [1.0] * 3), stuck([1, 2, 3], [1.0] * 3))
        m.skip_to_quality(10.0)
        assert not m.is_active()

    def test_replace(self) -> None:
        a, b = bl([1, 2], [1.0, 2.0]), bl([2, 3], [3.0, 4.0])
        m = IntersectionMatcher(a, b)
        assert m.replace() is m
        assert m.replace(100.0) is NullMatcher
        assert m.replace(1.0).is_active()
        a, b = bl([1, 2], [1.0, 2.0]), bl([2, 3], [3.0, 4.0])
        m = IntersectionMatcher(a, b)
        a.skip_to(100)
        assert m.replace() is NullMatcher

    def test_replace_child_changes(self) -> None:
        survivor = bl([1, 2], [1.0, 1.0])
        m = IntersectionMatcher(Dying([1, 2], [1.0, 1.0], format=_Fmt()), survivor)
        assert m.replace() is survivor
        m = IntersectionMatcher(survivor, Dying([1, 2], [1.0, 1.0], format=_Fmt()))
        assert m.replace() is survivor
        m = IntersectionMatcher(Renewing([1], [1.0], format=_Fmt()), bl([1], [1.0]))
        r = m.replace()
        assert isinstance(r, IntersectionMatcher)
        assert r is not m


class TestAndNotMatcher:
    def test_ids(self) -> None:
        m = AndNotMatcher(lm(A, WA), lm(B, WB))
        assert pairs_of(m) == [(i, w) for i, w in zip(A, WA, strict=True) if i not in B]

    @pytest.mark.parametrize(
        ("xs", "ys"),
        [([], [1]), ([1, 2], []), ([1, 2, 3], [1, 2, 3]), ([1, 2, 3], [0, 2]), ([4, 5], [1, 2, 3])],
    )
    def test_matches_set_difference(self, xs: list[int], ys: list[int]) -> None:
        assert ids_of(AndNotMatcher(lm(xs), lm(ys))) == sorted(set(xs) - set(ys))

    def test_scores_and_forwarding(self) -> None:
        m = AndNotMatcher(lm(A, WA, values=[b"v"] * 6), lm(B, WB))
        assert m.id() == 1
        assert m.weight() == 1.0
        assert m.score() == 1.0
        assert m.value() == b"v"
        assert m.supports("frequency")
        assert not m.supports_block_quality()
        assert m.is_active()

    def test_next_past_end_and_skip_to(self) -> None:
        m = AndNotMatcher(lm(A), lm(B))
        m.skip_to(0)  # earlier than current id: no-op
        assert m.id() == 1
        m.skip_to(6)
        assert m.id() == 9
        m.skip_to(100)
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.skip_to(1)
        with pytest.raises(ReadTooFar):
            m.next()

    def test_skip_to_with_exhausted_negative(self) -> None:
        m = AndNotMatcher(lm(A), lm([1]))
        m.skip_to(4)
        assert m.id() == 5
        assert not m.b.is_active()
        m.skip_to(6)
        assert m.id() == 7

    def test_reset_copy_depth(self) -> None:
        m = AndNotMatcher(lm(A), lm(B))
        assert ids_of(m) == [1, 5, 9, 20]
        m.reset()
        assert m.id() == 1
        c = m.copy()
        m.next()
        assert c.id() == 1
        assert m.depth() == 1

    def test_quality(self) -> None:
        m = AndNotMatcher(bl([1, 2], [1.0, 5.0]), bl([2], [9.0]))
        assert m.supports_block_quality()
        assert m.max_quality() == 5.0
        assert m.block_quality() == 1.0
        assert m.skip_to_quality(2.0) == 1
        assert not m.is_active()

    def test_value_as(self) -> None:
        m = AndNotMatcher(lm([1], values=[b"x"]), lm([2]))
        assert m.value_as("frequency") == ("frequency", b"x")

    def test_replace(self) -> None:
        a, b = bl([1, 2], [1.0, 5.0]), bl([2], [9.0])
        m = AndNotMatcher(a, b)
        assert m.replace() is m
        assert m.replace(10.0) is NullMatcher
        a, b = bl([1, 2], [1.0, 5.0]), bl([2], [9.0])
        b.skip_to(100)
        assert AndNotMatcher(a, b).replace() is a
        a, b = bl([1, 2], [1.0, 5.0]), bl([2], [9.0])
        a.skip_to(100)
        assert AndNotMatcher(a, b).replace() is NullMatcher

    def test_replace_new_child(self) -> None:
        m = AndNotMatcher(Renewing([1, 2], [1.0, 1.0], format=_Fmt()), bl([2], [1.0]))
        r = m.replace()
        assert isinstance(r, AndNotMatcher)
        assert r is not m
        assert ids_of(r) == [1]


class TestAndMaybeMatcher:
    def test_ids_and_weights(self) -> None:
        m = AndMaybeMatcher(lm(A, WA), lm(B, WB))
        out = []
        while m.is_active():
            out.append((m.id(), m.weight(), m.score()))
            m.next()
        expected = []
        for i, w in zip(A, WA, strict=True):
            extra = WB[B.index(i)] if i in B else 0.0
            expected.append((i, w + extra, w + extra))
        assert out == expected

    def test_b_ahead_and_read_too_far(self) -> None:
        m = AndMaybeMatcher(lm([5, 6], [1.0, 2.0]), lm([1, 6], [10.0, 20.0]))
        assert m.id() == 5
        assert m.b.id() == 6  # b skipped forward in _first_b
        assert m.weight() == 1.0
        assert m.score() == 1.0
        m.next()
        assert m.weight() == 22.0
        m.next()
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.next()
        with pytest.raises(ReadTooFar):
            m.skip_to(10)

    def test_score_after_b_exhausted(self) -> None:
        m = AndMaybeMatcher(lm([1, 2, 3], [1.0, 2.0, 3.0]), lm([1], [10.0]))
        m.next()
        assert not m.b.is_active()
        assert m.score() == 2.0
        m.skip_to(3)
        assert m.id() == 3

    def test_skip_to(self) -> None:
        m = AndMaybeMatcher(lm(A, WA), lm(B, WB))
        m.skip_to(7)
        assert m.id() == 7
        assert m.weight() == 4.0 + 40.0

    @pytest.mark.xfail(
        strict=True,
        reason="skip_to(id) moves b to id instead of a's new position, so b can lag behind a "
        "and the shared doc loses b's weight",
    )
    def test_skip_to_between_ids(self) -> None:
        m = AndMaybeMatcher(lm(A, WA), lm(B, WB))
        m.skip_to(6)  # a -> 7, b -> 6
        assert m.id() == 7
        assert m.weight() == 4.0 + 40.0

    def test_reset_copy_depth_support(self) -> None:
        m = AndMaybeMatcher(lm(A, WA, values=[b"v"] * 6), lm(B, WB))
        assert m.supports("frequency")
        assert m.value() == b"v"
        c = m.copy()
        m.next()
        assert c.id() == 1
        m.reset()
        assert m.id() == 1
        assert m.depth() == 1

    def test_value_as(self) -> None:
        m = AndMaybeMatcher(lm([1], values=[b"x"]), lm([1]))
        assert m.value_as("weight") == ("weight", b"x")

    def test_skip_to_quality(self) -> None:
        a = bl([1, 2, 3, 4], [1.0, 1.0, 9.0, 9.0])
        b = bl([1, 2, 3, 4], [1.0, 1.0, 9.0, 9.0])
        m = AndMaybeMatcher(a, b)
        assert m.skip_to_quality(8.0) >= 1
        assert b.id() == 3
        a2 = bl([1, 2], [1.0, 9.0])
        b2 = bl([1], [1.0])
        b2.skip_to(100)
        assert AndMaybeMatcher(a2, b2).skip_to_quality(5.0) == 1
        a3 = bl([1], [1.0])
        a3.skip_to(100)
        with pytest.raises(ReadTooFar):
            AndMaybeMatcher(a3, bl([1], [1.0])).skip_to_quality(1.0)

    def test_skip_to_quality_stuck(self) -> None:
        m = AndMaybeMatcher(stuck([1, 2], [1.0, 1.0]), stuck([1, 2], [1.0, 1.0]))
        m.skip_to_quality(10.0)
        assert not (m.a.is_active() and m.b.is_active())

    def test_replace(self) -> None:
        a, b = bl([1, 2], [1.0, 2.0]), bl([1, 2], [3.0, 4.0])
        m = AndMaybeMatcher(a, b)
        assert m.replace() is m
        assert m.replace(100.0) is NullMatcher
        assert isinstance(m.replace(5.0), IntersectionMatcher)
        a, b = bl([1], [1.0]), bl([1], [3.0])
        a.skip_to(10)
        assert AndMaybeMatcher(a, b).replace() is NullMatcher

    def test_replace_b_inactive(self) -> None:
        a, b = bl([1, 2], [1.0, 2.0]), bl([1], [3.0])
        b.skip_to(10)
        assert AndMaybeMatcher(a, b).replace() is a

    @pytest.mark.xfail(strict=True, reason="weight() reads b.id() without checking b.is_active()")
    def test_weight_when_b_exhausted(self) -> None:
        m = AndMaybeMatcher(lm([1, 2], [1.0, 2.0]), lm([1], [10.0]))
        m.next()
        assert m.weight() == 2.0


class TestWrappingMatcher:
    def test_delegation(self) -> None:
        child = lm(A, WA, values=[b"v"] * 6, term=("f", "t"))
        m = WrappingMatcher(child, boost=2.0)
        assert m.id() == 1
        assert m.is_active()
        assert m.weight() == 2.0
        assert m.score() == 2.0
        assert m.value() == b"v"
        assert m.supports("frequency")
        assert m.children() == [child]
        assert m.depth() == 1
        assert not m.supports_block_quality()
        assert "WrappingMatcher" in repr(m)
        assert list(m.all_ids()) == A
        m.reset()
        m.next()
        assert m.id() == 3
        m.skip_to(7)
        assert m.id() == 7

    def test_value_as_and_spans(self) -> None:
        assert WrappingMatcher(bl([1], [1.0])).spans() == [1]
        m2 = WrappingMatcher(lm([1], values=[b"x"]))
        assert m2.value_as("frequency") == ("frequency", b"x")

    def test_copy_and_replace(self) -> None:
        m = WrappingMatcher(lm(A, WA), boost=3.0)
        c = m.copy()
        assert c.boost == 3.0
        assert c.child is not m.child
        assert m.replace() is m
        r = WrappingMatcher(lm(A, WA)).replace(1000)
        assert isinstance(r, WrappingMatcher)
        assert r.child is NullMatcher

    def test_quality(self) -> None:
        m = WrappingMatcher(bl([1, 2], [1.0, 5.0]), boost=2.0)
        assert m.supports_block_quality()
        assert m.max_quality() == 10.0
        assert m.block_quality() == 2.0
        assert m.skip_to_quality(4.0) == 1  # child minquality 2.0
        assert m.id() == 2


class TestMultiMatcher:
    def _mk(self) -> MultiMatcher:
        return MultiMatcher(
            [lm([0, 2], [1.0, 2.0]), lm([1], [3.0]), lm([], []), lm([4, 5], [4.0, 5.0])],
            [0, 10, 20, 30],
        )

    def test_iteration(self) -> None:
        assert ids_of(self._mk()) == [0, 2, 11, 34, 35]

    def test_all_ids_children_repr(self) -> None:
        m = self._mk()
        assert list(m.all_ids()) == [0, 2, 11, 34, 35]
        assert len(m.children()) == 1
        assert "MultiMatcher" in repr(m)

    def test_weight_value_spans_support(self) -> None:
        sm = MultiMatcher([bl([1], [2.0])], [5], scorer=None)
        assert sm.id() == 6
        assert sm.weight() == 2.0
        assert sm.spans() == [1]
        assert sm.supports("frequency")
        assert sm.value() == ""
        assert sm.max_quality() == 2.0
        assert sm.block_quality() == 2.0
        assert sm.supports_block_quality()
        assert sm.supports_block_quality()  # cached

    def test_value_as(self) -> None:
        m = MultiMatcher([lm([1], values=[b"x"])], [0])
        assert m.value_as("frequency") == ("frequency", b"x")

    def test_score_uses_scorer(self) -> None:
        class Scorer:
            def score(self, matcher: Any) -> float:
                return 42.0

        assert MultiMatcher([lm([1])], [0], scorer=Scorer()).score() == 42.0

    def test_skip_to(self) -> None:
        m = self._mk()
        m.skip_to(0)  # not greater than current id
        assert m.id() == 0
        m.skip_to(3)
        assert m.id() == 11
        m.skip_to(34)
        assert m.id() == 34
        m.skip_to(100)
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.skip_to(200)
        with pytest.raises(ReadTooFar):
            m.next()

    def test_reset_copy_depth(self) -> None:
        m = self._mk()
        assert m.depth() == 1
        c = m.copy()
        m.next()
        assert c.id() == 0
        ids_of(m)
        assert not m.is_active()
        assert m.depth() == 0
        m.reset()
        assert m.id() == 0

    def test_replace(self) -> None:
        m = bl_multi = MultiMatcher(
            [bl([0], [1.0]), bl([0], [2.0]), bl([0, 1], [6.0, 7.0])], [0, 10, 20]
        )
        assert m.replace() is m
        r = bl_multi.replace(3.0)  # first two sub-matchers have max_quality < 3
        assert r.id() == 20
        assert bl_multi.replace(100.0) is NullMatcher

    def test_max_quality(self) -> None:
        m = MultiMatcher([bl([1], [2.0]), bl([1], [7.0])], [0, 10])
        assert m.max_quality() == 7.0


class TestFilterMatcher:
    def test_include(self) -> None:
        m = FilterMatcher(lm(A, WA), {3, 7, 9, 100})
        assert pairs_of(m) == [(3, 2.0), (7, 4.0), (9, 5.0)]

    def test_exclude(self) -> None:
        m = ExcludeMatcher(lm(A, WA), {1, 3, 20})
        assert ids_of(m) == [5, 7, 9]
        assert m._exclude is True

    def test_all_ids_and_items(self) -> None:
        keep = {3, 7}
        assert list(FilterMatcher(lm(A), keep).all_ids()) == [3, 7]
        assert list(FilterMatcher(lm(A), keep, exclude=True).all_ids()) == [1, 5, 9, 20]
        vals = [b"a", b"b", b"c", b"d", b"e", b"f"]
        assert list(FilterMatcher(lm(A, values=vals), keep).all_items()) == [(3, b"b"), (7, b"d")]
        assert list(FilterMatcher(lm(A, values=vals), keep, exclude=True).all_items()) == [
            (1, b"a"),
            (5, b"c"),
            (9, b"e"),
            (20, b"f"),
        ]

    def test_skip_to(self) -> None:
        m = FilterMatcher(lm(A), {3, 7, 20})
        m.skip_to(4)
        assert m.id() == 7
        m.skip_to(8)
        assert m.id() == 20
        m = ExcludeMatcher(lm(A), {5, 7})
        m.skip_to(5)
        assert m.id() == 9

    def test_empty_sets(self) -> None:
        assert ids_of(FilterMatcher(lm(A), set())) == []
        assert ids_of(FilterMatcher(lm(A), set(), exclude=True)) == A

    def test_reset_copy_replace_repr(self) -> None:
        m = FilterMatcher(lm(A, WA), {5, 9}, boost=2.0)
        assert ids_of(m) == [5, 9]
        m.reset()
        assert m.id() == 5
        c = m.copy()
        m.next()
        assert c.id() == 5
        assert c.boost == 2.0
        assert "FilterMatcher" in repr(m)
        assert m.weight() == 5.0 * 2.0
        r = FilterMatcher(lm(A, WA), {5, 9}).replace(100)
        assert isinstance(r, FilterMatcher)
        assert r.child is NullMatcher


class TestInverseMatcher:
    def test_inverse(self) -> None:
        assert ids_of(InverseMatcher(lm([1, 3, 4]), 8)) == [0, 2, 5, 6, 7]

    def test_inverse_with_missing(self) -> None:
        dead = {0, 5}
        m = InverseMatcher(lm([1, 3]), 8, missing=lambda i: i in dead)
        assert ids_of(m) == [2, 4, 6, 7]
        m = InverseMatcher(lm([]), 5, missing=lambda i: i in dead)
        assert ids_of(m) == [1, 2, 3, 4]

    def test_weight_score_flags(self) -> None:
        m = InverseMatcher(lm([0]), 3, weight=2.5)
        assert m.id() == 1
        assert m.weight() == 2.5
        assert m.score() == 2.5
        assert not m.supports_block_quality()
        assert m.is_active()
        assert list(InverseMatcher(lm([0]), 3).all_ids()) == [1, 2]

    def test_next_and_skip_to(self) -> None:
        m = InverseMatcher(lm([2, 3, 4]), 10)
        m.skip_to(0)
        assert m.id() == 0
        m.skip_to(3)  # 3 and 4 present in child -> 5
        assert m.id() == 5
        m.skip_to(9)
        assert m.id() == 9
        m.next()
        assert not m.is_active()
        with pytest.raises(ReadTooFar):
            m.next()
        with pytest.raises(ReadTooFar):
            m.skip_to(1)

    def test_reset_copy_replace(self) -> None:
        m = InverseMatcher(lm([0, 1]), 5, weight=3.0)
        assert ids_of(m) == [2, 3, 4]
        m.reset()
        assert m.id() == 2
        c = m.copy()
        m.next()
        assert c.id() == 2
        assert c.weight() == 3.0
        r = InverseMatcher(lm([0, 1]), 5).replace(100)
        assert isinstance(r, InverseMatcher)


class TestRequireMatcher:
    def test_ids_and_scores_from_first(self) -> None:
        assert pairs_of(RequireMatcher(lm(A, WA), lm(B, WB))) == [(3, 2.0), (7, 4.0)]

    def test_forwarding(self) -> None:
        m = RequireMatcher(lm(A, WA, values=[b"v"] * 6), lm(B, WB))
        assert m.id() == 3
        assert m.weight() == 2.0
        assert m.score() == 2.0
        assert m.value() == b"v"
        assert m.supports("frequency")
        assert not m.supports_block_quality()
        c = m.copy()
        m.next()
        assert c.id() == 3

    def test_value_as(self) -> None:
        m = RequireMatcher(lm([1], values=[b"x"]), lm([1]))
        assert m.value_as("frequency") == ("frequency", b"x")

    def test_quality_and_skip(self) -> None:
        a = bl([1, 2, 3, 4], [1.0, 1.0, 5.0, 5.0])
        b = bl([1, 2, 3, 4], [1.0, 1.0, 1.0, 1.0])
        m = RequireMatcher(a, b)
        assert m.supports_block_quality()
        assert m.max_quality() == 5.0
        assert m.block_quality() == 1.0
        assert m.skip_to_quality(2.0) == 1
        assert m.id() == 3

    def test_replace(self) -> None:
        a, b = bl([1, 2], [1.0, 2.0]), bl([2], [1.0])
        m = RequireMatcher(a, b)
        assert m.replace() is m
        assert m.replace(100.0) is NullMatcher
        assert RequireMatcher(bl([1], [1.0]), bl([2], [1.0])).replace() is NullMatcher

    def test_replace_new_child(self) -> None:
        m = RequireMatcher(Renewing([1], [1.0], format=_Fmt()), bl([1], [1.0]))
        r = m.replace()
        assert isinstance(r, RequireMatcher)
        assert r is not m

    def test_replace_first_dies(self) -> None:
        m = RequireMatcher(Dying([1], [1.0], format=_Fmt()), bl([1], [1.0]))
        assert m.replace() is NullMatcher


class TestConstantScoreWrapper:
    def test_constant(self) -> None:
        m = ConstantScoreWrapperMatcher(lm(A, WA), score=7.0)
        assert m.score() == 7.0
        assert m.max_quality() == 7.0
        assert m.block_quality() == 7.0
        assert ids_of(m) == A
        c = ConstantScoreWrapperMatcher(lm(A, WA), score=3.0).copy()
        assert c.score() == 3.0
        r = ConstantScoreWrapperMatcher(lm(A, WA), score=3.0).replace(1000)
        assert isinstance(r, ConstantScoreWrapperMatcher)
        assert r.score() == 3.0


class TestSingleTermMatcher:
    def test_term(self) -> None:
        m = SingleTermMatcher(UnionMatcher(lm([1]), lm([2])), ("f", "x"))
        assert m.term() == ("f", "x")
        assert m.replace(100) is m
        assert list(m.term_matchers()) == [m]
        assert list(m.matching_terms()) == [("f", "x")]


class TestCoordMatcher:
    def _mk(self, scale: float = 1.0) -> CoordMatcher:
        a = lm([1, 2], [1.0, 1.0], term=("f", "a"))
        b = lm([2, 3], [1.0, 1.0], term=("f", "b"))
        return CoordMatcher(UnionMatcher(a, b), scale=scale)

    def test_score_penalises_partial(self) -> None:
        m = self._mk()
        scores = {}
        while m.is_active():
            scores[m.id()] = m.score()
            m.next()
        # termcount=2, scale=1: sqr = (score + (matching-1)/1) * 1/2
        assert scores[1] == pytest.approx((1.0 + 0) * 0.5)
        assert scores[2] == pytest.approx((2.0 + 1) * 0.5)
        assert scores[3] == pytest.approx((1.0 + 0) * 0.5)

    def test_quality(self) -> None:
        a = BlockList([1], [2.0], format=_Fmt(), term=("f", "a"))
        b = BlockList([1], [3.0], format=_Fmt(), term=("f", "b"))
        m = CoordMatcher(UnionMatcher(a, b), scale=1.0)
        assert m.max_quality() == pytest.approx((5.0 + 1.0) * 0.5)
        assert m.block_quality() == pytest.approx((5.0 + 1.0) * 0.5)

    def test_zero_terms_or_scale_equal(self) -> None:
        m = CoordMatcher(lm([1]))
        assert m._termcount == 0
        assert m._sqr(1.0, 1) == 0
        assert self._mk(scale=2.0)._sqr(1.0, 1) == 0

    def test_replacement(self) -> None:
        r = self._mk(scale=1.5)._replacement(lm([5], term=("f", "z")))
        assert isinstance(r, CoordMatcher)
        assert r._scale == 1.5


class TestCombinationMatchers:
    def test_base(self) -> None:
        a = bl([1], [2.0])
        b = bl([2], [3.0])
        c = CombinationMatcher([a, b], boost=2.0)
        assert c.supports_block_quality()
        assert c.supports_block_quality()  # cached
        assert c.max_quality() == 6.0
        assert c.supports("frequency")
        assert not c.supports("positions")
        assert list(c.children()) == [a, b]
        assert c.score() == (2.0 + 3.0) * 2.0
        assert not CombinationMatcher([a, lm([1])]).supports_block_quality()

    def _subs(self) -> list[ListMatcher]:
        return [lm([3, 5, 9], [1.0, 2.0, 3.0]), lm([5, 6], [10.0, 20.0]), lm([], [])]

    def test_preloaded_union(self) -> None:
        m = PreloadedUnionMatcher(self._subs(), 20)
        got = {}
        while m.is_active():
            got[m.id()] = m.score()
            m.next()
        assert got == {3: 1.0, 5: 12.0, 6: 20.0, 9: 3.0}

    def test_preloaded_boost_unscored(self) -> None:
        m = PreloadedUnionMatcher(self._subs(), 20, boost=2.0, scored=False)
        got = {}
        while m.is_active():
            got[m.id()] = m.score()
            m.next()
        assert got == {3: 2.0, 5: 4.0, 6: 2.0, 9: 2.0}

    def test_preloaded_queries(self) -> None:
        m = PreloadedUnionMatcher(self._subs(), 20)
        assert m.max_quality() == 20.0
        assert m.block_quality() == 20.0
        assert not m.supports("frequency")
        assert list(m.all_ids()) == [3, 5, 6, 9]
        m.skip_to(1)  # lower than current: no-op
        assert m.id() == 3
        m.skip_to(4)
        assert m.id() == 5
        m.skip_to(7)  # empty slot: advances to the next posting
        assert m.id() == 9
        m.skip_to(50)
        assert not m.is_active()

    def test_preloaded_skip_to_quality(self) -> None:
        m = PreloadedUnionMatcher(self._subs(), 20)
        assert m.skip_to_quality(5.0) == 1
        assert m.id() >= 4

    def test_preloaded_empty(self) -> None:
        m = PreloadedUnionMatcher([lm([], [])], 10)
        assert not m.is_active()
        assert list(m.all_ids()) == []

    @pytest.mark.parametrize("partsize", [0, 2, 4, 2048])
    def test_array_union(self, partsize: int) -> None:
        m = ArrayUnionMatcher(self._subs(), 20, partsize=partsize)
        got = {}
        while m.is_active():
            got[m.id()] = m.score()
            m.next()
        assert got == {3: 1.0, 5: 12.0, 6: 20.0, 9: 3.0}

    def test_array_union_unscored_and_repr(self) -> None:
        m = ArrayUnionMatcher(self._subs(), 20, scored=False, boost=2.0)
        assert "ArrayUnionMatcher" in repr(m)
        assert not m.supports("frequency")
        assert list(m.all_ids()) == [3, 5, 6, 9]

    def test_array_union_all_ids_across_parts(self) -> None:
        m = ArrayUnionMatcher(self._subs(), 20, partsize=3)
        assert list(m.all_ids()) == [3, 5, 6, 9]

    def test_array_union_skip_to(self) -> None:
        m = ArrayUnionMatcher(self._subs(), 20, partsize=4)
        m.skip_to(-1)
        assert m.id() == 3
        m.skip_to(5)  # inside current part
        assert m.id() == 5
        m.skip_to(9)  # beyond the part
        assert m.id() == 9
        m.skip_to(100)
        assert not m.is_active()

    def test_array_union_skip_to_all_exhausted(self) -> None:
        m = ArrayUnionMatcher([lm([1], [1.0])], 10, partsize=2)
        m.skip_to(5)
        assert not m.is_active()

    def test_array_union_quality(self) -> None:
        m = ArrayUnionMatcher([bl([1, 2], [1.0, 5.0]), bl([2], [3.0])], 10, partsize=4)
        assert m.max_quality() == 5.0
        assert m.block_quality() == 8.0
        assert m.skip_to_quality(100.0) >= 1
        assert not m.is_active()

    def test_array_union_skip_to_quality_stops(self) -> None:
        m = ArrayUnionMatcher([bl([1, 8], [1.0, 9.0])], 20, partsize=4)
        assert m.skip_to_quality(2.0) >= 1
        assert m.id() == 8

    def test_array_union_empty(self) -> None:
        assert not ArrayUnionMatcher([lm([], [])], 10).is_active()


class TestNoQualityAvailable:
    def test_default_matcher_raises(self) -> None:
        m = UnionMatcher(lm([1]), lm([2]))
        with pytest.raises(NoQualityAvailable):
            Matcher.max_quality(m)
        with pytest.raises(NoQualityAvailable):
            Matcher.block_quality(m)
