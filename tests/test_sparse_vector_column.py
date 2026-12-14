"""Tests for SparseVectorColumn: format, validation, corruption, real index."""

from __future__ import annotations

import random
import struct
import time
from io import BytesIO
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.filedb.structfile import StructFile
from whoosh.index import create_in
from whoosh_modern.columns import (
    CorruptSparseColumnError,
    SparseVectorColumn,
    SparseVectorError,
)
from whoosh_modern.columns.sparse_vector import FOOTER_SIZE, MISSING_RECORD

GOLDEN_RECORD = bytes.fromhex("02000000b800000099030000e17a543f5c8fa23f")


def build(values: list[Any], dimension: int = 1000, dtype: str = "float32", doccount=None) -> bytes:
    """Write a column file for ``values`` (None entries are missing)."""
    col = SparseVectorColumn(dimension, dtype)
    f = StructFile(BytesIO())
    w = col.writer(f)
    for i, v in enumerate(values):
        w.add(i, v)
    w.finish(len(values) if doccount is None else doccount)
    return f.file.getvalue()


def open_reader(data: bytes, doccount: int, dimension: int = 1000, dtype: str = "float32"):
    col = SparseVectorColumn(dimension, dtype)
    return col.reader(StructFile(BytesIO(data)), 0, len(data), doccount)


class TestFormat:
    def test_golden_record(self) -> None:
        data = build([{184: 0.83, 921: 1.27}])
        assert data[: len(GOLDEN_RECORD)] == GOLDEN_RECORD
        r = open_reader(data, 1)
        assert r[0] == GOLDEN_RECORD

    def test_golden_whole_file(self) -> None:
        data = build([{184: 0.83, 921: 1.27}])
        table = struct.pack("<2Q", 0, len(GOLDEN_RECORD))
        footer = b"WSPVCOL1" + struct.pack("<HBBIQQ", 1, 1, 0, 1000, 1, len(GOLDEN_RECORD))
        assert data == GOLDEN_RECORD + table + footer
        assert len(footer) == FOOTER_SIZE

    def test_float16_layout(self) -> None:
        data = build([({3: 1.5})], dtype="float16")
        assert data[:4] == struct.pack("<I", 1)
        assert data[4:8] == struct.pack("<I", 3)
        assert data[8:10] == struct.pack("<e", 1.5)

    def test_offsets_and_determinism(self) -> None:
        vals = [{1: 1.0}, None, {2: 2.0, 5: 3.0}, ({}), None]
        a, b = build(vals), build(vals)
        assert a == b
        r = open_reader(a, 5)
        assert r._offsets == (0, 12, 16, 36, 40, 44)

    def test_round_trip_inputs(self) -> None:
        vals = [{5: 0.5, 1: 0.25}, ([2, 9], [1.0, 2.0]), None, {}, ((), ())]
        r = open_reader(build(vals), 5)
        assert r.decode(0) == ((1, 5), (0.25, 0.5))
        assert r.decode(1) == ((2, 9), (1.0, 2.0))
        assert r.decode(2) is None
        assert r.decode(3) == ((), ())
        assert r.decode(4) == ((), ())
        assert len(r) == 5
        assert len(list(r)) == 5
        assert r.load() == list(r)
        r.verify()

    def test_empty_vs_missing(self) -> None:
        r = open_reader(build([{}, None]), 2)
        assert r.has_value(0)
        assert not r.has_value(1)
        assert r.nnz(0) == 0
        assert r.nnz(1) == 0
        assert r[1] == MISSING_RECORD
        assert r[0] != r[1]
        assert not r.has_value(7)
        assert not r.has_value(-1)
        assert r.nnz(7) == 0
        assert r.nnz(-1) == 0

    def test_nnz(self) -> None:
        r = open_reader(build([{1: 1.0, 2: 2.0, 3: 3.0}]), 1)
        assert r.nnz(0) == 3

    def test_bytes_value_round_trip(self) -> None:
        r = open_reader(build([{1: 1.0}]), 1)
        again = open_reader(build([r[0], MISSING_RECORD]), 2)
        assert again.decode(0) == ((1,), (1.0,))
        assert again.decode(1) is None

    def test_getitem_out_of_range(self) -> None:
        r = open_reader(build([{1: 1.0}]), 1)
        assert r[5] == MISSING_RECORD
        with pytest.raises(IndexError):
            r[-1]

    def test_decode_no_validate(self) -> None:
        r = open_reader(build([{1: 1.0}, None]), 2)
        assert r.decode(0, validate=False) == ((1,), (1.0,))
        assert r.decode(1, validate=False) is None

    def test_decode_no_validate_size_mismatch(self) -> None:
        data = bytearray(build([{1: 1.0}]))
        data[0] = 9
        r = open_reader(bytes(data), 1)
        with pytest.raises(CorruptSparseColumnError):
            r.decode(0, validate=False)

    def test_decode_no_validate_missing_with_trailing_bytes(self) -> None:
        data = bytearray(build([{1: 1.0}]))
        data[0:4] = b"\xff\xff\xff\xff"
        corrupt = open_reader(bytes(data), 1)
        with pytest.raises(CorruptSparseColumnError):
            corrupt.decode(0, validate=False)

    def test_default_value(self) -> None:
        assert SparseVectorColumn(10).default_value() is None


class TestWriter:
    def test_fill_and_gaps(self) -> None:
        col = SparseVectorColumn(10)
        f = StructFile(BytesIO())
        w = col.writer(f)
        w.add(2, {1: 1.0})
        w.fill(4)
        w.finish(6)
        data = f.file.getvalue()
        r = open_reader(data, 6, dimension=10)
        assert [r.has_value(i) for i in range(6)] == [False, False, True, False, False, False]

    def test_finish_idempotent(self) -> None:
        col = SparseVectorColumn(10)
        f = StructFile(BytesIO())
        w = col.writer(f)
        w.add(0, {1: 1.0})
        w.finish(1)
        size = len(f.file.getvalue())
        w.finish(1)
        assert len(f.file.getvalue()) == size
        with pytest.raises(SparseVectorError):
            w.finish(2)
        with pytest.raises(SparseVectorError):
            w.add(1, {1: 1.0})
        with pytest.raises(SparseVectorError):
            w.fill(3)

    def test_empty_column(self) -> None:
        r = open_reader(build([]), 0)
        assert len(r) == 0
        r.verify()

    def test_backwards_docnum(self) -> None:
        w = SparseVectorColumn(10).writer(StructFile(BytesIO()))
        w.add(0, None)
        with pytest.raises(SparseVectorError):
            w.add(0, None)

    def test_finish_smaller_than_written(self) -> None:
        w = SparseVectorColumn(10).writer(StructFile(BytesIO()))
        w.add(2, None)
        with pytest.raises(SparseVectorError):
            w.finish(1)


class TestValidation:
    @pytest.mark.parametrize("dim", [0, -1, 2**32, 1.5, "3", True])
    def test_bad_dimension(self, dim: Any) -> None:
        with pytest.raises(SparseVectorError):
            SparseVectorColumn(dim)

    def test_bad_dtype(self) -> None:
        with pytest.raises(SparseVectorError):
            SparseVectorColumn(10, "float64")

    def test_error_is_value_error(self) -> None:
        assert issubclass(SparseVectorError, ValueError)
        assert issubclass(CorruptSparseColumnError, SparseVectorError)

    @pytest.mark.parametrize(
        "value",
        [
            {-1: 1.0},
            {10: 1.0},
            {1.5: 1.0},
            {True: 1.0},
            ([1, 1], [1.0, 1.0]),
            ([2, 1], [1.0, 1.0]),
            ([1], [1.0, 2.0]),
            {1: float("nan")},
            {1: float("inf")},
            {1: "x"},
            {1: True},
            {1: 1e60},
            [1, 2],
            "text",
            ([1], [1.0], [2]),
            {1: 1.0, "a": 2.0},
            (5, [1.0]),
            {1: 10**400},
        ],
    )
    def test_invalid_values(self, value: Any) -> None:
        w = SparseVectorColumn(10).writer(StructFile(BytesIO()))
        with pytest.raises(SparseVectorError):
            w.add(0, value)

    def test_float16_overflow(self) -> None:
        w = SparseVectorColumn(10, "float16").writer(StructFile(BytesIO()))
        with pytest.raises(SparseVectorError):
            w.add(0, {1: 70000.0})

    @pytest.mark.parametrize(
        "raw",
        [
            b"",
            b"\x01\x00",
            struct.pack("<I", 1),
            struct.pack("<I", 2) + struct.pack("<2I2f", 1, 2, 1.0, 1.0)[:-1],
            struct.pack("<I", 2) + struct.pack("<2I2f", 2, 1, 1.0, 1.0),
            struct.pack("<I", 1) + struct.pack("<If", 99, 1.0),
            struct.pack("<I", 1) + struct.pack("<If", 1, float("nan")),
            MISSING_RECORD + b"\x00",
            struct.pack("<I", 0xFFFFFFF0),
        ],
    )
    def test_malformed_bytes(self, raw: bytes) -> None:
        w = SparseVectorColumn(10).writer(StructFile(BytesIO()))
        with pytest.raises(SparseVectorError):
            w.add(0, raw)


class TestCorruption:
    def make(self) -> bytes:
        return build([{1: 1.0, 2: 2.0}, None, {}, {9: 0.5}], dimension=10)

    def test_truncations(self) -> None:
        data = self.make()
        for cut in range(len(data)):
            with pytest.raises(CorruptSparseColumnError):
                open_reader(data[:cut], 4, dimension=10).verify()

    def test_empty_file(self) -> None:
        with pytest.raises(CorruptSparseColumnError):
            open_reader(b"", 0)

    def test_short_read_from_file(self) -> None:
        data = self.make()
        r = open_reader(data, 4, dimension=10)
        r._dbfile = StructFile(BytesIO(data[:2]))
        with pytest.raises(CorruptSparseColumnError):
            r[0]
        with pytest.raises(CorruptSparseColumnError):
            r.nnz(0)
        r2 = open_reader(data, 4, dimension=10)
        r2._dbfile = StructFile(BytesIO(b""))
        with pytest.raises(CorruptSparseColumnError):
            r2.has_value(0)

    def test_truncated_footer_read(self) -> None:
        data = self.make()
        col = SparseVectorColumn(10)
        short = StructFile(BytesIO(data[:10]))
        with pytest.raises(CorruptSparseColumnError):
            col.reader(short, 0, len(data), 4)

    def test_truncated_offset_table_read(self) -> None:
        data = self.make()
        footer = data[-FOOTER_SIZE:]
        col = SparseVectorColumn(10)
        # Footer intact at the expected position but offset table missing.
        f = StructFile(BytesIO(b"\x00" * (len(data) - FOOTER_SIZE - 8) + footer))
        with pytest.raises(CorruptSparseColumnError):
            col.reader(f, 0, len(data), 4)

    def test_footer_fields(self) -> None:
        data = bytearray(self.make())
        base = len(data) - FOOTER_SIZE

        def patched(off: int, value: bytes) -> bytes:
            d = bytearray(data)
            d[base + off : base + off + len(value)] = value
            return bytes(d)

        cases = [
            patched(0, b"XXXXXXXX"),
            patched(8, struct.pack("<H", 2)),
            patched(10, b"\x07"),
            patched(10, b"\x02"),
            patched(11, b"\x01"),
            patched(12, struct.pack("<I", 11)),
            patched(16, struct.pack("<Q", 5)),
            patched(24, struct.pack("<Q", 1)),
        ]
        for case in cases:
            with pytest.raises(CorruptSparseColumnError):
                open_reader(case, 4, dimension=10)

    def test_doccount_mismatch(self) -> None:
        with pytest.raises(CorruptSparseColumnError):
            open_reader(self.make(), 3, dimension=10)

    def test_bad_offset_table(self) -> None:
        data = bytearray(self.make())
        r = open_reader(bytes(data), 4, dimension=10)
        table = r._data_len
        data[table : table + 8] = struct.pack("<Q", 1)
        with pytest.raises(CorruptSparseColumnError):
            open_reader(bytes(data), 4, dimension=10)
        data = bytearray(self.make())
        data[table + 8 : table + 16] = struct.pack("<Q", 2)
        with pytest.raises(CorruptSparseColumnError):
            open_reader(bytes(data), 4, dimension=10)

    def test_corrupt_record_detected(self) -> None:
        data = bytearray(self.make())
        data[4:8] = struct.pack("<I", 99)  # index out of range
        r = open_reader(bytes(data), 4, dimension=10)
        with pytest.raises(CorruptSparseColumnError):
            r.decode(0)
        with pytest.raises(CorruptSparseColumnError):
            r.verify()
        assert r.decode(1) is None

    def test_byte_flip_fuzz(self) -> None:
        rng = random.Random(1234)
        base = self.make()
        for _ in range(1500):
            data = bytearray(base)
            for _ in range(rng.randint(1, 3)):
                data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
            try:
                r = open_reader(bytes(data), 4, dimension=10)
                r.verify()
                for i in range(4):
                    r.has_value(i)
                    r.nnz(i)
                    r.decode(i, validate=False)
            except CorruptSparseColumnError:
                pass


class SparseField(fields.STORED):
    """Test field storing its value in a SparseVectorColumn."""

    def __init__(self, dimension: int = 100, dtype: str = "float32") -> None:
        super().__init__()
        self.column_type = SparseVectorColumn(dimension, dtype)

    def to_column_value(self, value: Any) -> Any:
        return value


def _make_field(dimension: int, dtype: str = "float32") -> Any:
    return SparseField(dimension, dtype)


class TestIndex:
    def test_multi_segment_and_merge(self) -> None:
        schema = fields.Schema(id=fields.ID(stored=True), sp=_make_field(100))
        ix = create_in_ram(schema)
        expected: dict[str, Any] = {}

        def commit(docs: list[tuple[str, Any]], merge: bool = False) -> None:
            w = ix.writer()
            for key, vec in docs:
                if vec is None:
                    w.add_document(id=key)
                else:
                    w.add_document(id=key, sp=vec)
                expected[key] = vec
            w.commit(merge=merge)

        commit([("a", {1: 1.0, 7: 2.0}), ("b", None), ("c", {})])
        commit([("d", {99: 0.5}), ("e", None)], merge=False)
        commit([("f", ([3, 4], [1.0, 2.0]))], merge=False)
        assert len(ix._segments()) == 3

        check_multi(ix, expected)
        w = ix.writer()
        w.commit(optimize=True)
        assert len(ix._segments()) == 1
        check_multi(ix, expected)

    def test_float16_field(self) -> None:
        schema = fields.Schema(id=fields.ID(stored=True), sp=_make_field(50, "float16"))
        ix = create_in_ram(schema)
        w = ix.writer()
        w.add_document(id="x", sp={4: 0.5})
        w.add_document(id="y")
        w.commit()
        with ix.searcher() as s:
            col = s.reader().column_reader("sp", translate=False)
            assert col.decode(0) == ((4,), (0.5,))
            assert col.decode(1) is None

    def test_invalid_value_rejected_by_index(self) -> None:
        schema = fields.Schema(id=fields.ID(stored=True), sp=_make_field(5))
        ix = create_in_ram(schema)
        w = ix.writer()
        with pytest.raises(SparseVectorError):
            w.add_document(id="x", sp={50: 1.0})
        w.cancel()


def create_in_ram(schema: Any) -> Any:
    return RamStorage().create_index(schema)


def _flatten(col: Any, n: int) -> list[Any]:
    out = []
    for i in range(n):
        out.append(col.decode(i))
    return out


def check_multi(ix: Any, expected: dict[str, Any]) -> None:
    with ix.searcher() as s:
        r = s.reader()
        col = r.column_reader("sp", translate=False)
        for docnum in r.all_doc_ids():
            key = r.stored_fields(docnum)["id"]
            want = expected[key]
            raw = col[docnum]
            probe = open_probe(raw)
            if want is None:
                assert probe is None, key
            elif isinstance(want, dict):
                assert probe == (tuple(sorted(want)), tuple(want[k] for k in sorted(want))), key
            else:
                assert probe == (tuple(want[0]), tuple(want[1])), key


def open_probe(raw: bytes) -> Any:
    """Decode a raw record independently of the reader class."""
    nnz = struct.unpack_from("<I", raw, 0)[0]
    if nnz == 0xFFFFFFFF:
        return None
    idx = struct.unpack_from(f"<{nnz}I", raw, 4)
    w = struct.unpack_from(f"<{nnz}f", raw, 4 + 4 * nnz)
    return idx, w


_f32 = st.floats(width=32, allow_nan=False, allow_infinity=False)


@given(
    st.one_of(
        st.none(),
        st.dictionaries(st.integers(0, 999), _f32, max_size=40),
    )
)
@settings(max_examples=150, deadline=None)
def test_property_round_trip(value: Any) -> None:
    r = open_reader(build([value]), 1)
    got = r.decode(0)
    if value is None:
        assert got is None
    else:
        keys = tuple(sorted(value))
        assert got == (
            keys,
            tuple(struct.unpack("<f", struct.pack("<f", value[k]))[0] for k in keys),
        )
    assert open_reader(build([r[0]]), 1)[0] == r[0]


@pytest.mark.slow
def test_size_and_speed_vs_dense() -> None:
    rng = random.Random(7)
    dim = 30522
    docs = [{i: rng.random() for i in rng.sample(range(dim), 50)} for _ in range(500)]
    t = time.perf_counter()
    f32 = build(docs, dimension=dim)
    f16 = build(docs, dimension=dim, dtype="float16")
    elapsed = time.perf_counter() - t
    dense = len(docs) * dim * 4
    assert len(f32) < dense / 50
    assert len(f16) < len(f32)
    assert elapsed < 30
    r = open_reader(f32, len(docs), dimension=dim)
    assert all(r.nnz(i) == 50 for i in range(len(docs)))
