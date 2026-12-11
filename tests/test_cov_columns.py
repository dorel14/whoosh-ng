"""Coverage tests for ``whoosh.columns``: write/read round trips via RamStorage."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh import columns
from whoosh.filedb.filestore import RamStorage
from whoosh.idsets import BitSet, OnDiskBitSet


def _write(
    col: columns.Column, values: dict[int, Any], doccount: int, head: bytes = b"HEAD"
) -> tuple[Any, int, int]:
    st = RamStorage()
    f = st.create_file("col")
    f.write(head)
    basepos = f.tell()
    w = col.writer(f)
    for docnum in sorted(values):
        w.add(docnum, values[docnum])
    w.finish(doccount)
    length = f.tell() - basepos
    f.close()
    return st.open_file("col"), basepos, length


def _roundtrip(
    col: columns.Column, values: dict[int, Any], doccount: int, head: bytes = b"HEAD"
) -> Any:
    f, basepos, length = _write(col, values, doccount, head)
    return col.reader(f, basepos, length, doccount)


def _expected(values: dict[int, Any], doccount: int, default: Any) -> list[Any]:
    return [values.get(i, default) for i in range(doccount)]


class TestBaseClasses:
    def test_column_defaults(self) -> None:
        c = columns.Column()
        assert c.reversible is False
        assert c.stores_lists() is False
        with pytest.raises(AttributeError):
            c.default_value()
        with pytest.raises(AttributeError):
            c.writer(None)

    def test_base_writer_reader(self) -> None:
        w = columns.ColumnWriter(None)
        with pytest.raises(NotImplementedError):
            w.add(0, b"")
        w.finish(0)
        r = columns.ColumnReader(None, 0, 0, 3)
        assert len(r) == 3
        with pytest.raises(NotImplementedError):
            r[0]
        with pytest.raises(NotImplementedError):
            r.set_reverse()

    def test_base_writer_fill(self) -> None:
        st = RamStorage()
        f = st.create_file("x")
        w = columns.ColumnWriter(f)
        w._defaultbytes = b"\x07"
        w.fill(3)
        f.close()
        assert st.open_file("x").read() == b"\x07\x07\x07"


class TestVarBytes:
    VALUES = {0: b"a", 2: b"ccc", 3: b"", 5: b"fffff"}

    def test_roundtrip_no_offsets(self) -> None:
        col = columns.VarBytesColumn()
        r = _roundtrip(col, self.VALUES, 8)
        exp = _expected(self.VALUES, 8, b"")
        assert [r[i] for i in range(8)] == exp
        assert list(r) == exp
        assert r.load() == exp
        assert r.had_stored_offsets is False
        assert len(r) == 8
        assert r.sort_key(2) == b"ccc"
        assert "VarBytes" in repr(r)
        assert col.default_value() == b""
        assert "VarBytes" in repr(col.writer(RamStorage().create_file("q")))

    def test_roundtrip_with_offsets(self) -> None:
        col = columns.VarBytesColumn(write_offsets_cutoff=2)
        r = _roundtrip(col, self.VALUES, 8)
        assert r.had_stored_offsets is True
        assert list(r) == _expected(self.VALUES, 8, b"")
        assert r[5] == b"fffff"

    def test_offsets_disallowed(self) -> None:
        col = columns.VarBytesColumn(allow_offsets=False, write_offsets_cutoff=0)
        r = _roundtrip(col, self.VALUES, 8)
        assert r.had_stored_offsets is False

    def test_empty(self) -> None:
        r = _roundtrip(columns.VarBytesColumn(), {}, 3)
        assert list(r) == [b"", b"", b""]


class TestFixedBytes:
    def test_roundtrip(self) -> None:
        col = columns.FixedBytesColumn(3)
        values = {1: b"abc", 4: b"xyz"}
        r = _roundtrip(col, values, 7)
        exp = _expected(values, 7, b"\x00\x00\x00")
        assert list(r) == exp
        assert [r[i] for i in range(7)] == exp
        assert r[100] == b"\x00\x00\x00"
        assert "FixedBytes" in repr(r)
        assert col.default_value() == b"\x00\x00\x00"

    def test_default_value_skipped(self) -> None:
        col = columns.FixedBytesColumn(2, default=b"zz")
        r = _roundtrip(col, {0: b"zz", 2: b"ab"}, 4)
        assert list(r) == [b"zz", b"zz", b"ab", b"zz"]
        assert "FixedBytes" in repr(col.writer(RamStorage().create_file("q")))

    def test_bad_default_length(self) -> None:
        with pytest.raises(ValueError, match="^$"):
            columns.FixedBytesColumn(2, default=b"abc")


class TestRefBytes:
    def test_roundtrip_bytes_refs(self) -> None:
        col = columns.RefBytesColumn()
        values = {0: b"red", 1: b"blue", 3: b"red", 5: b"green"}
        r = _roundtrip(col, values, 7)
        exp = _expected(values, 7, b"")
        assert list(r) == exp
        assert [r[i] for i in range(7)] == exp
        assert "RefBytes" in repr(r)
        assert "RefBytes" in repr(col.writer(RamStorage().create_file("q")))
        assert col.default_value() == b""

    def test_fixed_length(self) -> None:
        col = columns.RefBytesColumn(fixedlen=2)
        values = {1: b"ab", 2: b"cd", 3: b"ab"}
        r = _roundtrip(col, values, 5)
        assert list(r) == [b"\x00\x00", b"ab", b"cd", b"ab", b"\x00\x00"]
        with pytest.raises(ValueError, match="^$"):
            columns.RefBytesColumn(fixedlen=2, default=b"abc")
        assert columns.RefBytesColumn(fixedlen=2, default=b"zz")._default == b"zz"

    def test_many_uniques_switch_to_shorts(self) -> None:
        col = columns.RefBytesColumn()
        values = {i: b"v%d" % i for i in range(300)}
        # leave a gap after the switch so fill() writes ushorts
        values[302] = b"last"
        r = _roundtrip(col, values, 305)
        assert list(r) == _expected(values, 305, b"")
        assert r._typecode == "H"

    def test_too_many_uniques_warns(self) -> None:
        col = columns.RefBytesColumn()
        values = {i: b"%d" % i for i in range(65540)}
        with pytest.warns(UserWarning, match="dropped unique value"):
            r = _roundtrip(col, values, 65540)
        assert r[10] == b"10"
        assert r[65539] == b""


class TestNumeric:
    def test_roundtrip(self) -> None:
        col = columns.NumericColumn("i", default=-1)
        values = {0: 5, 2: -7, 3: -1, 6: 100}
        r = _roundtrip(col, values, 9)
        exp = _expected(values, 9, -1)
        assert list(r) == exp
        assert r[50] == -1
        assert r.load().tolist() == exp
        assert "Numeric" in repr(r)
        assert "Numeric" in repr(col.writer(RamStorage().create_file("q")))
        assert col.reversible is True

    def test_reverse_sort_key(self) -> None:
        col = columns.NumericColumn("i")
        r = _roundtrip(col, {0: 3, 1: -4}, 2)
        assert r.sort_key(0) == 3
        r.set_reverse()
        assert r.sort_key(0) == -3
        assert r.sort_key(1) == 4

    def test_default_value_reverse(self) -> None:
        col = columns.NumericColumn("i", default=4)
        assert col.default_value() == 4
        assert col.default_value(reverse=True) == -4

    def test_load_64bit_returns_list(self) -> None:
        col = columns.NumericColumn("q")
        r = _roundtrip(col, {0: 1 << 40, 2: 2}, 3)
        assert r.load() == [1 << 40, 0, 2]

    def test_float(self) -> None:
        col = columns.NumericColumn("d", default=0.0)
        r = _roundtrip(col, {1: 1.5}, 3)
        assert list(r) == [0.0, 1.5, 0.0]


class TestBit:
    @pytest.mark.parametrize("compress_at", [2048, 0])
    def test_roundtrip(self, compress_at: int) -> None:
        col = columns.BitColumn(compress_at=compress_at)
        values = {1: True, 4: True, 5: False, 9: True}
        r = _roundtrip(col, values, 12)
        exp = [i in (1, 4, 9) for i in range(12)]
        assert list(r) == exp
        assert [r[i] for i in range(12)] == exp
        assert "Bit" in repr(r)
        assert isinstance(r.id_set(), BitSet if compress_at else OnDiskBitSet)

    def test_sort_key_reverse_and_load(self) -> None:
        col = columns.BitColumn(compress_at=0)
        r = _roundtrip(col, {1: True}, 3)
        assert [r.sort_key(i) for i in range(3)] == [0, 1, 0]
        r.set_reverse()
        assert [r.sort_key(i) for i in range(3)] == [1, 0, 1]
        assert r.load() is r
        assert isinstance(r.id_set(), BitSet)
        assert list(r) == [False, True, False]

    def test_empty_trailing(self) -> None:
        r = _roundtrip(columns.BitColumn(), {}, 4)
        assert list(r) == [False] * 4

    def test_default_value(self) -> None:
        col = columns.BitColumn()
        assert col.default_value() is False
        assert col.default_value(reverse=True) is True
        assert "Bit" in repr(col.writer(RamStorage().create_file("q")))


class TestCompressedBytes:
    def test_roundtrip(self) -> None:
        col = columns.CompressedBytesColumn()
        values = {0: b"hello" * 10, 2: b"world", 4: b"x"}
        r = _roundtrip(col, values, 6)
        assert [r[i] for i in range(6)] == [
            b"hello" * 10,
            b"",
            b"world",
            b"",
            b"x",
            b"",
        ]
        assert "CompressedBytes" in repr(r)
        assert "CompressedBytes" in repr(col.writer(RamStorage().create_file("q")))

    def test_iter_missing_values(self) -> None:
        col = columns.CompressedBytesColumn()
        r = _roundtrip(col, {0: b"a", 1: b"b"}, 2)
        assert list(r) == [b"a", b"b"]

    @pytest.mark.xfail(
        strict=True, reason="__iter__ decompresses the b'' filler of missing docs -> zlib.error"
    )
    def test_iter_with_gap(self) -> None:
        col = columns.CompressedBytesColumn()
        r = _roundtrip(col, {0: b"a", 2: b"b"}, 3)
        assert list(r) == [b"a", b"", b"b"]


class TestCompressedBlock:
    def test_roundtrip_multiple_blocks(self) -> None:
        col = columns.CompressedBlockColumn(blocksize=1)  # 1 KiB blocks
        values = {i: (b"%d-" % i) * 100 for i in range(0, 40, 2)}
        r = _roundtrip(col, values, 40, head=b"")
        assert len(r._blocks) > 1
        for i in values:
            assert r[i] == values[i]
        assert r[1000] == b""
        assert "CompressedBlock" in repr(r)
        assert "CompressedBlock" in repr(col.writer(RamStorage().create_file("q")))

    def test_iter_dense(self) -> None:
        col = columns.CompressedBlockColumn()
        values = {i: b"v%d" % i for i in range(5)}
        r = _roundtrip(col, values, 5, head=b"")
        assert list(r) == [values[i] for i in range(5)]

    def test_iter_with_gap_inside_block(self) -> None:
        col = columns.CompressedBlockColumn()
        r = _roundtrip(col, {0: b"a", 3: b"d"}, 4, head=b"")
        assert list(r) == [b"a", b"", b"", b"d"]

    @pytest.mark.xfail(strict=True, reason="_get_block adds basepos to an already absolute offset")
    def test_nonzero_basepos(self) -> None:
        r = _roundtrip(columns.CompressedBlockColumn(), {0: b"a"}, 1, head=b"HEAD")
        assert r[0] == b"a"

    @pytest.mark.xfail(
        strict=True, reason="__getitem__ raises KeyError for a missing doc inside a block range"
    )
    def test_missing_doc_inside_block(self) -> None:
        r = _roundtrip(columns.CompressedBlockColumn(), {0: b"a", 2: b"c"}, 3, head=b"")
        assert r[1] == b""

    def test_empty(self) -> None:
        r = _roundtrip(columns.CompressedBlockColumn(), {}, 0, head=b"")
        assert r[0] == b""

    @pytest.mark.xfail(
        strict=True, reason="__iter__ emits one filler too many before/after blocks (off by one)"
    )
    def test_iter_leading_and_trailing_gap(self) -> None:
        col = columns.CompressedBlockColumn()
        r = _roundtrip(col, {2: b"c"}, 5, head=b"")
        assert list(r) == [b"", b"", b"c", b"", b""]


class TestStruct:
    def test_roundtrip(self) -> None:
        col = columns.StructColumn("=if", (0, 0.0))
        values = {1: (3, 1.5), 3: (-2, 2.5)}
        r = _roundtrip(col, values, 5)
        exp = _expected(values, 5, (0, 0.0))
        assert list(r) == exp
        assert r[1] == (3, 1.5)
        assert "Struct" in repr(r)
        assert "Struct" in repr(col.writer(RamStorage().create_file("q")))


class TestUtilityReaders:
    def test_empty_reader(self) -> None:
        r = columns.EmptyColumnReader(7, 3)
        assert r[2] == 7
        assert list(r) == [7, 7, 7]
        assert r.load() is r

    def test_multi_reader(self) -> None:
        a = columns.EmptyColumnReader("a", 2)
        b = columns.EmptyColumnReader("b", 3)
        m = columns.MultiColumnReader([a, b])
        assert len(m) == 5
        assert [m[i] for i in range(5)] == ["a", "a", "b", "b", "b"]
        assert list(m) == ["a", "a", "b", "b", "b"]
        m2 = columns.MultiColumnReader([a, b], offsets=[0, 2])
        assert m2[3] == "b"
        with pytest.raises(AssertionError):
            columns.MultiColumnReader([a, b], offsets=[0])

    def test_translating_reader(self) -> None:
        raw = _roundtrip(columns.NumericColumn("i"), {0: 1, 1: 2}, 2)
        t = columns.TranslatingColumnReader(raw, lambda v: v * 10)
        assert t.raw_column() is raw
        assert len(t) == 2
        assert t[1] == 20
        assert list(t) == [10, 20]
        assert t.sort_key(1) == 2
        t.set_reverse()
        assert t.sort_key(1) == -2


class TestWrapped:
    def test_pickle_column(self) -> None:
        col = columns.PickleColumn(columns.VarBytesColumn())
        values = {0: {"a": 1}, 2: [1, 2, 3], 3: None}
        r = _roundtrip(col, values, 5)
        assert [r[i] for i in range(5)] == [{"a": 1}, None, [1, 2, 3], None, None]
        assert list(r) == [{"a": 1}, None, [1, 2, 3], None, None]
        assert r.load() == list(r)
        assert len(r) == 5
        assert r.sort_key(0) == r._child.sort_key(0)
        assert "Pickle" in repr(r)
        assert "Pickle" in repr(col.writer(RamStorage().create_file("q")))
        assert col.stores_lists() is False

    def test_wrapped_reader_set_reverse(self) -> None:
        col = columns.PickleColumn(columns.NumericColumn("i"))
        # NumericColumn stores ints, so pickle bytes would fail; use reader wrapper directly
        child = _roundtrip(columns.NumericColumn("i"), {0: 4}, 1)
        w = columns.WrappedColumnReader(child)
        w.set_reverse()
        assert w.sort_key(0) == -4
        assert col is not None

    @pytest.mark.xfail(
        strict=True, reason="Writer reads child._typecode but child is a column Writer"
    )
    def test_clamped_numeric_passes_in_range_values(self) -> None:
        col = columns.ClampedNumericColumn(columns.NumericColumn("B"))
        r = _roundtrip(col, {0: 0}, 1)
        assert r[0] == 0

    @pytest.mark.xfail(strict=True, reason="clamp uses min(v, tmin)/max(v, tmax): swapped bounds")
    def test_clamped_numeric_clamps(self) -> None:
        col = columns.ClampedNumericColumn(columns.NumericColumn("B"))
        r = _roundtrip(col, {0: 300, 1: 7}, 2)
        assert list(r) == [255, 7]

    def test_var_bytes_list(self) -> None:
        col = columns.VarBytesListColumn()
        values = {0: [b"a", b"bb"], 2: [b"ccc"], 3: []}
        r = _roundtrip(col, values, 5)
        assert [r[i] for i in range(5)] == [[b"a", b"bb"], [], [b"ccc"], [], []]
        assert list(r) == [r[i] for i in range(5)]
        assert r.sort_key(0) == b"a"
        assert col.stores_lists() is True

    def test_fixed_bytes_list(self) -> None:
        col = columns.FixedBytesListColumn(2)
        values = {0: [b"aa", b"bb"], 2: [b"cc"]}
        r = _roundtrip(col, values, 4)
        assert [r[i] for i in range(4)] == [[b"aa", b"bb"], [], [b"cc"], []]
        assert col.stores_lists() is True
        with pytest.raises(AssertionError):
            _roundtrip(col, {0: [b"abc"]}, 1)
