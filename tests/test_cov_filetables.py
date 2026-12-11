"""Coverage tests for ``whoosh.filedb.filetables`` (hash files on RamStorage)."""

from __future__ import annotations

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh.filedb.filetables import (
    FieldedOrderedHashReader,
    FieldedOrderedHashWriter,
    FileFormatError,
    HashReader,
    HashWriter,
    OrderedHashReader,
    OrderedHashWriter,
    cdb_hash,
    crc_hash,
    md5_hash,
)

ITEMS = {b"alpha": b"1", b"beta": b"22", b"gamma": b"333", b"": b"empty", b"delta": b""}


def _write_hash(items: dict[bytes, bytes], hashtype: int = 0) -> tuple[RamStorage, HashWriter]:
    st = RamStorage()
    w = HashWriter(st.create_file("h"), hashtype=hashtype)
    w.add_all(items.items())
    w.close()
    return st, w


class TestHashFunctions:
    def test_deterministic_and_32bit(self) -> None:
        for fn in (md5_hash, crc_hash):
            assert fn(b"abc") == fn(b"abc")
            assert 0 <= fn(b"abc") <= 0xFFFFFFFF
            assert fn(b"abc") != fn(b"abd")
        assert crc_hash(b"abc") == 0x352441C2
        assert 0 <= cdb_hash("abc") <= 0xFFFFFFFF
        assert cdb_hash("abc") != cdb_hash("abd")


class TestHashWriterReader:
    @pytest.mark.parametrize("hashtype", [0, 1])
    def test_roundtrip(self, hashtype: int) -> None:
        st, _ = _write_hash(ITEMS, hashtype)
        r = HashReader.open(st, "h")
        assert r.hashtype == hashtype
        assert dict(r.items()) == ITEMS
        assert sorted(r.keys()) == sorted(ITEMS)
        assert sorted(r.values()) == sorted(ITEMS.values())
        assert dict(iter(r)) == ITEMS
        for k, v in ITEMS.items():
            assert r[k] == v
            assert k in r
            assert r.get(k) == v
        assert r.file() is r.dbfile

    @pytest.mark.xfail(strict=True, reason="cdb_hash calls ord() on ints when given bytes keys")
    def test_cdb_hashtype(self) -> None:
        _write_hash(ITEMS, 2)

    def test_missing_keys(self) -> None:
        st, _ = _write_hash(ITEMS)
        r = HashReader.open(st, "h")
        assert b"nope" not in r
        assert r.get(b"nope") is None
        assert r.get(b"nope", b"dflt") == b"dflt"
        with pytest.raises(KeyError):
            r[b"nope"]
        with pytest.raises(KeyError):
            r.range_for_key(b"nope")
        assert list(r.all(b"nope")) == []

    def test_str_keys_and_values_encoded(self) -> None:
        st = RamStorage()
        w = HashWriter(st.create_file("h"))
        w.add("kéy", "välue")
        w.close()
        r = HashReader.open(st, "h")
        assert r["kéy"] == "välue".encode()
        assert r.get("kéy".encode()) == "välue".encode()
        assert r.range_for_key("kéy")[1] == len("välue".encode())

    def test_non_bytes_key_rejected(self) -> None:
        st, _ = _write_hash(ITEMS)
        r = HashReader.open(st, "h")
        with pytest.raises(TypeError):
            list(r.ranges_for_key(5))

    def test_duplicate_keys_all(self) -> None:
        st = RamStorage()
        w = HashWriter(st.create_file("h"))
        w.add(b"k", b"1")
        w.add(b"k", b"2")
        w.add(b"other", b"3")
        w.close()
        r = HashReader.open(st, "h")
        assert sorted(r.all(b"k")) == [b"1", b"2"]
        assert r[b"k"] in (b"1", b"2")

    def test_many_keys_collisions(self) -> None:
        items = {b"key%05d" % i: b"v%d" % i for i in range(1500)}
        st, _ = _write_hash(items, hashtype=1)
        r = HashReader.open(st, "h")
        assert dict(r.items()) == items
        assert all(r[k] == v for k, v in items.items())
        assert b"key99999" not in r

    def test_empty_file(self) -> None:
        st, _ = _write_hash({})
        r = HashReader.open(st, "h")
        assert list(r.items()) == []
        assert b"x" not in r

    def test_tell_and_close_return(self) -> None:
        st = RamStorage()
        f = st.create_file("h")
        w = HashWriter(f)
        assert w.tell() == 13  # magic + type + two ints
        assert w.startoffset == 0
        end = w.close()
        assert end == st.file_length("h")

    def test_bad_magic(self) -> None:
        st = RamStorage()
        f = st.create_file("h")
        f.write(b"NOPE" + b"\x00" * 200)
        f.close()
        with pytest.raises(FileFormatError):
            HashReader(st.open_file("h"))

    def test_custom_magic(self) -> None:
        st = RamStorage()
        w = HashWriter(st.create_file("h"), magic=b"ABCD")
        w.add(b"k", b"v")
        w.close()
        r = HashReader(st.open_file("h"), magic=b"ABCD")
        assert r[b"k"] == b"v"
        with pytest.raises(FileFormatError):
            HashReader(st.open_file("h"))

    def test_startoffset(self) -> None:
        st = RamStorage()
        f = st.create_file("h")
        f.write(b"JUNKJUNK")
        w = HashWriter(f)
        w.add(b"k", b"v")
        w.close()
        length = st.file_length("h") - 8
        r = HashReader(st.open_file("h"), length=length, startoffset=8)
        assert r[b"k"] == b"v"

    def test_close_twice(self) -> None:
        st, _ = _write_hash({b"a": b"b"})
        r = HashReader.open(st, "h")
        r.close()
        assert r.is_closed
        with pytest.raises(Exception, match="twice"):
            r.close()

    def test_extras_roundtrip(self) -> None:
        st = RamStorage()
        w = HashWriter(st.create_file("h"))
        w.extras["answer"] = 42
        w.close()
        assert HashReader.open(st, "h").extras == {"answer": 42}

    def test_key_helpers(self) -> None:
        st, _ = _write_hash({b"abc": b"xyz"})
        r = HashReader.open(st, "h")
        pos = r.startofdata
        assert r.key_at(pos) == b"abc"
        assert r.key_and_range_at(pos) == (b"abc", pos + 8 + 3, 3)
        assert r.key_and_range_at(r.endofdata) is None


class TestOrderedHash:
    KEYS = [b"apple", b"banana", b"cherry", b"date", b"fig"]

    def _reader(self, keys: list[bytes] | None = None) -> OrderedHashReader:
        st = RamStorage()
        w = OrderedHashWriter(st.create_file("o"))
        for k in keys if keys is not None else self.KEYS:
            w.add(k, k.upper())
        w.close()
        return OrderedHashReader.open(st, "o")

    def test_roundtrip(self) -> None:
        r = self._reader()
        assert list(r.keys()) == self.KEYS
        assert r[b"cherry"] == b"CHERRY"
        assert r.extras["indexlen"] == 5
        assert r.extras["indextype"] == "H"

    def test_closest_key(self) -> None:
        r = self._reader()
        assert r.closest_key(b"") == b"apple"
        assert r.closest_key(b"banana") == b"banana"
        assert r.closest_key(b"c") == b"cherry"
        assert r.closest_key("c") == b"cherry"
        assert r.closest_key(b"fig") == b"fig"
        assert r.closest_key(b"zebra") is None
        with pytest.raises(TypeError):
            r.closest_key(7)

    def test_from_iterators(self) -> None:
        r = self._reader()
        assert list(r.keys_from(b"c")) == [b"cherry", b"date", b"fig"]
        assert list(r.keys_from(b"cherry")) == [b"cherry", b"date", b"fig"]
        assert list(r.items_from(b"date")) == [(b"date", b"DATE"), (b"fig", b"FIG")]
        assert list(r.keys_from(b"zzz")) == []
        assert list(r.items_from(b"zzz")) == []
        assert len(list(r.ranges_from(b"a"))) == 5
        assert list(r.ranges_from(b"zzz")) == []

    def test_empty(self) -> None:
        r = self._reader([])
        assert r.closest_key(b"a") is None
        assert list(r.keys_from(b"")) == []

    def test_keys_must_increase(self) -> None:
        w = OrderedHashWriter(RamStorage().create_file("o"))
        w.add(b"b", b"1")
        with pytest.raises(ValueError, match="increase"):
            w.add(b"a", b"2")
        with pytest.raises(ValueError, match="increase"):
            w.add(b"b", b"2")

    @pytest.mark.parametrize("code", ["B", "i", "I", "q"])
    def test_index_type_dispatch(self, code: str) -> None:
        st = RamStorage()
        w = OrderedHashWriter(st.create_file("o"))
        w.add(b"a", b"1")
        w.index = type(w.index)(code)
        w.index.append(w.startoffset + 13)
        w.close()
        r = OrderedHashReader.open(st, "o")
        assert r.indexsize == {"B": 1, "i": 4, "I": 4, "q": 8}[code]

    def test_unknown_index_type_raises(self) -> None:
        st = RamStorage()
        w = HashWriter(st.create_file("o"))
        w.extras["indextype"] = "d"
        w.extras["indexlen"] = 0
        w.close()
        with pytest.raises(Exception, match="Unknown index type"):
            OrderedHashReader.open(st, "o")


def _fielded(fields: dict[str, list[bytes]]) -> FieldedOrderedHashReader:
    st = RamStorage()
    w = FieldedOrderedHashWriter(st.create_file("f"))
    for fieldname, keys in fields.items():
        w.start_field(fieldname)
        for k in keys:
            w.add(k, k + b"-val")
        w.end_field()
    w.close()
    return FieldedOrderedHashReader.open(st, "f")


class TestFieldedOrderedHash:
    def test_single_field_lookup(self) -> None:
        r = _fielded({"a": [b"a1", b"a2", b"a3"]})
        assert "a" in r.fieldmap
        assert r.field_start("a") == r.fieldmap["a"][0]
        assert r.contains_term("a", b"a2")
        assert not r.contains_term("a", b"zz")
        assert r.term_data("a", b"a3") == b"a3-val"
        assert r.term_get("a", b"a1") == b"a1-val"
        assert r.term_get("a", b"zz") is None
        assert r.term_get("a", b"zz", b"d") == b"d"
        with pytest.raises(KeyError):
            r.range_for_term("a", b"zz")
        with pytest.raises(KeyError):
            r.range_for_term("nofield", b"a1")

    @pytest.mark.xfail(
        strict=True,
        reason="fielded_ranges walks into the index array after the last field -> IndexError",
    )
    def test_single_field_iteration(self) -> None:
        r = _fielded({"a": [b"a1", b"a2", b"a3"]})
        assert list(r.iter_terms()) == [("a", b"a1"), ("a", b"a2"), ("a", b"a3")]

    @pytest.mark.xfail(strict=True, reason="same defect as iter_terms")
    def test_single_field_iteration_items(self) -> None:
        r = _fielded({"a": [b"a1"]})
        assert list(r.iter_term_items()) == [("a", b"a1", b"a1-val")]

    def test_same_key_in_two_fields(self) -> None:
        r = _fielded({"a": [b"x"], "b": [b"x"]})
        assert r.term_data("a", b"x") == b"x-val"
        assert r.term_data("b", b"x") == b"x-val"
        assert r.range_for_term("a", b"x") != r.range_for_term("b", b"x")

    def test_closest_term_two_keys(self) -> None:
        # index item size equals the key count only for two keys with typecode H,
        # which is the only layout where the lookups below are correct (see xfail)
        r = _fielded({"a": [b"a1", b"a5"]})
        assert r.closest_term("a", b"a1") == b"a1"
        assert r.closest_term("a", b"a2") == b"a5"
        assert r.closest_term("a", "a2") == b"a5"
        assert r.closest_term("a", b"zz") is None
        assert list(r.terms_from("a", b"a2")) == [b"a5"]
        assert list(r.terms_from("a", b"a1")) == [b"a1", b"a5"]
        assert list(r.term_items_from("a", b"a2")) == [(b"a5", b"a5-val")]
        assert list(r.terms_from("a", b"zz")) == []
        assert list(r.term_items_from("a", b"zz")) == []
        with pytest.raises(TypeError):
            r.closest_term_pos("a", 5)

    def test_closest_term_unknown_type(self) -> None:
        r = _fielded({"a": [b"a1", b"a2"]})
        start, ix, size, _ = r.fieldmap["a"]
        r.fieldmap["a"] = (start, ix, size, "d")
        with pytest.raises(Exception, match="Unknown index type"):
            r.closest_term_pos("a", b"a1")

    def test_keys_must_increase(self) -> None:
        w = FieldedOrderedHashWriter(RamStorage().create_file("f"))
        w.start_field("a")
        w.add(b"b", b"1")
        with pytest.raises(ValueError, match="increase"):
            w.add(b"a", b"2")

    @pytest.mark.xfail(
        strict=True,
        reason="closest_term_pos uses the key count as index item size (right only for 2 keys)",
    )
    def test_closest_term_three_keys(self) -> None:
        r = _fielded({"a": [b"a1", b"a2", b"a3"]})
        assert r.closest_term("a", b"a2") == b"a2"

    @pytest.mark.xfail(
        strict=True, reason="fielded_ranges parses per-field index arrays as key/value records"
    )
    def test_two_field_iteration(self) -> None:
        r = _fielded({"a": [b"a1"], "b": [b"b1", b"b2"]})
        assert list(r.iter_terms()) == [("a", b"a1"), ("b", b"b1"), ("b", b"b2")]
