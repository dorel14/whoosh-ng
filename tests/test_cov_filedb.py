"""Coverage tests for ``whoosh.filedb.filestore`` and ``whoosh.filedb.compound``."""

from __future__ import annotations

import gc
import io
import os
import time
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh.filedb import filestore
from whoosh.filedb.compound import CompoundStorage, CompoundWriter, SubFile, memoryview_
from whoosh.filedb.filestore import (
    FileStorage,
    OverlayStorage,
    RamStorage,
    ReadOnlyError,
    Storage,
    StorageError,
    copy_storage,
    copy_to_ram,
)
from whoosh.index import EmptyIndexError, FileIndex

SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT)


def write(st: Storage, name: str, data: bytes) -> None:
    f = st.create_file(name)
    f.write(data)
    f.close()


def read(st: Storage, name: str) -> bytes:
    f = st.open_file(name)
    try:
        return f.read()
    finally:
        f.close()


# --------------------------------------------------------------- Storage base


def test_storage_abstract_methods() -> None:
    s = Storage()
    for call in (
        lambda: s.create_file("x"),
        lambda: s.open_file("x"),
        s.list,
        lambda: s.file_exists("x"),
        lambda: s.file_modified("x"),
        lambda: s.file_length("x"),
        lambda: s.delete_file("x"),
        lambda: s.rename_file("x", "y"),
        lambda: s.lock("x"),
        s.temp_storage,
    ):
        with pytest.raises(NotImplementedError):
            call()
    assert s.create() is s
    assert s.destroy() is None
    assert s.close() is None
    assert s.optimize() is None
    assert Storage.readonly is False
    assert Storage.supports_mmap is False


def test_storage_readonly_create_index() -> None:
    st = RamStorage()
    st.readonly = True
    with pytest.raises(ReadOnlyError):
        st.create_index(SCHEMA)
    assert issubclass(ReadOnlyError, StorageError)


def test_storage_context_manager_and_iter(tmp_path: Path) -> None:
    folder = tmp_path / "ctx"
    with FileStorage(str(folder)) as st:
        assert folder.is_dir()
        write(st, "a", b"1")
        assert list(st) == ["a"]


def test_storage_index_exists_and_open_index() -> None:
    st = RamStorage()
    assert st.index_exists() is False
    assert st.index_exists("OTHER") is False
    with pytest.raises(EmptyIndexError):
        st.open_index()
    ix = st.create_index(SCHEMA)
    assert isinstance(ix, FileIndex)
    assert st.index_exists() is True
    assert st.index_exists("OTHER") is False
    ix2 = st.create_index(SCHEMA, indexname="OTHER")
    assert st.index_exists("OTHER") is True
    assert st.open_index("OTHER").indexname == "OTHER"
    ix.close()
    ix2.close()


def test_storage_create_index_custom_class() -> None:
    created: list[tuple[Any, ...]] = []

    class MyIndex:
        @classmethod
        def create(cls, storage: Any, schema: Any, indexname: str) -> str:
            created.append((storage, schema, indexname))
            return "made"

        def __init__(self, storage: Any, schema: Any = None, indexname: str = "") -> None:
            self.args = (storage, schema, indexname)

    st = RamStorage()
    assert st.create_index(SCHEMA, "N", indexclass=MyIndex) == "made"
    assert created == [(st, SCHEMA, "N")]
    opened = st.open_index("N", schema=SCHEMA, indexclass=MyIndex)
    assert opened.args == (st, SCHEMA, "N")


# ------------------------------------------------------------- RamStorage


def test_ram_storage_roundtrip() -> None:
    st = RamStorage()
    assert st.list() == []
    write(st, "a.txt", b"hello")
    write(st, "b.txt", b"xy")
    assert sorted(st.list()) == ["a.txt", "b.txt"]
    assert st.file_exists("a.txt")
    assert not st.file_exists("nope")
    assert st.file_length("a.txt") == 5
    assert st.total_size() == 7
    assert st.file_modified("a.txt") == -1
    assert read(st, "a.txt") == b"hello"


def test_ram_storage_missing_file_errors() -> None:
    st = RamStorage()
    for call in (
        lambda: st.file_length("x"),
        lambda: st.delete_file("x"),
        lambda: st.rename_file("x", "y"),
        lambda: st.open_file("x"),
    ):
        with pytest.raises(NameError):
            call()


def test_ram_storage_delete_and_rename() -> None:
    st = RamStorage()
    write(st, "a", b"1")
    write(st, "b", b"2")
    st.rename_file("a", "c")
    assert sorted(st.list()) == ["b", "c"]
    assert read(st, "c") == b"1"
    with pytest.raises(NameError):
        st.rename_file("c", "b", safe=True)
    st.rename_file("c", "b")  # overwrite allowed without safe
    assert read(st, "b") == b"1"
    st.delete_file("b")
    assert st.list() == []


def test_ram_storage_clean_destroy_lock_temp() -> None:
    st = RamStorage()
    write(st, "a", b"1")
    assert st.lock("L") is st.lock("L")
    assert st.lock("L") is not st.lock("M")
    lock = st.lock("L")
    assert lock.acquire(False) is True
    lock.release()
    t = st.temp_storage()
    assert isinstance(t, RamStorage)
    assert t is not st
    st.clean()
    assert st.list() == []
    write(st, "b", b"1")
    st.destroy()
    assert not hasattr(st, "files")


def test_ram_open_file_kwargs_and_file_not_visible_until_close() -> None:
    st = RamStorage()
    f = st.create_file("a")
    f.write(b"abc")
    assert not st.file_exists("a")
    f.close()
    assert st.file_exists("a")
    closed: list[Any] = []
    g = st.open_file("a", onclose=closed.append)
    assert g.read() == b"abc"
    g.close()
    assert len(closed) == 1


def test_copy_storage_and_copy_to_ram(tmp_path: Path) -> None:
    src = FileStorage(str(tmp_path / "src")).create()
    write(src, "one", b"1111")
    write(src, "two", b"22")
    ram = copy_to_ram(src)
    assert isinstance(ram, RamStorage)
    assert sorted(ram.list()) == ["one", "two"]
    assert read(ram, "one") == b"1111"
    dest = FileStorage(str(tmp_path / "dest")).create()
    copy_storage(ram, dest)
    assert read(dest, "two") == b"22"


def test_memoryview_helper() -> None:
    assert bytes(filestore.memoryview_(b"abcdef")) == b"abcdef"
    assert bytes(filestore.memoryview_(b"abcdef", 2, 3)) == b"cde"
    assert bytes(memoryview_(b"abcdef", 1, 2)) == b"bc"
    assert bytes(memoryview_(b"abcdef")) == b"abcdef"


# ------------------------------------------------------------- FileStorage


def test_file_storage_create_and_repr(tmp_path: Path) -> None:
    folder = tmp_path / "a" / "b"
    st = FileStorage(str(folder))
    assert repr(st) == f"FileStorage({str(folder)!r})"
    assert st.create() is st
    assert folder.is_dir()
    assert st.create() is st  # idempotent


def test_file_storage_create_on_file_path_raises(tmp_path: Path) -> None:
    p = tmp_path / "plain"
    p.write_bytes(b"")
    with pytest.raises(OSError, match="not a directory"):
        FileStorage(str(p)).create()


def test_file_storage_file_ops(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path / "s")).create()
    assert st.list() == []
    write(st, "a", b"hello")
    assert st.list() == ["a"]
    assert st.file_exists("a")
    assert st.file_length("a") == 5
    assert abs(st.file_modified("a") - time.time()) < 60
    assert read(st, "a") == b"hello"
    st.rename_file("a", "b")
    assert not st.file_exists("a")
    assert st.file_exists("b")
    write(st, "c", b"c")
    with pytest.raises(NameError):
        st.rename_file("b", "c", safe=True)
    st.rename_file("b", "c")
    assert read(st, "c") == b"hello"
    st.delete_file("c")
    assert st.list() == []
    with pytest.raises(OSError, match=r"\[(Errno|WinError)"):
        st.delete_file("c")


def test_file_storage_list_missing_dir(tmp_path: Path) -> None:
    assert FileStorage(str(tmp_path / "missing")).list() == []


def test_file_storage_create_file_excl(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    f = st.create_file("x", excl=True)
    f.write(b"1")
    f.close()
    with pytest.raises(FileExistsError):
        st.create_file("x", excl=True)
    f = st.create_file("x", mode="wb")  # truncate allowed without excl
    f.close()
    assert st.file_length("x") == 0


def test_file_storage_readonly(tmp_path: Path) -> None:
    rw = FileStorage(str(tmp_path)).create()
    write(rw, "a", b"1")
    ro = FileStorage(str(tmp_path), readonly=True)
    assert read(ro, "a") == b"1"
    with pytest.raises(ReadOnlyError):
        ro.create_file("b")
    with pytest.raises(ReadOnlyError):
        ro.delete_file("a")
    with pytest.raises(ReadOnlyError):
        ro.rename_file("a", "b")
    with pytest.raises(ReadOnlyError):
        ro.clean()
    with pytest.raises(ReadOnlyError):
        ro.destroy()
    with pytest.raises(ReadOnlyError):
        ro.create_index(SCHEMA)
    assert rw.list() == ["a"]


def test_file_storage_clean_and_destroy(tmp_path: Path) -> None:
    folder = tmp_path / "d"
    st = FileStorage(str(folder)).create()
    write(st, "a", b"1")
    write(st, "b", b"2")
    st.clean()
    assert st.list() == []
    write(st, "a", b"1")
    st.destroy()
    assert not folder.exists()
    st.destroy()  # already gone: no error


def test_file_storage_clean_ignore_errors(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    (tmp_path / "subdir").mkdir()  # os.remove fails on a directory
    write(st, "a", b"1")
    with pytest.raises(OSError, match=r"\[(Errno|WinError)"):
        st.clean()
    st.clean(ignore=True)
    assert not st.file_exists("a")


def test_file_storage_lock(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    lock = st.lock("LOCKFILE")
    other = st.lock("LOCKFILE")
    assert lock.acquire() is True
    try:
        assert other.acquire() is False
    finally:
        lock.release()
    assert other.acquire() is True
    other.release()
    del lock, other
    gc.collect()


def test_file_storage_temp_storage(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    t = st.temp_storage()
    assert isinstance(t, FileStorage)
    assert os.path.isdir(t.folder)
    assert t.folder.endswith(".tmp")
    named = st.temp_storage("mytmp")
    assert os.path.basename(named.folder) == "mytmp"
    write(named, "z", b"1")
    named.destroy()
    t.destroy()
    assert not os.path.exists(named.folder)


def test_file_storage_open_file_kwargs(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    write(st, "a", b"hello")
    closed: list[Any] = []
    f = st.open_file("a", onclose=closed.append)
    f.close()
    assert len(closed) == 1


def test_file_storage_create_index_roundtrip(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    ix = st.create_index(SCHEMA)
    w = ix.writer()
    w.add_document(id="1", body="hello world")
    w.commit()
    assert st.index_exists()
    ix.close()
    again = st.open_index()
    assert again.doc_count() == 1
    again.close()


# ---------------------------------------------------------- OverlayStorage


def test_overlay_storage_reads_and_writes() -> None:
    a = RamStorage()
    b = RamStorage()
    write(a, "only_a", b"A")
    write(a, "both", b"from_a")
    write(b, "both", b"from_b")
    write(b, "only_b", b"B")
    o = OverlayStorage(a, b)
    assert sorted(o.list()) == ["both", "only_a", "only_b"]
    assert read(o, "both") == b"from_a"
    assert read(o, "only_b") == b"B"
    assert o.file_exists("only_a")
    assert o.file_exists("only_b")
    assert not o.file_exists("zz")
    assert o.file_length("both") == 6
    assert o.file_length("only_b") == 1
    assert o.file_modified("both") == -1
    assert o.file_modified("only_b") == -1
    write(o, "new", b"N")  # writes go to b
    assert b.file_exists("new")
    assert not a.file_exists("new")
    o.delete_file("new")
    assert not b.file_exists("new")
    assert o.lock("l") is b.lock("l")
    assert isinstance(o.temp_storage(), RamStorage)
    with pytest.raises(NotImplementedError):
        o.rename_file("a", "b")
    assert o.optimize() is None
    o.close()


@pytest.mark.xfail(
    strict=True, reason="OverlayStorage.create_index/open_index discard the index they build"
)
def test_overlay_storage_create_index_returns_index() -> None:
    o = OverlayStorage(RamStorage(), RamStorage())
    ix = o.create_index(SCHEMA)
    assert ix is not None


# -------------------------------------------------------- CompoundStorage


def make_compound(st: Storage, names: dict[str, bytes], cname: str = "all.cmp") -> None:
    for n, data in names.items():
        write(st, n, data)
    f = st.create_file(cname)
    CompoundStorage.assemble(f, st, list(names))


FILES = {"a.x": b"hello", "b.y": b"world!!" * 50}


@pytest.mark.parametrize("use_mmap", [True, False])
def test_compound_storage_on_disk(tmp_path: Path, use_mmap: bool) -> None:
    st = FileStorage(str(tmp_path)).create()
    make_compound(st, FILES)
    cs = CompoundStorage(st.open_file("all.cmp"), use_mmap=use_mmap)
    try:
        assert cs.readonly is True
        assert sorted(cs.list()) == ["a.x", "b.y"]
        assert cs.file_exists("a.x")
        assert not cs.file_exists("zz")
        assert cs.file_length("a.x") == 5
        assert cs.file_length("b.y") == len(FILES["b.y"])
        assert cs.file_modified("a.x") == pytest.approx(st.file_modified("a.x"), abs=5)
        for name, data in FILES.items():
            f = cs.open_file(name)
            assert f.read(len(data)) == data
            f.close()
        assert cs.range("a.x")[1] == 5
        assert cs.lock("x") is cs.lock("x")
        assert cs.lock("x") is not cs.lock("y")
        with pytest.raises(NameError):
            cs.open_file("missing")
        with pytest.raises(NameError):
            cs.range("missing")
        with pytest.raises(KeyError):
            cs.file_length("missing")
    finally:
        cs.close()
    gc.collect()
    assert cs.is_closed
    with pytest.raises(Exception, match="Already closed"):
        cs.close()
    with pytest.raises(StorageError):
        cs.open_file("a.x")


def test_compound_storage_mmap_flag(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    make_compound(st, FILES)
    cs = CompoundStorage(st.open_file("all.cmp"), use_mmap=True)
    assert cs._source is not None
    assert cs._file is None
    cs.close()
    cs2 = CompoundStorage(st.open_file("all.cmp"), use_mmap=False)
    assert cs2._source is None
    assert cs2._file is not None
    cs2.close()
    gc.collect()


def test_compound_storage_in_ram() -> None:
    st = RamStorage()
    make_compound(st, FILES)
    cs = CompoundStorage(st.open_file("all.cmp"))
    assert sorted(cs.list()) == ["a.x", "b.y"]
    f = cs.open_file("a.x")
    assert f.read(5) == b"hello"
    f.close()
    cs.close()


def test_compound_storage_subfile_fallback_without_subset() -> None:
    """A file object with neither mmap nor ``subset`` gets wrapped in SubFile."""
    st = RamStorage()
    make_compound(st, FILES)
    raw = io.BytesIO(st.files["all.cmp"])

    class Plain:
        """Minimal file offering the StructFile read helpers but no subset()."""

        def __init__(self) -> None:
            from whoosh.filedb.structfile import StructFile

            self._sf = StructFile(raw)

        def __getattr__(self, name: str) -> Any:
            if name in ("subset", "fileno"):
                raise AttributeError(name)
            return getattr(self._sf, name)

    cs = CompoundStorage(Plain(), use_mmap=False)
    f = cs.open_file("b.y")
    assert f.read(len(FILES["b.y"])) == FILES["b.y"]
    f = cs.open_file("a.x")
    assert f.read(5) == b"hello"


def test_compound_assemble_rejects_toc_and_seg() -> None:
    st = RamStorage()
    write(st, "x.toc", b"1")
    with pytest.raises(Exception, match="x.toc"):
        CompoundStorage.assemble(st.create_file("o"), st, ["x.toc"])
    with pytest.raises(AssertionError):
        CompoundStorage.assemble(st.create_file("o2"), st, [])


def test_compound_assemble_with_basepos(tmp_path: Path) -> None:
    st = FileStorage(str(tmp_path)).create()
    write(st, "a", b"alpha")
    f = st.create_file("o")
    f.write(b"PREFIX")
    CompoundStorage.assemble(f, st, ["a"])
    raw = st.open_file("o")
    cs = CompoundStorage(raw, use_mmap=False, basepos=6)
    g = cs.open_file("a")
    assert g.read(5) == b"alpha"
    g.close()
    cs.close()


# ---------------------------------------------------------------- SubFile


def test_subfile_read_seek_tell_readline() -> None:
    sf = SubFile(io.BytesIO(b"0123456789"), 2, 5, name="n")
    assert sf.name == "n"
    assert sf.read(3) == b"234"
    assert sf.tell() == 3
    assert sf.read() == b"56"
    assert sf.read() == b""
    assert sf.read(10) == b""
    sf.seek(1)
    assert sf.read(2) == b"34"
    sf.seek(1, 1)
    assert sf.tell() == 4
    sf.seek(1)
    assert sf.readline() == b"3456"
    with pytest.raises(ValueError):  # noqa: PT011
        sf.seek(0, 9)
    sf.close()
    assert sf.closed


def test_subfile_readline_stops_at_newline_and_limit() -> None:
    sf = SubFile(io.BytesIO(b"xxab\ncdefgh"), 2, 6)
    assert sf.readline() == b"ab\n"
    assert sf.readline() == b"cde"
    assert sf.tell() == 6


def test_subfile_negative_remaining_returns_empty() -> None:
    sf = SubFile(io.BytesIO(b"0123456789"), 0, 3)
    sf.seek(5)
    assert sf.read(2) == b""
    assert sf.read() == b""


@pytest.mark.xfail(
    strict=True, reason="SubFile.seek(whence=2) computes length - where instead of length + where"
)
def test_subfile_seek_from_end() -> None:
    sf = SubFile(io.BytesIO(b"0123456789"), 2, 5)
    sf.seek(-1, 2)
    assert sf.tell() == 4


@pytest.mark.xfail(strict=True, reason="SubFile.subset asserts bounds with inverted comparisons")
def test_subfile_subset() -> None:
    sf = SubFile(io.BytesIO(b"0123456789"), 2, 6)
    sub = sf.subset(1, 3)
    assert sub.read() == b"345"


@pytest.mark.xfail(
    strict=True, reason="CompoundStorage.__repr__ reads the non-existent attribute _name"
)
def test_compound_storage_repr() -> None:
    st = RamStorage()
    make_compound(st, FILES)
    cs = CompoundStorage(st.open_file("all.cmp"))
    try:
        assert "CompoundStorage" in repr(cs)
    finally:
        cs.close()


# ----------------------------------------------------------- CompoundWriter


def test_compound_writer_save_as_compound() -> None:
    tmp = RamStorage()
    cw = CompoundWriter(tmp, buffersize=16)
    big = cw.create_file("big")
    big.write(b"x" * 40)
    big.write(b"yy")
    small = cw.create_file("small")
    small.write(b"short")
    out = RamStorage()
    f = out.create_file("c.cmp")
    cw.save_as_compound(f)
    cs = CompoundStorage(out.open_file("c.cmp"))
    try:
        assert sorted(cs.list()) == ["big", "small"]
        g = cs.open_file("big")
        assert g.read(100) == b"x" * 40 + b"yy"
        g.close()
        g = cs.open_file("small")
        assert g.read(100) == b"short"
        g.close()
    finally:
        cs.close()
    assert tmp.list() == []  # temp file removed


def test_compound_writer_save_as_files() -> None:
    tmp = RamStorage()
    cw = CompoundWriter(tmp)
    cw.create_file("a").write(b"1234")
    cw.create_file("b").write(b"")
    out = RamStorage()
    cw.save_as_files(out, lambda n: f"seg.{n}")
    assert sorted(out.list()) == ["seg.a", "seg.b"]
    assert read(out, "seg.a") == b"1234"
    assert read(out, "seg.b") == b""


def test_compound_writer_substream_tell() -> None:
    tmp = RamStorage()
    cw = CompoundWriter(tmp, buffersize=8)
    f = cw.create_file("a")
    f.write(b"abc")
    assert f.file.tell() == 3
    f.write(b"defghij")  # crosses the buffer size -> flushed block
    assert f.file.tell() == 10
