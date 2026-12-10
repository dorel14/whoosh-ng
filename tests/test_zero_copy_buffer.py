"""BufferFile over a memoryview reads in place instead of copying the buffer.

``_ViewReader`` must behave like ``BytesIO`` for every call StructFile makes.
"""

from __future__ import annotations

import pickle
from array import array
from io import BytesIO

import pytest

from whoosh import fields
from whoosh.filedb.structfile import BufferFile, _ViewReader

DATA = (
    pickle.dumps({"a": [1, 2, 3]}, protocol=0) + b"line one\nline two\n\nlast" + bytes(range(256))
)


def _pair():
    return BytesIO(DATA), _ViewReader(memoryview(DATA))


def test_read_seek_tell_match_bytesio() -> None:
    ref, view = _pair()
    for op in [
        ("read", 5),
        ("read", 0),
        ("tell",),
        ("seek", 10),
        ("read", 3),
        ("seek", -4, 2),
        ("read", -1),
        ("read", 10),
        ("seek", 3, 0),
        ("seek", 2, 1),
        ("read", None),
        ("seek", len(DATA) + 5),
        ("read", 4),
        ("tell",),
    ]:
        name, *args = op
        assert getattr(view, name)(*args) == getattr(ref, name)(*args), op


def test_readline_and_iteration_match_bytesio() -> None:
    ref, view = _pair()
    assert [view.readline() for _ in range(3)] == [ref.readline() for _ in range(3)]
    assert view.readline(4) == ref.readline(4)
    assert list(view) == list(ref)
    assert view.readline() == ref.readline() == b""


def test_readinto_pickle_and_array() -> None:
    ref, view = _pair()
    assert pickle.load(view) == pickle.load(ref)
    a, b = bytearray(7), bytearray(7)
    assert view.readinto(a) == ref.readinto(b)
    assert a == b
    arr_view, arr_ref = array("B"), array("B")
    arr_view.fromfile(view, 20)
    arr_ref.fromfile(ref, 20)
    assert arr_view == arr_ref


def test_invalid_seek_and_write() -> None:
    view = _ViewReader(memoryview(DATA))
    with pytest.raises(ValueError, match="negative seek"):
        view.seek(-1)
    with pytest.raises(ValueError, match="invalid whence"):
        view.seek(0, 3)
    with pytest.raises(OSError, match="read-only"):
        view.write(b"x")


def test_buffer_file_uses_view_for_memoryview_only() -> None:
    mv_file = BufferFile(memoryview(DATA))
    assert isinstance(mv_file.file, _ViewReader)
    assert mv_file.get(0, 4) == DATA[:4]
    mv_file.close()
    assert isinstance(BufferFile(DATA).file, BytesIO)


def test_compound_segment_reads_without_copy(tmp_path) -> None:
    from whoosh import index
    from whoosh.query import Term

    schema = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))
    ix = index.create_in(str(tmp_path), schema)
    with ix.writer() as w:
        for i in range(50):
            w.add_document(id=str(i), body=f"alpha w{i % 7} beta")
    assert ix._segments()[0].is_compound()
    seen = []
    orig = BufferFile.__init__

    def spy(self, buf, *args, **kwargs):
        orig(self, buf, *args, **kwargs)
        seen.append(type(self.file))

    BufferFile.__init__ = spy
    try:
        with ix.searcher() as s:
            hits = s.search(Term("body", "w3"), limit=None)
            assert sorted(int(h["id"]) for h in hits) == [i for i in range(50) if i % 7 == 3]
    finally:
        BufferFile.__init__ = orig
    assert seen
    assert set(seen) == {_ViewReader}


def test_past_end_and_readinto_edges_match_bytesio() -> None:
    ref, view = _pair()
    for f in (ref, view):
        f.seek(len(DATA) + 10)
    assert view.read(3) == ref.read(3) == b""
    assert view.tell() == ref.tell()
    a, b = bytearray(4), bytearray(4)
    assert view.readinto(a) == ref.readinto(b) == 0
    for f in (ref, view):
        f.seek(len(DATA) - 2)
    assert view.readinto(a) == ref.readinto(b) == 2
    assert a == b
    assert view.tell() == ref.tell()
    view.close()
    view.close()  # idempotent
