"""Coverage tests for ``whoosh.index`` (create/open helpers, FileIndex, TOC, errors)."""

from __future__ import annotations

import asyncio
import logging
import struct
from pathlib import Path
from typing import Any

import pytest

import whoosh
from whoosh import fields, index, query
from whoosh.filedb.filestore import FileStorage, RamStorage, ReadOnlyError
from whoosh.index import (
    TOC,
    EmptyIndexError,
    FileIndex,
    Index,
    IndexCorruptedError,
    IndexVersionError,
    OutOfDateError,
)
from whoosh.system import _FLOAT_SIZE, _INT_SIZE, _LONG_SIZE

SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))


def add_docs(ix: Index, *bodies: str, start: int = 0) -> None:
    w = ix.writer()
    for i, body in enumerate(bodies, start):
        w.add_document(id=str(i), body=body)
    w.commit()


def overwrite(st: RamStorage, name: str, data: bytes) -> None:
    f = st.create_file(name)
    f.write(data)
    f.close()


# ------------------------------------------------------------------- errors


def test_error_hierarchy() -> None:
    for cls in (OutOfDateError, EmptyIndexError, IndexCorruptedError, IndexVersionError):
        assert issubclass(cls, index.IndexError)
    assert issubclass(index.LockError, Exception)


def test_index_version_error_attributes() -> None:
    e = IndexVersionError("bad", -5, release=(1, 2, 3))
    assert str(e) == "bad"
    assert e.version == -5
    assert e.release == (1, 2, 3)
    assert IndexVersionError("x", 1).release is None


# ----------------------------------------------------- create_in / open_dir


def test_create_in_open_dir_roundtrip(tmp_path: Path) -> None:
    ix = index.create_in(str(tmp_path), SCHEMA)
    assert isinstance(ix, FileIndex)
    assert ix.indexname == "MAIN"
    add_docs(ix, "alpha beta", "gamma delta")
    ix.close()
    again = index.open_dir(str(tmp_path))
    assert again.doc_count() == 2
    with again.searcher() as s:
        assert [h["id"] for h in s.search(query.Term("body", "gamma"))] == ["1"]
    again.close()


def test_create_via_storage_creates_directory(tmp_path: Path) -> None:
    target = tmp_path / "newdir"
    storage = FileStorage(str(target)).create()
    ix = FileIndex.create(storage, SCHEMA)
    assert target.is_dir()
    ix.close()


def test_open_dir_missing_or_empty_raises(tmp_path: Path) -> None:
    with pytest.raises(EmptyIndexError):
        index.open_dir(str(tmp_path))
    with pytest.raises(EmptyIndexError):
        index.open_dir(str(tmp_path / "does-not-exist"))


def test_named_indexes_share_directory(tmp_path: Path) -> None:
    a = index.create_in(str(tmp_path), SCHEMA, indexname="A")
    b = index.create_in(str(tmp_path), SCHEMA, indexname="B")
    add_docs(a, "alpha one")
    add_docs(b, "beta one", "beta two")
    assert index.open_dir(str(tmp_path), indexname="A").doc_count() == 1
    assert index.open_dir(str(tmp_path), indexname="B").doc_count() == 2
    assert index.exists_in(str(tmp_path), indexname="A")
    assert index.exists_in(str(tmp_path), indexname="B")
    assert not index.exists_in(str(tmp_path))  # default MAIN absent
    a.close()
    b.close()


def test_create_in_overwrites_previous_index(tmp_path: Path) -> None:
    ix = index.create_in(str(tmp_path), SCHEMA)
    add_docs(ix, "alpha beta")
    ix2 = index.create_in(str(tmp_path), SCHEMA)
    assert ix2.doc_count() == 0
    assert ix2.latest_generation() == 0


def test_exists_in(tmp_path: Path) -> None:
    assert index.exists_in(str(tmp_path / "nope")) is False
    assert index.exists_in(str(tmp_path)) is False
    index.create_in(str(tmp_path), SCHEMA)
    assert index.exists_in(str(tmp_path)) is True
    assert index.exists_in(str(tmp_path), "OTHER") is False


def test_exists_on_storage() -> None:
    st = RamStorage()
    assert index.exists(st) is False
    st.create_index(SCHEMA)
    assert index.exists(st) is True
    assert index.exists(st, "OTHER") is False


def test_version_in_and_version(tmp_path: Path) -> None:
    index.create_in(str(tmp_path), SCHEMA)
    release, ver = index.version_in(str(tmp_path))
    assert tuple(release) == tuple(whoosh.__version__)
    assert ver == index._CURRENT_TOC_VERSION
    st = RamStorage()
    st.create_index(SCHEMA, indexname="N")
    assert index.version(st, "N")[1] == index._CURRENT_TOC_VERSION
    with pytest.raises(EmptyIndexError):
        index.version(RamStorage())


def test_version_reports_unknown_toc_version(monkeypatch: pytest.MonkeyPatch) -> None:
    st = RamStorage()
    monkeypatch.setattr(index, "_CURRENT_TOC_VERSION", -5)
    TOC(SCHEMA, [], 0).write(st, "MAIN")
    monkeypatch.undo()
    assert index.version(st) == (None, -5)
    with pytest.raises(IndexVersionError) as ei:
        FileIndex(st)
    assert ei.value.version == -5
    assert ei.value.release is None


def test_open_dir_readonly(tmp_path: Path) -> None:
    index.create_in(str(tmp_path), SCHEMA)
    ro = index.open_dir(str(tmp_path), readonly=True)
    with pytest.raises(ReadOnlyError):
        ro.writer()
    assert ro.doc_count() == 0
    ro.close()


def test_open_dir_schema_override(tmp_path: Path) -> None:
    index.create_in(str(tmp_path), SCHEMA)
    other = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True), extra=fields.ID)
    ix = index.open_dir(str(tmp_path), schema=other)
    assert "extra" in ix._schema
    ix.close()


# --------------------------------------------------------------- FileIndex


def test_fileindex_constructor_validation() -> None:
    with pytest.raises(ValueError, match="not a Storage"):
        FileIndex("some/dir")
    st = RamStorage()
    st.create_index(SCHEMA)
    with pytest.raises(ValueError, match="not a string"):
        FileIndex(st, indexname=3)


def test_fileindex_repr_and_lock() -> None:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    assert repr(ix).startswith("FileIndex(")
    assert "'MAIN'" in repr(ix)
    assert ix.lock("WRITELOCK") is st.lock("MAIN_WRITELOCK")


def test_generation_and_empty_and_counts() -> None:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    assert ix.latest_generation() == 0
    assert ix.is_empty() is True
    assert ix.doc_count() == 0
    assert ix.doc_count_all() == 0
    add_docs(ix, "alpha beta", "gamma delta epsilon")
    assert ix.latest_generation() == 1
    assert ix.is_empty() is False
    assert ix.doc_count() == 2
    assert ix.doc_count_all() == 2
    add_docs(ix, "zeta eta", start=2)
    assert ix.latest_generation() == 2
    assert ix.doc_count() == 3


def test_field_length_and_max_field_length() -> None:
    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta", "gamma delta epsilon")
    assert ix.field_length("body") == 5
    assert ix.max_field_length("body") == 3


def test_schema_release_version_properties() -> None:
    ix = RamStorage().create_index(SCHEMA)
    assert list(ix.schema.names()) == ["body", "id"]
    assert tuple(ix.release) == tuple(whoosh.__version__)
    assert ix.version == index._CURRENT_TOC_VERSION
    assert ix.up_to_date() is True
    assert ix.refresh() is ix
    assert ix.close() is None


def test_last_modified(tmp_path: Path) -> None:
    ram = RamStorage().create_index(SCHEMA)
    assert ram.last_modified() == -1
    ix = index.create_in(str(tmp_path), SCHEMA)
    first = ix.last_modified()
    assert first > 0
    add_docs(ix, "alpha beta")
    assert ix.last_modified() >= first


def test_reader_on_empty_index_and_reuse() -> None:
    ix = RamStorage().create_index(SCHEMA)
    r = ix.reader()
    assert r.doc_count() == 0
    r.close()
    add_docs(ix, "alpha beta")
    r1 = ix.reader()
    assert r1.doc_count() == 1
    add_docs(ix, "gamma delta", start=1)
    r2 = ix.reader(reuse=r1)
    assert r2.doc_count() == 2
    r2.close()


def test_multi_segment_reader() -> None:
    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta")
    add_docs(ix, "gamma delta", start=1)
    assert len(ix._segments()) == 2
    with ix.searcher() as s:
        assert s.doc_count() == 2
        assert {
            h["id"]
            for h in s.search(query.Or([query.Term("body", "alpha"), query.Term("body", "gamma")]))
        } == {
            "0",
            "1",
        }


def test_delete_by_term_by_query_and_optimize() -> None:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    add_docs(ix, "alpha beta", "gamma delta", "epsilon zeta")
    add_docs(ix, "eta theta", start=3)
    ix.delete_by_term("id", "0")
    assert ix.doc_count() == 3
    assert ix.doc_count_all() == 4
    ix.delete_by_query(query.Term("body", "gamma"))
    assert ix.doc_count() == 2
    ix.optimize()
    assert ix.doc_count_all() == 2
    assert len(ix._segments()) == 1
    with ix.searcher() as s:
        assert sorted(h["id"] for h in s.search(query.Every(), limit=None)) == ["2", "3"]


def test_add_and_remove_field() -> None:
    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta")
    ix.add_field("tag", fields.ID(stored=True))
    assert "tag" in ix.schema
    ix.remove_field("tag")
    assert "tag" not in ix.schema
    assert ix.doc_count() == 1


def test_writer_kinds() -> None:
    ix = RamStorage().create_index(SCHEMA)
    from whoosh.writing import SegmentWriter

    w = ix.writer()
    assert isinstance(w, SegmentWriter)
    w.cancel()


# --------------------------------------------------------------- async API


def test_asearch_and_awriter() -> None:
    ix = RamStorage().create_index(SCHEMA)

    async def run() -> tuple[list[int], list[int], list[int]]:
        async with await ix.awriter() as w:
            w.add_document(id="1", body="alpha beta")
            w.add_document(id="2", body="gamma delta")
        r1 = await ix.asearch("alpha")
        r2 = await ix.asearch(query.Term("body", "gamma"))
        r3 = await ix.asearch("alpha OR gamma")
        return sorted(r1.docs()), sorted(r2.docs()), sorted(r3.docs())

    a, b, c = asyncio.run(run())
    with ix.reader() as r:
        ids = {n: r.stored_fields(n)["id"] for n in range(r.doc_count_all())}
    assert [ids[n] for n in a] == ["1"]
    assert [ids[n] for n in b] == ["2"]
    assert [ids[n] for n in c] == ["1", "2"]


def test_asearch_results_stored_fields_readable() -> None:
    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta")

    async def run() -> str:
        res = await ix.asearch("alpha")
        return res[0]["id"]

    assert asyncio.run(run()) == "0"


def test_asearch_limit_keyword() -> None:
    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta", "alpha gamma")

    async def run() -> int:
        return (await ix.asearch("alpha", limit=1)).scored_length()

    assert asyncio.run(run()) == 1


def test_awriter_cancels_on_error() -> None:
    ix = RamStorage().create_index(SCHEMA)

    async def run() -> None:
        async with await ix.awriter() as w:
            w.add_document(id="1", body="alpha beta")
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(run())
    assert ix.doc_count() == 0
    w = ix.writer()  # lock released by cancel
    w.cancel()


def test_asearch_string_without_text_field() -> None:
    ix = RamStorage().create_index(fields.Schema(id=fields.ID(stored=True)))

    async def run() -> Any:
        return await ix.asearch("anything")

    with pytest.raises(ValueError, match="no TEXT field"):
        asyncio.run(run())


# ---------------------------------------------------------- corrupted TOC


def test_truncated_toc_raises_corrupted() -> None:
    st = RamStorage()
    st.create_index(SCHEMA)
    overwrite(st, "_MAIN_0.toc", st.files["_MAIN_0.toc"][:30])
    with pytest.raises(IndexCorruptedError, match="corrupted or truncated"):
        FileIndex(st)


def test_toc_architecture_and_byte_order_errors() -> None:
    st = RamStorage()
    f = st.create_file("_MAIN_0.toc")
    f.write_varint(99)
    f.close()
    with pytest.raises(index.IndexError, match="different architecture"):
        FileIndex(st)
    st = RamStorage()
    f = st.create_file("_MAIN_0.toc")
    f.write_varint(_INT_SIZE)
    f.write_varint(_LONG_SIZE)
    f.write_varint(_FLOAT_SIZE)
    f.write_int(5)
    f.close()
    with pytest.raises(index.IndexError, match="byte order"):
        FileIndex(st)


def test_toc_empty_file_is_corrupted() -> None:
    st = RamStorage()
    overwrite(st, "_MAIN_0.toc", b"")
    with pytest.raises((IndexCorruptedError, struct.error, EOFError)):
        FileIndex(st)


def test_is_corrupted_and_reader_with_missing_segment() -> None:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    add_docs(ix, "alpha beta")
    assert ix.is_corrupted() is False
    for name in list(st.list()):
        if not name.endswith(".toc"):
            st.delete_file(name)
    assert ix.is_corrupted() is True
    with pytest.raises(IndexCorruptedError):
        ix.reader()


def _two_generation_storage() -> tuple[RamStorage, FileIndex]:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    add_docs(ix, "alpha beta")
    saved = st.files["_MAIN_1.toc"]
    add_docs(ix, "gamma delta", start=1)
    overwrite(st, "_MAIN_1.toc", saved)  # keep the older generation around
    overwrite(st, "_MAIN_2.toc", st.files["_MAIN_2.toc"][:30])
    return st, ix


def test_corrupted_latest_toc_without_recover_raises() -> None:
    st, ix = _two_generation_storage()
    assert ix.is_corrupted() is True
    with pytest.raises(IndexCorruptedError):
        ix.doc_count()


def test_recover_falls_back_to_older_generation(caplog: pytest.LogCaptureFixture) -> None:
    st, _ = _two_generation_storage()
    with caplog.at_level(logging.WARNING, logger="whoosh.index"):
        ix = FileIndex(st, recover=True)
    assert ix.doc_count() == 1  # generation 1 had a single document
    assert ix._recovered_from == 2
    assert any("recovered generation 1" in r.getMessage() for r in caplog.records)
    assert ix.is_corrupted() is False
    # the recovered TOC is presented under the latest generation number
    assert ix._read_toc().generation == 2


def test_recover_without_readable_older_generation_raises() -> None:
    st = RamStorage()
    st.create_index(SCHEMA)
    overwrite(st, "_MAIN_0.toc", st.files["_MAIN_0.toc"][:30])
    with pytest.raises(IndexCorruptedError, match="no older readable generation"):
        FileIndex(st, recover=True)


def test_recover_skips_unreadable_older_generation() -> None:
    st, _ = _two_generation_storage()
    overwrite(st, "_MAIN_1.toc", st.files["_MAIN_1.toc"][:30])
    with pytest.raises(IndexCorruptedError):
        FileIndex(st, recover=True)


# ------------------------------------------------------------ clean_files / TOC


def test_clean_files_keeps_current_generation_and_segments() -> None:
    st = RamStorage()
    ix = st.create_index(SCHEMA)
    add_docs(ix, "alpha beta")
    seg = ix._segments()[0]
    for name in ("_MAIN_0.toc", "MAIN_deadbeef.seg", ".hidden", "other.txt"):
        overwrite(st, name, b"x")
    index.clean_files(st, "MAIN", 1, ix._segments())
    names = set(st.list())
    assert "_MAIN_0.toc" not in names
    assert "MAIN_deadbeef.seg" not in names
    assert {"_MAIN_1.toc", ".hidden", "other.txt"} <= names
    assert any(n.startswith(seg.segment_id()) for n in names)


def test_clean_files_ignores_delete_errors() -> None:
    class Boom(RamStorage):
        def delete_file(self, name: str) -> None:
            raise OSError("locked")

    st = Boom()
    overwrite(st, "_MAIN_0.toc", b"x")
    index.clean_files(st, "MAIN", 5, [])
    assert st.file_exists("_MAIN_0.toc")


def test_toc_helpers() -> None:
    assert TOC._filename("MAIN", 3) == "_MAIN_3.toc"
    assert TOC._pattern("MAIN").match("_MAIN_12.toc").group(1) == "12"
    assert TOC._pattern("MAIN").match("_OTHER_1.toc") is None
    st = RamStorage()
    assert TOC._latest_generation(st, "MAIN") == -1
    for g in (0, 3, 2):
        overwrite(st, TOC._filename("MAIN", g), b"")
    overwrite(st, TOC._filename("OTHER", 9), b"")
    assert TOC._latest_generation(st, "MAIN") == 3
    m = TOC._segment_pattern("MAIN").match("MAIN_abc123.seg")
    assert m is not None
    assert m.group(1) == "MAIN_abc123"


def test_toc_create_read_write_roundtrip() -> None:
    st = RamStorage()
    TOC.create(st, SCHEMA, "MAIN")
    toc = TOC.read(st, "MAIN")
    assert toc.generation == 0
    assert toc.segments == []
    assert list(toc.schema.names()) == ["body", "id"]
    assert toc.version == index._CURRENT_TOC_VERSION
    toc.generation = 1
    toc.write(st, "MAIN")
    assert TOC.read(st, "MAIN").generation == 1
    assert TOC.read(st, "MAIN", gen=0).generation == 0
    with pytest.raises(EmptyIndexError):
        TOC.read(st, "ABSENT")


def test_toc_read_with_explicit_schema_skips_stored_schema() -> None:
    st = RamStorage()
    TOC.create(st, SCHEMA, "MAIN")
    other = fields.Schema(x=fields.ID)
    toc = TOC.read(st, "MAIN", schema=other)
    assert list(toc.schema.names()) == ["x"]


def test_toc_create_removes_old_files_with_prefix() -> None:
    st = RamStorage()
    overwrite(st, "_MAIN_7.toc", b"x")
    overwrite(st, "_OTHER_1.toc", b"x")
    TOC.create(st, SCHEMA, "MAIN")
    assert not st.file_exists("_MAIN_7.toc")
    assert st.file_exists("_OTHER_1.toc")
    assert st.file_exists("_MAIN_0.toc")


# --------------------------------------------------------------- Index base


class _BareIndex(Index):
    """Index subclass with only reader()/writer() provided."""

    def __init__(self, reader: Any) -> None:
        self._r = reader
        self.schema = SCHEMA
        self.writers: list[Any] = []

    def reader(self, reuse: Any = None) -> Any:
        return self._r

    def writer(self, **kwargs: Any) -> Any:
        w = _FakeWriter()
        self.writers.append(w)
        return w


class _FakeWriter:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def add_field(self, name: str, spec: Any) -> None:
        self.calls.append(("add_field", name, spec))

    def remove_field(self, name: str) -> None:
        self.calls.append(("remove_field", name))

    def delete_by_term(self, fieldname: str, text: str, searcher: Any = None) -> None:
        self.calls.append(("delete_by_term", fieldname, text))

    def delete_by_query(self, q: Any, searcher: Any = None) -> None:
        self.calls.append(("delete_by_query", q))

    def commit(self) -> None:
        self.calls.append(("commit",))


class _FakeReader:
    def __init__(self) -> None:
        self.closed = 0

    def doc_count_all(self) -> int:
        return 7

    def doc_count(self) -> int:
        return 5

    def field_length(self, name: str) -> int:
        return 11

    def max_field_length(self, name: str) -> int:
        return 4

    def close(self) -> None:
        self.closed += 1


def test_index_base_defaults() -> None:
    ix = Index()
    assert ix.close() is None
    assert ix.latest_generation() == -1
    assert ix.refresh() is ix
    assert ix.up_to_date() is True
    assert ix.last_modified() == -1
    assert ix.optimize() is None
    with pytest.raises(NotImplementedError):
        ix.is_empty()
    with pytest.raises(NotImplementedError):
        ix.reader()
    with pytest.raises(NotImplementedError):
        ix.writer()


def test_index_base_delegates_to_reader_and_closes_it() -> None:
    r = _FakeReader()
    ix = _BareIndex(r)
    assert ix.doc_count_all() == 7
    assert ix.doc_count() == 5
    assert ix.field_length("f") == 11
    assert ix.max_field_length("f") == 4
    assert r.closed == 4


def test_index_base_writer_helpers_commit() -> None:
    ix = _BareIndex(_FakeReader())
    ix.add_field("f", "spec")
    ix.remove_field("f")
    ix.delete_by_term("f", "t")
    q = query.Term("f", "t")
    ix.delete_by_query(q)
    assert [w.calls for w in ix.writers] == [
        [("add_field", "f", "spec"), ("commit",)],
        [("remove_field", "f"), ("commit",)],
        [("delete_by_term", "f", "t"), ("commit",)],
        [("delete_by_query", q), ("commit",)],
    ]


def test_asearch_routes_weighting_and_closes_searcher_on_gc() -> None:
    import gc

    from whoosh import scoring

    ix = RamStorage().create_index(SCHEMA)
    add_docs(ix, "alpha beta", "alpha gamma")
    weighting = scoring.TF_IDF()

    async def run() -> Any:
        return await ix.asearch("alpha", weighting=weighting, limit=1)

    results = asyncio.run(run())
    searcher = results.searcher
    assert searcher.weighting is weighting
    assert results.scored_length() == 1
    assert not searcher.is_closed
    del results
    gc.collect()
    assert searcher.is_closed
