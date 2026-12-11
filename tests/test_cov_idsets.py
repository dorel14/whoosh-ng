"""Coverage tests for ``whoosh.idsets`` (BitSet, OnDiskBitSet, SortedIntSet, ...)."""

from __future__ import annotations

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh.idsets import (
    BitSet,
    DocIdSet,
    MultiIdSet,
    OnDiskBitSet,
    ReverseIdSet,
    RoaringIdSet,
    SortedIntSet,
)

IDS = [1, 2, 7, 10, 15, 64, 100]
OTHER = [2, 3, 10, 11, 100, 200]


def _on_disk(ids: list[int]) -> OnDiskBitSet:
    bs = BitSet(ids)
    st = RamStorage()
    f = st.create_file("bits")
    f.write(b"xy")  # non-zero base position
    basepos = f.tell()
    count = bs.to_disk(f)
    f.close()
    return OnDiskBitSet(st.open_file("bits"), basepos, count)


class TestDocIdSetBase:
    def test_abstract_methods_raise(self) -> None:
        s = DocIdSet()
        with pytest.raises(NotImplementedError):
            len(s)
        with pytest.raises(NotImplementedError):
            iter(s)
        with pytest.raises(NotImplementedError):
            1 in s  # noqa: B015
        for name in ("copy", "first", "last"):
            with pytest.raises(NotImplementedError):
                getattr(s, name)()
        for name in ("add", "discard", "before", "after"):
            with pytest.raises(NotImplementedError):
                getattr(s, name)(1)

    def test_eq_and_neq(self) -> None:
        assert SortedIntSet([1, 2]) == BitSet([1, 2])
        assert not SortedIntSet([1, 2]).__neq__([1, 2])
        assert SortedIntSet([1, 2]).__neq__([1, 3])


class TestBitSet:
    def test_basic(self) -> None:
        b = BitSet(IDS)
        assert list(b) == IDS
        assert len(b) == len(IDS)
        assert bool(b)
        assert not BitSet()
        for i in IDS:
            assert i in b
        assert 3 not in b
        assert 10_000 not in b
        assert "BitSet" in repr(b)
        assert b.byte_count() == len(b.bits)

    def test_first_last_before_after(self) -> None:
        b = BitSet(IDS)
        assert b.first() == 1
        assert b.last() == 100
        assert b.before(1) is None
        assert b.before(0) is None
        assert b.before(2) == 1
        assert b.before(64) == 15
        assert b.before(10_000) == 100
        assert b.after(100) is None
        assert b.after(10_000) is None
        assert b.after(-5) == 1
        assert b.after(2) == 7
        assert b.after(15) == 64
        e = BitSet()
        assert e.first() is None
        assert e.last() is None

    def test_add_discard_clear_copy(self) -> None:
        b = BitSet([3])
        b.add(40)
        assert list(b) == [3, 40]
        b.discard(3)
        assert list(b) == [40]
        c = b.copy()
        c.add(5)
        assert 5 not in b
        assert list(c) == [5, 40]
        b.clear()
        assert list(b) == []

    def test_set_ops_bitset(self) -> None:
        a, o = BitSet(IDS), BitSet(OTHER)
        assert list(a | o) == sorted(set(IDS) | set(OTHER))
        assert list(a & o) == sorted(set(IDS) & set(OTHER))
        assert list(a - o) == sorted(set(IDS) - set(OTHER))
        assert list(a) == IDS  # originals untouched

    def test_set_ops_plain_set(self) -> None:
        a = BitSet(IDS)
        o = set(OTHER)
        assert list(a.union(o)) == sorted(set(IDS) | o)
        assert list(a.intersection(o)) == sorted(set(IDS) & o)
        assert list(a.difference(o)) == sorted(set(IDS) - o)

    def test_in_place_ops(self) -> None:
        a = BitSet(IDS)
        a.intersection_update(BitSet(OTHER))
        assert list(a) == sorted(set(IDS) & set(OTHER))
        a = BitSet(IDS)
        a.intersection_update(set(OTHER))
        assert list(a) == sorted(set(IDS) & set(OTHER))
        a = BitSet(IDS)
        a.difference_update(BitSet(OTHER))
        assert list(a) == sorted(set(IDS) - set(OTHER))
        a = BitSet(IDS)
        a.difference_update(set(OTHER) & set(IDS))
        assert list(a) == sorted(set(IDS) - set(OTHER))
        a = BitSet(IDS)
        a.update([5, 6])
        assert list(a) == sorted(set(IDS) | {5, 6})

    def test_invert(self) -> None:
        a = BitSet([0, 2, 4])
        a.invert_update(8)
        assert list(a) == [1, 3, 5, 6, 7]
        b = BitSet([1], size=12)
        a2 = b.invert(12)
        assert list(a2) == [i for i in range(12) if i != 1]

    @pytest.mark.xfail(
        strict=True, reason="difference_update(set) discards ids beyond the bit array -> IndexError"
    )
    def test_difference_update_out_of_range(self) -> None:
        a = BitSet([1, 2])
        a.difference_update({2, 500})
        assert list(a) == [1]

    def test_resize_smaller_and_trim(self) -> None:
        b = BitSet([100])
        b.discard(100)
        b._trim()
        assert len(b.bits) == 0
        b = BitSet([8, 100])
        b._resize(8)
        assert len(b.bits) <= 14

    def test_disk_roundtrip(self) -> None:
        b = BitSet(IDS)
        st = RamStorage()
        f = st.create_file("x")
        n = b.to_disk(f)
        f.close()
        f = st.open_file("x")
        b2 = BitSet.from_disk(f, n)
        assert list(b2) == IDS
        assert list(BitSet.from_bytes(bytes(b.bits))) == IDS

    def test_isdisjoint(self) -> None:
        assert BitSet([1, 2]).isdisjoint({3, 4})
        assert not BitSet([1, 2]).isdisjoint({2, 4})
        assert BitSet([1, 2, 3]).isdisjoint(BitSet([9]))


class TestOnDiskBitSet:
    def test_read(self) -> None:
        o = _on_disk(IDS)
        assert list(o) == IDS
        assert len(o) == len(IDS)
        assert bool(o)
        assert 64 in o
        assert 65 not in o
        assert 10_000 not in o
        assert o.first() == 1
        assert o.last() == 100
        assert o.before(64) == 15
        assert o.after(64) == 100
        assert o.byte_count() == 13
        assert "OnDiskBitSet" in repr(o)

    def test_ops_against_memory(self) -> None:
        o = _on_disk(IDS)
        assert o.isdisjoint({3, 4})
        assert not o.isdisjoint({100, 4})
        assert list(BitSet(OTHER).intersection(o)) == sorted(set(IDS) & set(OTHER))
        assert list(BitSet(OTHER).difference(o)) == sorted(set(OTHER) - set(IDS))
        with pytest.raises(NotImplementedError):
            o.copy()


class TestSortedIntSet:
    def test_basic(self) -> None:
        s = SortedIntSet([5, 1, 3])
        assert list(s) == [1, 3, 5]
        assert len(s) == 3
        assert bool(s)
        assert not SortedIntSet()
        assert 3 in s
        assert 4 not in s
        assert 0 not in s
        assert 9 not in s
        assert 4 not in SortedIntSet()
        assert s.size() == 3 * s.data.itemsize
        assert "SortedIntSet" in repr(s)
        assert s.first() == 1
        assert s.last() == 5

    def test_add_discard(self) -> None:
        s = SortedIntSet()
        for n in (5, 1, 9, 5, 1, 9, 3, 3, 7):
            s.add(n)
        assert list(s) == [1, 3, 5, 7, 9]
        s.add(0)
        s.add(20)
        assert list(s) == [0, 1, 3, 5, 7, 9, 20]
        s.discard(5)
        s.discard(6)  # missing, in range
        assert list(s) == [0, 1, 3, 7, 9, 20]

    def test_copy_independent(self) -> None:
        s = SortedIntSet([1, 2])
        c = s.copy()
        c.add(3)
        assert list(s) == [1, 2]
        assert list(c) == [1, 2, 3]

    def test_clear(self) -> None:
        s = SortedIntSet([1])
        s.clear()
        assert len(s) == 0

    def test_set_ops(self) -> None:
        a, o = SortedIntSet(IDS), SortedIntSet(OTHER)
        assert list(a | o) == sorted(set(IDS) | set(OTHER))
        assert list(a & o) == sorted(set(IDS) & set(OTHER))
        assert list(a - o) == sorted(set(IDS) - set(OTHER))
        x = a.copy()
        x.intersection_update(o)
        assert list(x) == sorted(set(IDS) & set(OTHER))
        x = a.copy()
        x.difference_update(o)
        assert list(x) == sorted(set(IDS) - set(OTHER))

    def test_before_after(self) -> None:
        s = SortedIntSet(IDS)
        assert s.before(1) is None
        assert s.before(0) is None
        assert s.before(2) == 1
        assert s.before(50) == 15
        assert s.before(1000) == 100
        assert s.after(100) is None
        assert s.after(0) == 1
        assert s.after(1) == 2
        assert s.after(16) == 64
        assert SortedIntSet().after(0) is None

    def test_invert(self) -> None:
        assert list(SortedIntSet([1, 3]).invert(5)) == [0, 2, 4]


class TestReverseIdSet:
    def test_basic(self) -> None:
        r = ReverseIdSet(SortedIntSet([1, 3]), 6)
        assert list(r) == [0, 2, 4, 5]
        assert len(r) == 4
        assert 1 not in r
        assert 2 in r
        assert r.first() == 0
        assert r.last() == 5

    def test_first_when_zero_missing(self) -> None:
        assert ReverseIdSet(SortedIntSet([0, 1]), 4).first() == 2

    def test_last_scan(self) -> None:
        r = ReverseIdSet(SortedIntSet([3, 4, 5]), 6)
        assert r.last() == 2
        r = ReverseIdSet(SortedIntSet([5]), 6)
        assert r.last() == 4

    def test_add_discard(self) -> None:
        inner = SortedIntSet([1])
        r = ReverseIdSet(inner, 4)
        r.add(1)
        assert 1 not in inner
        r.discard(2)
        assert 2 in inner

    def test_iter_empty_inner(self) -> None:
        assert list(ReverseIdSet(SortedIntSet(), 3)) == [0, 1, 2]

    @pytest.mark.xfail(strict=True, reason="last() calls idset.last() on empty set -> IndexError")
    def test_last_empty_inner(self) -> None:
        assert ReverseIdSet(SortedIntSet(), 3).last() == 2


class TestRoaringIdSet:
    def test_empty_and_contains(self) -> None:
        r = RoaringIdSet()
        assert len(r) == 0
        assert 5 not in r
        assert 1 << 20 not in r

    @pytest.mark.xfail(
        strict=True, reason="RoaringIdSet.add/_find uses n << 16 as floor instead of bucket << 16"
    )
    def test_add_contains_len(self) -> None:
        r = RoaringIdSet()
        r.add(5)
        r.add(70_000)
        assert 5 in r
        assert 70_000 in r
        assert len(r) == 2

    @pytest.mark.xfail(strict=True, reason="__iter__ unpacks list of idsets as (i, idset) pairs")
    def test_iter(self) -> None:
        r = RoaringIdSet()
        r.add(5)
        assert list(r) == [5]

    def test_ctor_no_source(self) -> None:
        assert RoaringIdSet().idsets == []


class TestMultiIdSet:
    def test_len_iter(self) -> None:
        m = MultiIdSet([SortedIntSet([0, 2]), SortedIntSet([1, 3])], [0, 10])
        assert len(m) == 4
        assert list(m) == [0, 2, 11, 13]

    def test_length_mismatch(self) -> None:
        with pytest.raises(AssertionError):
            MultiIdSet([SortedIntSet()], [0, 1])

    @pytest.mark.xfail(
        strict=True, reason="_document_set uses max() instead of locating the segment"
    )
    def test_contains(self) -> None:
        m = MultiIdSet([SortedIntSet([0, 2]), SortedIntSet([1, 3])], [0, 10])
        assert 2 in m
        assert 11 in m
        assert 12 not in m
