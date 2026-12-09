"""Tests for whoosh.util.numlists number encodings."""

from io import BytesIO

import pytest

from whoosh.filedb.structfile import StructFile
from whoosh.util.numlists import (
    ByteEncoding,
    GInts,
    GrowableArray,
    Simple16,
    UIntEncoding,
    UShortEncoding,
    Varints,
    delta_decode,
    delta_encode,
)


def _roundtrip(enc, nums, deltas=False):
    f = StructFile(BytesIO())
    (enc.write_deltas if deltas else enc.write_nums)(f, nums)
    f.seek(0)
    return list((enc.read_deltas if deltas else enc.read_nums)(f, len(nums)))


def test_delta_roundtrip():
    nums = [1, 4, 4, 10, 100]
    assert list(delta_encode(nums)) == [1, 3, 0, 6, 90]
    assert list(delta_decode(delta_encode(nums))) == nums
    assert list(delta_encode([])) == []


def test_growable_array_retypes_as_values_grow():
    ga = GrowableArray()
    assert ga.typecode == "B"
    ga.extend([1, 2, 255])
    assert ga.typecode == "B"
    ga.append(300)
    assert ga.typecode == "H"
    ga.append(70000)
    assert ga.typecode == "i"
    ga.append(2**31)
    assert ga.typecode == "I"
    ga.append(2**32)
    assert ga.typecode == "q"
    assert list(ga) == [1, 2, 255, 300, 70000, 2**31, 2**32]
    assert len(ga) == 7
    assert "GrowableArray" in repr(ga)


def test_growable_array_no_longs_overflow():
    ga = GrowableArray(allow_longs=False)
    ga.append(2**32 - 1)
    with pytest.raises(OverflowError):
        ga.append(2**32)


def test_growable_array_to_file_matches_values():
    ga = GrowableArray("H")
    ga.extend([1, 2, 3])
    f = StructFile(BytesIO())
    ga.to_file(f)
    f.seek(0)
    assert list(f.read_array("H", 3)) == [1, 2, 3]


def test_varints_roundtrip():
    nums = [0, 127, 128, 2**40]
    assert _roundtrip(Varints(), nums) == nums
    assert _roundtrip(Varints(), nums, deltas=True) == nums


_FIXED = [
    (ByteEncoding(), [0, 1, 255]),
    (UShortEncoding(), [0, 300, 65535]),
    (UIntEncoding(), [0, 70000, 2**32 - 1]),
]


@pytest.mark.parametrize(("enc", "nums"), _FIXED)
def test_fixed_roundtrip(enc, nums):
    assert _roundtrip(enc, nums) == nums


@pytest.mark.parametrize(("enc", "nums"), _FIXED)
def test_fixed_write_size_and_raw_decode(enc, nums):
    f = StructFile(BytesIO())
    enc.write_nums(f, nums)
    f.seek(0)
    assert len(f.read()) == enc.size * len(nums)
    f.seek(0)
    assert list(enc.read_nums(f, len(nums))) == nums


def test_varints_get_default_scan():
    enc = Varints()
    f = StructFile(BytesIO())
    enc.write_nums(f, [3, 300, 5])
    assert enc.get(f, 0, 1) == 300


def test_base_encoding_not_implemented():
    from whoosh.util.numlists import NumberEncoding

    with pytest.raises(NotImplementedError):
        NumberEncoding().write_nums(None, [1])
    with pytest.raises(NotImplementedError):
        NumberEncoding().read_nums(None, 1)


def test_simple16_roundtrip_mixed_widths():
    nums = [1] * 30 + [3, 200, 5000, 2**20, 2**27] + [0, 1, 2, 3] * 5
    assert _roundtrip(Simple16(), nums) == nums


def test_simple16_deltas():
    nums = list(range(0, 1000, 7))
    assert _roundtrip(Simple16(), nums, deltas=True) == nums


def test_simple16_rejects_too_large():
    f = StructFile(BytesIO())
    with pytest.raises(Exception):  # noqa: B017, PT011  (bare Exception raised by source)
        Simple16().write_nums(f, [2**28])


def test_simple16_get():
    enc = Simple16()
    nums = [1, 2, 3, 1000, 5]
    f = StructFile(BytesIO())
    enc.write_nums(f, nums)
    assert enc.get(f, 0, 3) == 1000


def test_ginsts_roundtrip_small_values():
    nums = [1, 2, 3, 4, 5, 6, 7, 8]
    assert _roundtrip(GInts(), nums) == nums


def test_ginsts_roundtrip_two_byte_values():
    nums = [1, 300, 2, 65535, 7]
    assert _roundtrip(GInts(), nums) == nums


def test_ginsts_key_to_sizes():
    assert GInts().key_to_sizes(0) == [1, 1, 1, 1]
    assert GInts().key_to_sizes(0b11100100) == [1, 2, 3, 4]


def test_ginsts_roundtrip_three_byte_values():
    nums = [70000, 1, 2, 3]
    assert _roundtrip(GInts(), nums) == nums


def test_simple16_get_matches_written_values_at_block_boundaries():
    """``Simple16.get(i)`` returns the i-th value, including the first of each block.

    Regression: ``while i > base + num`` stopped one block early at boundaries.
    """
    import random
    from io import BytesIO

    from whoosh.filedb.structfile import StructFile
    from whoosh.util.numlists import Simple16

    rng = random.Random(1)
    enc = Simple16()
    for _ in range(30):
        nums = [
            rng.choice([rng.randint(0, 3), rng.randint(0, 300), rng.randint(0, 2**20)])
            for _ in range(rng.randint(1, 120))
        ]
        buf = BytesIO()
        enc.write_nums(StructFile(buf), nums)
        f = StructFile(BytesIO(buf.getvalue()))
        assert [enc.get(f, 0, i) for i in range(len(nums))] == nums
