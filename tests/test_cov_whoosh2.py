"""Coverage tests for ``whoosh.codec.whoosh2`` (the Whoosh 2 codec, ``W2Codec``).

Real indexes are written with the W2 codec into ``RamStorage`` and read back
through searchers; the standalone helpers (hash files, term info, blocks,
minimize/deminimize functions, legacy field types) are tested directly.
"""

from __future__ import annotations

import hashlib
import io
import zlib
from array import array
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pickle import dumps
from typing import Any

import pytest

from whoosh import fields, index, query
from whoosh.automata.fst import Node
from whoosh.codec import whoosh2 as w2
from whoosh.codec.whoosh2 import W2Codec
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh.filedb.structfile import StructFile
from whoosh.matching import ReadTooFar
from whoosh.qparser import QueryParser
from whoosh.qparser.common import QueryParserError
from whoosh.reading import TermNotFound

BODIES = [
    "apple banana apple cherry",
    "banana cherry",
    "apple date",
    "cherry cherry cherry elder",
    "banana",
    "apple apple apple apple fig",
]


def _schema() -> fields.Schema:
    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        body=fields.TEXT(stored=True, vector=True, spelling=True),
        n=fields.NUMERIC(stored=True),
        kw=fields.KEYWORD(stored=True, lowercase=True),
        note=fields.STORED,
    )


def _build(codec: W2Codec | None = None, bodies: list[str] | None = None) -> Any:
    ix = RamStorage().create_index(_schema())
    w = ix.writer(codec=codec or W2Codec())
    for i, body in enumerate(bodies or BODIES):
        w.add_document(
            id=str(i), body=body, n=i * 10, kw="Red blue" if i % 2 else "green", note=f"note{i}"
        )
    w.commit()
    return ix


@contextmanager
def _reader(ix: Any) -> Iterator[Any]:
    with ix.searcher() as s:
        yield s.reader()


def _ids(matcher: Any) -> list[int]:
    out = []
    while matcher.is_active():
        out.append(matcher.id())
        matcher.next()
    return out


def _new(st: RamStorage, name: str = "f") -> Any:
    return st.create_file(name)


# ---------------------------------------------------------------- hashes


@pytest.mark.parametrize("hashtype", [1, 2, 3])
def test_hash_roundtrip(hashtype: int) -> None:
    st = RamStorage()
    wr = w2.HashWriter(_new(st), hashtype=hashtype)
    items = {f"key{i}".encode(): f"value{i}".encode() * (i % 3 + 1) for i in range(60)}
    wr.add_all(items.items())
    wr.add(b"dup", b"one")
    wr.add(b"dup", b"two")
    wr.close()

    rd = w2.HashReader(st.open_file("f"))
    try:
        assert rd.hashtype == hashtype
        assert set(rd.keys()) == set(items) | {b"dup"}
        assert sorted(rd.values()) == sorted([*items.values(), b"one", b"two"])
        assert len(list(iter(rd))) == 62
        for k, v in items.items():
            assert rd[k] == v
            assert rd.get(k) == v
            assert k in rd
        assert list(rd.all(b"dup")) == [b"one", b"two"]
        assert rd[b"dup"] == b"one"
        assert rd.get(b"missing", b"dflt") == b"dflt"
        assert b"missing" not in rd
        with pytest.raises(KeyError):
            rd[b"missing"]
        with pytest.raises(KeyError):
            rd.range_for_key(b"missing")
        with pytest.raises(TypeError):
            list(rd.ranges_for_key("text"))  # type: ignore[arg-type]
    finally:
        rd.close()
    with pytest.raises(ValueError, match="twice"):
        rd.close()


def test_hash_reader_rejects_bad_magic() -> None:
    st = RamStorage()
    f = st.create_file("bad")
    f.write(b"NOPE" + b"\x00" * 4000)
    f.close()
    with pytest.raises(ValueError, match="Unknown file header"):
        w2.HashReader(st.open_file("bad"))


def test_hash_functions() -> None:
    assert w2.cdb_hash(b"") == 5381
    h = 5381
    for c in b"abc":
        h = ((h + (h << 5)) & 0xFFFFFFFF) ^ c
    assert w2.cdb_hash(b"abc") == h
    assert w2.md5_hash(b"abc") == int(hashlib.md5(b"abc").hexdigest(), 16) & 0xFFFFFFFF
    assert w2.crc_hash(b"abc") == zlib.crc32(b"abc") & 0xFFFFFFFF


def test_ordered_hash_roundtrip() -> None:
    st = RamStorage()
    wr = w2.OrderedHashWriter(_new(st))
    keys = [f"k{i:03d}".encode() for i in range(0, 100, 2)]
    for k in keys:
        wr.add(k, k.upper())
    with pytest.raises(ValueError, match="Keys must increase"):
        wr.add(b"k000", b"x")  # keys must increase
    wr.close()

    rd = w2.OrderedHashReader(st.open_file("f"))
    try:
        assert rd.closest_key(b"k003") == b"k004"
        assert rd.closest_key(b"k004") == b"k004"
        assert rd.closest_key(b"zzz") is None
        assert rd.closest_key(b"") == b"k000"
        assert list(rd.keys_from(b"k095")) == [b"k096", b"k098"]
        assert list(rd.items_from(b"k097")) == [(b"k098", b"K098")]
        assert list(rd.keys_from(b"zzz")) == []
        with pytest.raises(TypeError):
            rd.closest_key("k003")  # type: ignore[arg-type]
    finally:
        rd.close()


@pytest.mark.parametrize("count", [10, 600, 70000])
def test_ordered_hash_index_sizes(count: int) -> None:
    st = RamStorage()
    wr = w2.OrderedHashWriter(_new(st))
    for i in range(count):
        wr.add(f"{i:06d}".encode(), b"v")
    wr.close()
    rd = w2.OrderedHashReader(st.open_file("f"))
    try:
        assert rd.indexlen == count
        last = f"{count - 1:06d}".encode()
        assert rd.closest_key(last) == last
        assert rd.closest_key(b"000000") == b"000000"
    finally:
        rd.close()


def test_ordered_hash_reader_unknown_index_type() -> None:
    st = RamStorage()
    wr = w2.OrderedHashWriter(_new(st))
    wr.add(b"a", b"b")
    wr.close()
    original = w2.HashReader._read_extras

    def bad_extras(self: Any) -> None:
        original(self)
        self.extras["indextype"] = "e"

    w2.HashReader._read_extras = bad_extras  # type: ignore[method-assign]
    try:
        with pytest.raises(ValueError, match="Unknown index type e"):
            w2.OrderedHashReader(st.open_file("f"))
    finally:
        w2.HashReader._read_extras = original  # type: ignore[method-assign]


# ---------------------------------------------------------------- helpers


def test_minimize_ids_roundtrip() -> None:
    for ids, expected in [([1, 2, 200], "B"), ([1, 300], "H"), ([1, 70000], "I")]:
        for comp in (0, 3):
            code, string = w2.minimize_ids(array("I", ids), False, compression=comp)
            assert code == expected
            assert list(w2.deminimize_ids(code, len(ids), string, compression=comp)) == ids
    code, string = w2.minimize_ids(["a", "b", "z"], True, compression=3)
    assert code == ""
    assert w2.deminimize_ids(code, 3, string, compression=3) == ["a", "b", "z"]


def test_minimize_weights_roundtrip() -> None:
    assert w2.minimize_weights(array("f", [1.0, 1.0])) == b""
    assert list(w2.deminimize_weights(3, b"", compression=3)) == [1.0, 1.0, 1.0]
    for comp in (0, 3):
        s = w2.minimize_weights(array("f", [1.0, 2.5, 0.5]), compression=comp)
        assert list(w2.deminimize_weights(3, s, compression=comp)) == [1.0, 2.5, 0.5]


def test_minimize_values_roundtrip() -> None:
    assert w2.minimize_values(0, None) == b""
    assert w2.deminimize_values(0, 3, b"") == [None, None, None]
    for comp in (0, 3):
        s = w2.minimize_values(2, [b"ab", b"cd"], compression=comp)
        assert w2.deminimize_values(2, 2, s, compression=comp) == [b"ab", b"cd"]
        s = w2.minimize_values(-1, [b"x", b"yyy"], compression=comp)
        assert w2.deminimize_values(-1, 2, s, compression=comp) == [b"x", b"yyy"]


def test_block_roundtrip_and_stats() -> None:
    blk = w2.W2Block(2)
    assert len(blk) == 0
    with pytest.raises(IndexError):
        blk.min_id()
    with pytest.raises(IndexError):
        blk.max_id()
    blk.add(3, 1.0, b"aa", length=5)
    blk.add(7, 2.0, b"bb", length=9)
    blk.add(9, 1.0, b"cc", length=2)
    assert (blk.min_id(), blk.max_id()) == (3, 9)
    assert (blk.min_length(), blk.max_length(), blk.max_weight()) == (2, 9, 2.0)
    assert len(blk) == 3
    assert blk.__nonzero__()

    st = RamStorage()
    f = _new(st, "b")
    blk.to_file(f, compression=3)
    f.close()
    pf = st.open_file("b")
    got = w2.W2Block.from_file(pf, 2)
    assert got.count == 3
    assert got.maxid == 9
    assert list(got.read_ids()) == [3, 7, 9]
    assert list(got.read_weights()) == [1.0, 2.0, 1.0]
    assert got.read_values() == [b"aa", b"bb", b"cc"]
    assert got.maxweight == 2.0
    pf.close()


def test_block_no_values_all_unit_weights() -> None:
    blk = w2.W2Block(0)
    blk.add(1, 1.0, None, length=1)
    blk.add(2, 1.0, None, length=1)
    st = RamStorage()
    f = _new(st, "b")
    blk.to_file(f, compression=0)
    f.close()
    pf = st.open_file("b")
    got = w2.W2Block.from_file(pf, 0)
    assert list(got.read_weights()) == [1.0, 1.0]
    assert got.read_values() == [None, None]
    pf.close()


def test_terminfo_string_roundtrip_offset_and_inline() -> None:
    blk = w2.W2Block(0)
    blk.add(2, 1.5, None, length=4)
    blk.add(5, 0.5, None, length=8)
    for postings in (1234, ((2, 5), (1.5, 0.5), None), None):
        ti = w2.FileTermInfo()
        ti.add_block(blk)
        ti.postings = postings
        got = w2.FileTermInfo.from_string(ti.to_string())
        assert got.weight() == pytest.approx(2.0)
        assert got.doc_frequency() == 2
        assert got.min_id() == 2
        assert got.max_id() == 5
        assert got.max_weight() == pytest.approx(1.5)
        assert got.postings == (postings if postings is not None else -1)


def test_terminfo_empty_roundtrip() -> None:
    ti = w2.FileTermInfo()
    ti.postings = 0
    got = w2.FileTermInfo.from_string(ti.to_string())
    assert got.min_id() is None
    assert got.doc_frequency() == 0


def test_terminfo_legacy_formats() -> None:
    def legacy(v: tuple) -> bytes:
        return dumps(v, 2)[:-1]  # drop the STOP opcode, as the writer does

    one = w2.FileTermInfo.from_string(legacy((77,)))
    assert (one.weight(), one.doc_frequency(), one.postings) == (1, 1, 77)
    two = w2.FileTermInfo.from_string(legacy((88, 4)))
    assert (two.weight(), two.doc_frequency(), two.postings) == (4, 4, 88)
    three = w2.FileTermInfo.from_string(legacy((3.0, 99, 2)))
    assert (three.weight(), three.doc_frequency(), three.postings) == (3.0, 2, 99)


def test_terminfo_static_readers() -> None:
    st = RamStorage()
    blk = w2.W2Block(0)
    blk.add(1, 2.0, None, length=3)
    blk.add(4, 3.0, None, length=6)
    ti = w2.FileTermInfo()
    ti.add_block(blk)
    ti.postings = 10
    f = _new(st, "t")
    f.write(ti.to_string())
    f.close()
    pf = st.open_file("t")
    assert w2.FileTermInfo.read_weight(pf, 0) == pytest.approx(5.0)
    assert w2.FileTermInfo.read_doc_freq(pf, 0) == 2
    assert w2.FileTermInfo.read_min_and_max_length(pf, 0) == (3, 6)
    assert w2.FileTermInfo.read_max_weight(pf, 0) == pytest.approx(3.0)
    pf.close()


def test_inmemory_lengths_roundtrip_and_merge() -> None:
    lens = w2.InMemoryLengths()
    lens.add(0, "f", 3)
    lens.add(2, "f", 10)
    lens.add(1, "g", 0)  # zero length is ignored
    lens.add(1, "h", 5)
    assert lens.doc_field_length(0, "f") == 3
    assert lens.doc_field_length(1, "f") == 0
    assert lens.doc_field_length(9, "f", default=-1) == -1
    assert lens.doc_field_length(0, "nofield", default=-2) == -2
    assert lens.min_field_length("f") == 0
    assert lens.max_field_length("f") == 10
    assert lens.field_length("f") == 13
    lens.close()

    other = w2.InMemoryLengths()
    other.add(0, "f", 4)
    other.add(0, "z", 6)
    lens.add_other(other)
    assert lens.doc_count_all() == 4
    assert lens.doc_field_length(3, "f") == 4
    assert lens.doc_field_length(3, "z") == 6
    assert lens.field_length("f") == 17

    st = RamStorage()
    lens.to_file(_new(st, "l"), 4)
    mem = w2.InMemoryLengths.from_file(st.open_file("l"), 4)
    assert mem.doc_count_all() == 4
    assert mem.doc_field_length(2, "f") == 10
    assert mem.field_length("h") == 5
    assert mem.max_field_length("f") == 10
    assert mem.min_field_length("nofield") == 0
    mem.close()

    disk = w2.OnDiskLengths(st.open_file("l"), 4)
    try:
        assert disk.doc_field_length(2, "f") == 10
        assert disk.doc_field_length(0, "nofield", default=7) == 7
        assert disk.doc_count_all() == 4
        assert disk.field_length("f") == 17
        assert disk.max_field_length("f") == 10
        assert disk.min_field_length("f") == 0
        assert disk.field_length("nofield") == 0
        assert disk.max_field_length("nofield") == 0
    finally:
        disk.close()


def test_stored_field_writer_reader_roundtrip() -> None:
    st = RamStorage()
    wr = w2.StoredFieldWriter(_new(st, "s"))
    for d in [{"a": 1, "b": "x"}, {"b": "y"}, {}, {"c": [1, 2], "a": None}]:
        wr.add(d)
    wr.close()
    expected = [{"a": 1, "b": "x"}, {"b": "y"}, {}, {"c": [1, 2]}]

    rd = w2.StoredFieldReader(st.open_file("s"))
    try:
        assert rd.length == 4
        assert list(rd) == expected
        assert [rd[i] for i in range(4)] == expected
        with pytest.raises(IndexError):
            rd[4]
    finally:
        rd.close()

    wr2 = w2.StoredFieldWriter(_new(st, "s2"))
    rd = w2.StoredFieldReader(st.open_file("s"))
    wr2.add_reader(rd)
    wr2.close()
    rd.close()
    rd2 = w2.StoredFieldReader(st.open_file("s2"))
    assert list(rd2) == expected
    rd2.close()


def test_stored_field_reader_old_dict_names() -> None:
    st = RamStorage()
    f = _new(st, "old")
    f.write_long(0)
    f.write_uint(0)
    dirpos = f.tell()
    f.write_pickle({"b": 1, "a": 0})
    f.flush()
    f.seek(0)
    f.write_long(dirpos)
    f.close()
    rd = w2.StoredFieldReader(st.open_file("old"))
    assert rd.names == ["a", "b"]
    rd.close()


def test_w2segment_deletion_and_misc() -> None:
    seg = w2.W2Segment("MAIN", doccount=5)
    assert seg.doc_count_all() == 5
    assert seg.doc_count() == 5
    assert not seg.has_deletions()
    assert list(seg.deleted_docs()) == []
    assert not seg.is_deleted(1)
    seg.delete_document(1)
    seg.delete_document(3)
    assert seg.has_deletions()
    assert seg.deleted_count() == 2
    assert seg.doc_count() == 3
    assert seg.is_deleted(1)
    assert sorted(seg.deleted_docs()) == [1, 3]
    seg.delete_document(1, delete=False)  # undelete
    assert not seg.is_deleted(1)
    assert seg.deleted_count() == 1
    seg.delete_document(99, delete=False)  # not deleted: harmless
    assert seg.deleted_count() == 1
    seg.set_doc_count(7)
    assert seg.doc_count_all() == 7
    assert seg.codec(blocklimit=9).blocklimit == 9


def test_w2codec_new_segment_and_options() -> None:
    codec = W2Codec(blocklimit=5, compression=0, loadlengths=True, inlinelimit=2)
    seg = codec.new_segment(RamStorage(), "IDX")
    assert isinstance(seg, w2.W2Segment)
    assert seg.indexname == "IDX"
    assert (codec.blocklimit, codec.compression, codec.loadlengths, codec.inlinelimit) == (
        5,
        0,
        True,
        2,
    )


def test_perdoc_writer_rejects_bad_blocklimit() -> None:
    with pytest.raises(ValueError, match="^$"):
        w2.W2PerDocWriter(RamStorage(), w2.W2Segment("MAIN"), blocklimit="x")  # type: ignore[arg-type]


def test_fieldwriter_state_errors() -> None:
    fw = w2.W2FieldWriter(RamStorage(), w2.W2Segment("MAIN"))
    with pytest.raises(ValueError, match="Called finish_term when not in a block"):
        fw.finish_term()
    with pytest.raises(ValueError, match="Called finish_field before start_field"):
        fw.finish_field()
    fw.start_field("body", fields.TEXT())
    fw.start_term(b"a")
    with pytest.raises(ValueError, match="Called start_term in a block"):
        fw.start_term(b"b")
    fw.add(0, 1.0, None, 1)
    fw.finish_term()
    fw.finish_field()
    fw.close()
    assert fw.is_closed


# ---------------------------------------------------------------- end to end


@pytest.mark.parametrize(
    "codec",
    [
        W2Codec(),
        W2Codec(blocklimit=2, inlinelimit=3, compression=0),
        W2Codec(blocklimit=3, inlinelimit=2, compression=6),
    ],
    ids=["default", "small-blocks-inline", "mid"],
)
def test_postings_and_terms(codec: W2Codec) -> None:
    ix = _build(codec)
    try:
        with _reader(ix) as r:
            assert r.doc_count() == len(BODIES)
            assert r.doc_count_all() == len(BODIES)
            assert list(r.lexicon("body")) == [
                b"apple",
                b"banana",
                b"cherry",
                b"date",
                b"elder",
                b"fig",
            ]
            assert list(r.expand_prefix("body", "ba")) == [b"banana"]
            assert list(r.expand_prefix("body", "zz")) == []
            assert r.frequency("body", "apple") == 7  # 2 + 1 + 4
            assert r.doc_frequency("body", "apple") == 3
            assert r.frequency("body", "cherry") == 5
            assert r.doc_frequency("body", "nothing") == 0
            assert ("body", "apple") in r
            assert ("body", "zzz") not in r
            assert ("nofield", "x") not in r
            assert _ids(r.postings("body", "apple")) == [0, 2, 5]
            assert _ids(r.postings("body", "cherry")) == [0, 1, 3]
            assert _ids(r.postings("body", "date")) == [2]
            m = r.postings("body", "apple")
            weights = []
            while m.is_active():
                weights.append(m.weight())
                m.next()
            assert weights == [2.0, 1.0, 4.0]
            with pytest.raises(TermNotFound):
                r.postings("body", "zzz")
            ti = r.term_info("body", "apple")
            assert ti.weight() == 7
            assert ti.doc_frequency() == 3
            assert ti.min_id() == 0
            assert ti.max_id() == 5
    finally:
        ix.close()


def test_many_postings_skip_and_blocks() -> None:
    bodies = ["common word"] * 40 + ["rare"] * 3
    ix = _build(W2Codec(blocklimit=4), bodies=bodies)
    try:
        with _reader(ix) as r:
            m = r.postings("body", "common")
            assert m.blockcount == 8  # a block is flushed when it exceeds blocklimit (5 > 4)
            nblocks = m.blockcount
            assert list(m.all_ids()) == list(range(40))

            m = r.postings("body", "common")
            m.skip_to(0)
            assert m.id() == 0
            m.skip_to(17)
            assert m.id() == 17
            assert m.is_active()
            m.skip_to(5)  # never moves backwards
            assert m.id() == 17
            m.skip_to(39)
            assert m.id() == 39
            m.skip_to(40)
            assert not m.is_active()
            with pytest.raises(ReadTooFar):
                m.skip_to(50)

            m = r.postings("body", "common")
            m.skip_to(23)
            assert m.id() == 23
            assert _ids(m) == list(range(23, 40))

            m = r.postings("body", "common")
            assert m.block_min_length() == 2
            assert m.block_max_length() == 2
            assert m.block_max_weight() == 1.0
            crossed = 0
            while m.is_active():
                if m.next():
                    crossed += 1
            assert crossed == nblocks
            with pytest.raises(ValueError, match="No next block"):
                m._next_block()
    finally:
        ix.close()


def test_matcher_scoring_and_quality() -> None:
    from whoosh import scoring

    ix = _build(W2Codec(blocklimit=4), bodies=["ww xx"] * 12)
    try:
        with ix.searcher(weighting=scoring.BM25F()) as s:
            q = query.Term("body", "ww")
            m = q.matcher(s)
            assert m.is_active()
            assert m.score() > 0

            def fresh() -> Any:
                scorer = scoring.BM25F().scorer(s, "body", b"ww")
                return s.reader().postings("body", "ww", scorer=scorer)

            m3 = fresh()
            assert m3.skip_to_quality(0.0) == 0  # first block already good enough
            assert m3.block_max_wol() > 0
            m2 = fresh()
            assert m2.skip_to_quality(1e9) == 3  # nothing is good enough: skip all blocks
            assert not m2.is_active()
            hits = s.search(q, limit=None)
            assert len(hits) == 12
            assert all(h.score > 0 for h in hits)
    finally:
        ix.close()


def test_search_stored_fields_and_queries() -> None:
    ix = _build()
    try:
        with ix.searcher() as s:
            doc = s.document(id="3")
            assert doc["body"] == BODIES[3]
            assert doc["note"] == "note3"
            assert doc["n"] == 30
            qp = QueryParser("body", ix.schema)
            hits = s.search(qp.parse("apple"))
            assert sorted(h["id"] for h in hits) == ["0", "2", "5"]
            assert hits[0]["id"] == "5"  # highest tf in a short field
            hits = s.search(qp.parse("apple AND cherry"))
            assert [h["id"] for h in hits] == ["0"]
            hits = s.search(query.Term("kw", "red"))
            assert sorted(h["id"] for h in hits) == ["1", "3", "5"]
            hits = s.search(query.NumericRange("n", 10, 30))
            assert sorted(h["id"] for h in hits) == ["1", "2", "3"]
            assert sorted(d["id"] for d in s.documents(kw="green")) == ["0", "2", "4"]
            assert sorted(s.reader().all_doc_ids()) == list(range(6))
            assert [d["id"] for d in s.reader().all_stored_fields()] == [str(i) for i in range(6)]
    finally:
        ix.close()


def test_positions_phrase_query() -> None:
    ix = _build(bodies=["alpha beta gamma", "beta alpha gamma", "gamma alpha beta"])
    try:
        with ix.searcher() as s:
            hits = s.search(query.Phrase("body", ["alpha", "beta"]))
            assert [h["id"] for h in hits] == ["0", "2"]
            hits = s.search(query.Phrase("body", ["gamma", "alpha"]))
            assert sorted(h["id"] for h in hits) == ["2"]
    finally:
        ix.close()


def test_field_lengths() -> None:
    ix = _build()
    try:
        with _reader(ix) as r:
            assert r.doc_field_length(0, "body") == 4
            assert r.doc_field_length(1, "body") == 2
            assert r.doc_field_length(4, "body") == 1
            assert r.doc_field_length(5, "body") == 5
            assert r.doc_field_length(0, "nofield", default=-1) == -1
            assert r.doc_field_length(99, "body", default=-1) == -1
            assert r.field_length("body") == sum(len(b.split()) for b in BODIES)
            assert r.min_field_length("body") == 1
            assert r.max_field_length("body") == 5
            assert r.field_length("nofield") == 0
    finally:
        ix.close()


def test_vectors() -> None:
    ix = _build()
    try:
        with _reader(ix) as r:
            assert r.has_vector(0, "body")
            assert r.has_vector(5, "body")
            assert not r.has_vector(0, "id")
            assert not r.has_vector(99, "body")
            vec = r.vector(0, "body")
            items = []
            while vec.is_active():
                items.append((vec.id(), vec.weight()))
                vec.next()
            assert items == [("apple", 2.0), ("banana", 1.0), ("cherry", 1.0)]
            assert dict(r.vector_as("weight", 5, "body")) == {"apple": 4.0, "fig": 1.0}
    finally:
        ix.close()


def test_vectors_multi_block() -> None:
    words = [f"w{i:02d}" for i in range(11)]
    ix = _build(W2Codec(blocklimit=4), bodies=[" ".join(words), "w00"])
    try:
        with _reader(ix) as r:
            vec = r.vector(0, "body")
            seen = []
            while vec.is_active():
                seen.append(vec.id())
                vec.next()
            assert seen == words
    finally:
        ix.close()


def test_no_vectors_index() -> None:
    schema = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT)
    ix = RamStorage().create_index(schema)
    w = ix.writer(codec=W2Codec())
    w.add_document(id="1", body="plain text")
    w.commit()
    try:
        with _reader(ix) as r:
            assert not r.has_vector(0, "body")
    finally:
        ix.close()


def test_spelling_graph() -> None:
    ix = _build()
    try:
        seg = ix._segments()[0]
        files = seg.open_compound_file(ix.storage)
        graph = W2Codec().graph_reader(files, seg)
        try:
            assert graph.has_root("body")
            node = Node(graph, graph.root("body"))
            assert list(node.flatten_strings()) == [
                "apple",
                "banana",
                "cherry",
                "date",
                "elder",
                "fig",
            ]
        finally:
            graph.close()
    finally:
        ix.close()


def test_graph_reader_missing_raises_nographerror() -> None:
    ix = RamStorage().create_index(fields.Schema(id=fields.ID(stored=True)))
    w = ix.writer(codec=W2Codec())
    w.add_document(id="1")
    w.commit()
    try:
        seg = ix._segments()[0]
        files = seg.open_compound_file(ix.storage)
        with pytest.raises(w2.NoGraphError):
            W2Codec().graph_reader(files, seg)
    finally:
        ix.close()


def test_add_spell_word() -> None:
    st = RamStorage()
    seg = w2.W2Segment("MAIN")
    fw = w2.W2FieldWriter(st, seg)
    fw.start_field("body", fields.TEXT(spelling=True))
    fw.add_spell_word("body", "zebra")
    fw.finish_field()
    fw.close()
    assert st.file_exists(seg.make_filename(W2Codec.DAWG_EXT))


def test_non_text_fields_do_not_need_spelling_attribute() -> None:
    # Regression: W2FieldWriter.start_field used fieldobj.spelling directly,
    # which ID/NUMERIC/KEYWORD-less fields do not define.
    fw = w2.W2FieldWriter(RamStorage(), w2.W2Segment("MAIN"))
    fw.start_field("id", fields.ID())
    assert fw.spelling is False
    fw.finish_field()
    fw.close()


def test_segment_undelete_does_not_raise() -> None:
    # Regression: undeleting used set.clear(docnum), a TypeError.
    seg = w2.W2Segment("MAIN", doccount=2, deleted={0})
    seg.delete_document(0, delete=False)
    assert not seg.is_deleted(0)


def test_cdb_hash_accepts_bytes_and_str() -> None:
    # Regression: iterating bytes yields ints, ord() on them raised TypeError.
    assert w2.cdb_hash(b"abc") == w2.cdb_hash("abc")


def test_terms_reader_indexed_field_names() -> None:
    # Regression: merging W2 segments needs W2TermsReader.indexed_field_names.
    ix = _build()
    try:
        with _reader(ix) as r:
            assert sorted(r.indexed_field_names()) == ["body", "id", "kw", "n"]
    finally:
        ix.close()


def test_deletions_and_optimize() -> None:
    ix = _build(W2Codec(blocklimit=2))
    w = ix.writer(codec=W2Codec(blocklimit=2))
    w.delete_by_term("id", "2")
    w.commit(merge=False)
    try:
        with ix.searcher() as s:
            assert s.doc_count() == 5
            assert s.doc_count_all() == 6
            assert s.reader().has_deletions()
            assert s.reader().is_deleted(2)
            assert sorted(s.reader().all_doc_ids()) == [0, 1, 3, 4, 5]
            hits = s.search(query.Term("body", "apple"))
            assert sorted(h["id"] for h in hits) == ["0", "5"]
        w = ix.writer(codec=W2Codec(blocklimit=2))
        w.commit(optimize=True)
        with ix.searcher() as s:
            assert s.doc_count() == 5
            assert s.doc_count_all() == 5
            assert len(s.search(query.Term("body", "date"))) == 0
    finally:
        ix.close()


def test_merge_two_segments_then_optimize() -> None:
    ix = _build()
    w = ix.writer(codec=W2Codec())
    for i in range(10, 13):
        w.add_document(id=str(i), body="apple zebra", n=i, kw="x", note="n")
    w.commit(merge=False)
    assert len(ix._segments()) == 2
    w = ix.writer(codec=W2Codec())
    w.commit(optimize=True)
    try:
        assert len(ix._segments()) == 1
        with ix.searcher() as s:
            assert s.doc_count() == 9
            ids = sorted(h["id"] for h in s.search(query.Term("body", "apple")))
            assert ids == ["0", "10", "11", "12", "2", "5"]
            assert s.reader().frequency("body", "zebra") == 3
            assert s.reader().doc_frequency("body", "apple") == 6
            assert s.reader().has_vector(0, "body")
            assert s.document(id="11")["body"] == "apple zebra"
    finally:
        ix.close()


def test_filestorage_roundtrip_and_reopen(tmp_path: Any) -> None:
    storage = FileStorage(str(tmp_path))
    storage.create()
    ix = storage.create_index(_schema())
    w = ix.writer(codec=W2Codec())
    for i, body in enumerate(BODIES):
        w.add_document(id=str(i), body=body, n=i, kw="k", note="x")
    w.commit()
    ix.close()
    ix2 = index.open_dir(str(tmp_path))
    try:
        with ix2.searcher() as s:
            assert s.doc_count() == len(BODIES)
            ids = sorted(h["id"] for h in s.search(query.Term("body", "banana")))
            assert ids == ["0", "1", "4"]
    finally:
        ix2.close()


def test_segment_validate() -> None:
    from whoosh.index import IndexCorruptedError

    ix = _build()
    try:
        ix._segments()[0].validate(ix.storage)  # compound segment: nothing to check
    finally:
        ix.close()

    st = RamStorage()
    seg = w2.W2Segment("MAIN")
    seg.compound = False
    for ext, content in (
        (W2Codec.TERMS_EXT, b"x"),
        (W2Codec.POSTS_EXT, b"BAD!more"),
        (W2Codec.LENGTHS_EXT, b"x"),
        (W2Codec.STORED_EXT, b"x"),
    ):
        f = seg.create_file(st, ext)
        f.write(content)
        f.close()
    with pytest.raises(IndexCorruptedError):
        seg.validate(st)


# ---------------------------------------------------------------- legacy fields


def test_old_numeric_text_conversion() -> None:
    f = w2.OLD_NUMERIC(int, stored=True)
    assert f.self_parsing()
    for n in (-5, 0, 7, 123456789):
        assert f.from_text(f.to_text(n)) == n
        assert f.from_bytes(f.to_bytes(n)) == n
    assert f.to_bytes(b"raw") == b"raw"
    assert f.process_text("5") == (f.to_text("5"),)
    assert f.prepare_number(None) is None
    assert f.prepare_number("42") == 42
    fl = w2.OLD_NUMERIC(float)
    assert fl.from_text(fl.to_text(2.5)) == pytest.approx(2.5)
    with pytest.raises(TypeError):
        w2.OLD_NUMERIC(w2.Decimal)
    with pytest.raises(TypeError):
        w2.OLD_NUMERIC(str)


def test_old_numeric_decimal_places() -> None:
    f = w2.OLD_NUMERIC(int, decimal_places=2)
    assert str(f.from_text(f.to_text("1.25"))) == "1.25"


def test_old_numeric_queries() -> None:
    f = w2.OLD_NUMERIC(int)
    assert isinstance(f.parse_query("n", "*"), query.Every)
    q = f.parse_query("n", "12")
    assert isinstance(q, query.Term)
    assert q.text == f.to_text(12)
    assert f.parse_query("n", "abc").error
    rq = f.parse_range("n", "3", "9", False, True)
    assert isinstance(rq, query.NumericRange)
    assert (rq.start, rq.end, rq.endexcl) == (3, 9, True)
    assert isinstance(f.parse_range("n", None, None, False, False), query.NumericRange)
    with pytest.raises(QueryParserError):
        f.parse_range("n", "abc", None, False, False)


class _FakeReader:
    def __init__(self, terms: list[str]) -> None:
        self._terms = terms

    def lexicon(self, fieldname: str) -> list[str]:
        return self._terms


def test_old_numeric_setstate_and_sortable_terms() -> None:
    g = w2.OLD_NUMERIC.__new__(w2.OLD_NUMERIC)
    g.__setstate__({"type": int})
    assert g.numtype is int
    assert g.bits == 64
    # Only the full-precision terms before the first shifted term are yielded.
    reader = _FakeReader(["\x00a", "\x00b", "\x01c", "\x00d"])
    assert list(g.sortable_terms(reader, "n")) == ["\x00a", "\x00b"]


def test_old_datetime() -> None:
    f = w2.OLD_DATETIME(stored=True)
    dt = datetime(2020, 5, 17, 12, 30, 15)
    assert f.from_text(f.to_text(dt)) == dt
    assert f.to_text("20200517123015") == f.to_text(dt)
    with pytest.raises(TypeError):
        f.to_text(3.5)
    assert isinstance(f.parse_query("d", "2020"), query.NumericRange)
    assert isinstance(f.parse_query("d", "20200517123015000000"), query.Term)
    assert f.parse_query("d", "nonsense").error
    rq = f.parse_range("d", "2020", "2021", False, False)
    assert isinstance(rq, query.NumericRange)
    assert rq.start < rq.end
    assert isinstance(f.parse_range("d", None, None, False, False), query.Every)
    assert f.parse_range("d", "2020", None, False, False).end is None
    assert f._parse_datestring("2020 05-17.12").hour == 12
    with pytest.raises(Exception, match="parseable"):
        f._parse_datestring("xx")


def test_text_conversion_functions() -> None:
    for x in (-100, 0, 99, 2**20):
        assert w2.text_to_int(w2.int_to_text(x)) == x
        assert w2.text_to_long(w2.long_to_text(x)) == x
    assert w2.text_to_float(w2.float_to_text(1.5)) == pytest.approx(1.5)
    assert w2.text_to_sortable_int(w2.sortable_int_to_text(77)) == 77
    assert w2.text_to_sortable_long(w2.sortable_long_to_text(2**40)) == 2**40
    assert w2.text_to_sortable_int(w2.sortable_int_to_text(256, shift=4)) == 16
    assert w2.sortable_long_to_text(256, shift=4)[0] == chr(4)
    texts = [w2.long_to_text(n) for n in (-10, -1, 0, 3, 50)]
    assert texts == sorted(texts)


def test_hash_over_plain_bytesio() -> None:
    buf = io.BytesIO()
    wr = w2.HashWriter(StructFile(buf))
    wr.add(b"k", b"v")
    wr._write_hashes()
    wr._write_extras()
    wr._write_directory()
    rd = w2.HashReader(StructFile(io.BytesIO(buf.getvalue())))
    assert rd[b"k"] == b"v"


@pytest.mark.xfail(
    strict=True,
    reason="W2TermsReader has no cursor(), so SegmentReader.terms_within / searcher.suggest "
    "cannot work on a W2 segment (needs a design decision: add cursor support or fall back "
    "to the spelling graph)",
)
def test_suggest_on_w2_segment() -> None:
    ix = _build()
    try:
        with ix.searcher() as s:
            assert "apple" in s.suggest("body", "aple")
    finally:
        ix.close()
