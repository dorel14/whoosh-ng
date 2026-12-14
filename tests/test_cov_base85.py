"""Coverage tests for whoosh.support.base85."""

import pytest

from whoosh.support import base85


@pytest.mark.parametrize("x", [0, 1, 84, 85, 7225, 2**31, 2**32 - 1])
def test_int_round_trip(x):
    assert base85.from_base85(base85.to_base85(x)) == x


def test_int_known_vectors():
    assert base85.to_base85(0) == "!!!!!"
    assert base85.to_base85(1) == "!!!!$"
    assert base85.to_base85(85) == "!!!$!"
    assert base85.to_base85(0, islong=True) == "!" * 10
    assert len(base85.to_base85(2**40, islong=True)) == 10
    assert base85.from_base85(base85.to_base85(2**40, islong=True)) == 2**40


def test_int_encoding_sorts_like_ints():
    nums = [0, 3, 84, 85, 86, 10000, 2**30, 2**32 - 1]
    assert [base85.to_base85(n) for n in nums] == sorted(base85.to_base85(n) for n in nums)


@pytest.mark.parametrize(
    "data", [b"", b"a", b"ab", b"abc", b"abcd", b"abcde", b"\x00\xff\x10\x80xyz", bytes(range(256))]
)
def test_bytes_round_trip(data):
    assert base85.b85decode(base85.b85encode(data)) == data


def test_bytes_known_vector_and_padding():
    assert base85.b85encode(b"\x00\x00\x00\x00") == "!!!!!"
    assert len(base85.b85encode(b"abcd")) == 5
    assert len(base85.b85encode(b"abcde")) == 7
    assert len(base85.b85encode(b"a", pad=True)) == 5
    assert len(base85.b85encode(b"a")) == 2


def test_decode_bad_character():
    with pytest.raises(TypeError, match="Bad base85 character"):
        base85.b85decode("abc\x01e")


def test_decode_overflow():
    with pytest.raises(OverflowError):
        base85.b85decode("~~~~~")
