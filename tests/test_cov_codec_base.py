"""Coverage tests for ``whoosh.codec.base`` (abstract codec classes, Segment helpers)."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh import columns, fields
from whoosh.codec import base
from whoosh.filedb.filestore import RamStorage
from whoosh.index import IndexCorruptedError
from whoosh.system import emptybytes

# ------------------------------------------------------------------ Codec


def test_codec_abstract_methods_raise() -> None:
    c = base.Codec()
    st = RamStorage()
    for call in (
        lambda: c.per_document_writer(st, None),
        lambda: c.field_writer(st, None),
        lambda: c.postings_writer(None),
        lambda: c.postings_reader(None, None, None),
        lambda: c.terms_reader(st, None),
        lambda: c.per_document_reader(st, None),
        lambda: c.new_segment(st, "x"),
    ):
        with pytest.raises(NotImplementedError):
            call()
    assert base.Codec.length_stats is True


def test_codec_default_automata() -> None:
    assert isinstance(base.Codec().automata(RamStorage(), None), base.Automata)


class _RecordingCodec(base.Codec):
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def _rec(self, name: str, *a: Any, **kw: Any) -> str:
        self.calls.append((name, a, kw))
        return name

    def per_document_writer(self, storage: Any, segment: Any) -> Any:
        return self._rec("pdw", storage, segment)

    def field_writer(self, storage: Any, segment: Any) -> Any:
        return self._rec("fw", storage, segment)

    def postings_writer(self, dbfile: Any, byteids: bool = False) -> Any:
        return self._rec("pw", dbfile, byteids=byteids)

    def postings_reader(
        self, dbfile: Any, terminfo: Any, format_: Any, term: Any = None, scorer: Any = None
    ) -> Any:
        return self._rec("pr", dbfile, terminfo, format_, term=term, scorer=scorer)

    def automata(self, storage: Any, segment: Any) -> Any:
        return self._rec("au", storage, segment)

    def terms_reader(self, storage: Any, segment: Any) -> Any:
        return self._rec("tr", storage, segment)

    def per_document_reader(self, storage: Any, segment: Any) -> Any:
        return self._rec("pdr", storage, segment)

    def new_segment(self, storage: Any, indexname: str) -> Any:
        return self._rec("ns", storage, indexname)


def test_wrapping_codec_delegates() -> None:
    child = _RecordingCodec()
    w = base.WrappingCodec(child)
    assert w.per_document_writer("st", "seg") == "pdw"
    assert w.field_writer("st", "seg") == "fw"
    assert w.postings_writer("f", byteids=True) == "pw"
    assert w.postings_reader("f", "ti", "fmt", term=("a", b"b"), scorer="sc") == "pr"
    assert w.automata("st", "seg") == "au"
    assert w.terms_reader("st", "seg") == "tr"
    assert w.per_document_reader("st", "seg") == "pdr"
    assert w.new_segment("st", "name") == "ns"
    names = [c[0] for c in child.calls]
    assert names == ["pdw", "fw", "pw", "pr", "au", "tr", "pdr", "ns"]
    assert child.calls[2][2] == {"byteids": True}
    assert child.calls[3][2] == {"term": ("a", b"b"), "scorer": "sc"}


# ------------------------------------------------------- PerDocumentWriter


class _Matcher:
    def __init__(self, items: list[tuple[bytes, float, bytes]]) -> None:
        self._items = items
        self._i = 0

    def is_active(self) -> bool:
        return self._i < len(self._items)

    def id(self) -> bytes:
        return self._items[self._i][0]

    def weight(self) -> float:
        return self._items[self._i][1]

    def value(self) -> bytes:
        return self._items[self._i][2]

    def next(self) -> None:
        self._i += 1


def test_per_document_writer_defaults_and_vector_matcher() -> None:
    class W(base.PerDocumentWriter):
        def __init__(self) -> None:
            self.got: list[Any] = []

        def add_vector_items(self, fieldname: str, fieldobj: Any, items: Any) -> None:
            self.got.append((fieldname, fieldobj, list(items)))

    w = W()
    items = [(b"a", 1.0, b"x"), (b"b", 2.0, b"y")]
    w.add_vector_matcher("f", "fobj", _Matcher(items))
    assert w.got == [("f", "fobj", items)]
    assert w.finish_doc() is None
    assert w.close() is None


def test_per_document_writer_abstract() -> None:
    w = base.PerDocumentWriter()
    with pytest.raises(NotImplementedError):
        w.start_doc(0)
    with pytest.raises(NotImplementedError):
        w.add_field("f", None, "v", 1)
    with pytest.raises(NotImplementedError, match="columns"):
        w.add_column_value("f", None, 1)
    with pytest.raises(NotImplementedError):
        w.add_vector_items("f", None, [])


# ------------------------------------------------------------- FieldWriter


class _Lengths:
    def doc_field_length(self, docnum: int, fieldname: str) -> int:
        return docnum * 10


class _RecWriter(base.FieldWriter):
    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []

    def start_field(self, fieldname: str, fieldobj: Any) -> None:
        self.events.append(("sf", fieldname))

    def start_term(self, text: bytes) -> None:
        self.events.append(("st", text))

    def add(self, docnum: int, weight: float, vbytes: bytes, length: int) -> None:
        self.events.append(("add", docnum, weight, vbytes, length))

    def finish_term(self) -> None:
        self.events.append(("ft",))

    def finish_field(self) -> None:
        self.events.append(("ff",))


SCHEMA = fields.Schema(a=fields.TEXT, b=fields.TEXT)


def test_field_writer_add_postings_sequence() -> None:
    w = _RecWriter()
    items = [
        ("a", b"x", 0, 1.0, b"v0"),
        ("a", b"x", 2, 2.0, None),
        ("a", b"y", 1, 1.0, b"v1"),
        ("b", b"z", 3, 3.0, b"v3"),
    ]
    w.add_postings(SCHEMA, _Lengths(), items)
    assert w.events == [
        ("sf", "a"),
        ("st", b"x"),
        ("add", 0, 1.0, b"v0", 0),
        ("add", 2, 2.0, emptybytes, 20),
        ("ft",),
        ("st", b"y"),
        ("add", 1, 1.0, b"v1", 10),
        ("ft",),
        ("ff",),
        ("sf", "b"),
        ("st", b"z"),
        ("add", 3, 3.0, b"v3", 30),
        ("ft",),
        ("ff",),
    ]


def test_field_writer_no_lengths_gives_zero_length() -> None:
    w = _RecWriter()
    w.add_postings(SCHEMA, None, [("a", b"x", 5, 1.0, b"")])
    assert ("add", 5, 1.0, b"", 0) in w.events


def test_field_writer_docnum_minus_one_only_starts_field() -> None:
    w = _RecWriter()
    w.add_postings(SCHEMA, None, [("a", b"", -1, 0, b"")])
    assert w.events == [("sf", "a"), ("ff",)]


def test_field_writer_empty_input() -> None:
    w = _RecWriter()
    w.add_postings(SCHEMA, None, [])
    assert w.events == []


def test_field_writer_out_of_order() -> None:
    w = _RecWriter()
    with pytest.raises(base.OutOfOrderError):
        w.add_postings(SCHEMA, None, [("b", b"x", 0, 1, b""), ("a", b"x", 1, 1, b"")])
    w = _RecWriter()
    with pytest.raises(base.OutOfOrderError):
        w.add_postings(SCHEMA, None, [("a", b"y", 0, 1, b""), ("a", b"x", 1, 1, b"")])


def test_field_writer_abstract_and_defaults() -> None:
    w = base.FieldWriter()
    with pytest.raises(NotImplementedError):
        w.start_field("a", None)
    with pytest.raises(NotImplementedError):
        w.start_term(b"x")
    with pytest.raises(NotImplementedError):
        w.add(0, 1.0, b"", 1)
    with pytest.raises(NotImplementedError):
        w.add_spell_word("a", "x")
    with pytest.raises(NotImplementedError):
        w.finish_term()
    assert w.finish_field() is None
    assert w.close() is None


# --------------------------------------------- Postings/cursor/terms reader


def test_postings_writer_defaults() -> None:
    p = base.PostingsWriter()
    assert p.finish_postings() is None
    for call in (
        lambda: p.start_postings(None, None),
        lambda: p.add_posting(1, 1.0, b""),
        lambda: p.written(),
    ):
        with pytest.raises(NotImplementedError):
            call()


def test_field_cursor_abstract() -> None:
    c = base.FieldCursor()
    for call in (c.first, lambda: c.find("x"), c.next, c.term):
        with pytest.raises(NotImplementedError):
            call()


def test_terms_reader_abstract_and_derived() -> None:
    t = base.TermsReader()
    for call in (
        lambda: "x" in t,
        lambda: t.cursor("f", None),
        t.terms,
        lambda: t.terms_from("f", b""),
        t.items,
        lambda: t.items_from("f", b""),
        lambda: t.term_info("f", b"x"),
        lambda: t.matcher("f", b"x", None),
        t.indexed_field_names,
    ):
        with pytest.raises(NotImplementedError):
            call()
    assert t.close() is None

    class Info:
        def weight(self) -> float:
            return 7.5

        def doc_frequency(self) -> int:
            return 3

    class T(base.TermsReader):
        def term_info(self, fieldname: str, text: bytes) -> Info:
            return Info()

    assert T().frequency("f", b"x") == 7.5
    assert T().doc_frequency("f", b"x") == 3


def test_empty_cursor() -> None:
    c = base.EmptyCursor()
    assert c.first() is None
    assert c.find("x") is None
    assert c.next() is None
    assert c.text() is None
    assert c.term_info() is None
    assert c.is_valid() is False


# ---------------------------------------------------------------- Automata


class _ListCursor:
    """Cursor over a sorted list of terms supporting ``find`` and ``text``."""

    def __init__(self, terms: list[str]) -> None:
        self._terms = terms
        self._i = 0

    def text(self) -> str | None:
        return self._terms[self._i] if self._i < len(self._terms) else None

    def find(self, key: str) -> None:
        self._i = 0
        while self._i < len(self._terms) and self._terms[self._i] < key:
            self._i += 1


def test_automata_terms_within_matches_edit_distance() -> None:
    terms = sorted(["cat", "bat", "cart", "dog", "ca", "cats", "xat", "hat", "at", "catalog"])

    def lev(a: str, b: str) -> int:
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return cur[-1]

    for maxdist in (0, 1, 2):
        got = list(base.Automata().terms_within(_ListCursor(terms), "cat", maxdist))
        assert got == [t for t in terms if lev("cat", t) <= maxdist]


def test_automata_find_matches_empty_cursor() -> None:
    dfa = base.Automata.levenshtein_dfa("abc", 1)
    assert list(base.Automata.find_matches(dfa, _ListCursor([]))) == []


def test_automata_find_matches_stops_after_last_term() -> None:
    dfa = base.Automata.levenshtein_dfa("b", 0)
    assert list(base.Automata.find_matches(dfa, _ListCursor(["a", "b"]))) == ["b"]


def test_automata_levenshtein_prefix() -> None:
    dfa = base.Automata.levenshtein_dfa("abcd", 1, prefix=2)
    assert dfa.accept("abcd")
    assert dfa.accept("abxd")
    assert not dfa.accept("xbcd")


# --------------------------------------------------------- PerDocumentReader


class _PDR(base.PerDocumentReader):
    def __init__(
        self, count: int, deleted: set[int] | None = None, cols: set[str] | None = None
    ) -> None:
        self._count = count
        self._deleted = deleted or set()
        self._cols = cols or set()
        self.closed = False

    def doc_count(self) -> int:
        return self._count - len(self._deleted)

    def doc_count_all(self) -> int:
        return self._count

    def has_deletions(self) -> bool:
        return bool(self._deleted)

    def is_deleted(self, docnum: int) -> bool:
        return docnum in self._deleted

    def deleted_docs(self) -> set[int]:
        return self._deleted

    def has_column(self, fieldname: str) -> bool:
        return fieldname in self._cols

    def column_reader(self, fieldname: str, column: Any) -> Any:
        return columns.EmptyColumnReader(7, self._count)

    def doc_field_length(self, docnum: int, fieldname: str, default: int = 0) -> int:
        return docnum + 100 if docnum < self._count else default

    def field_length(self, fieldname: str) -> int:
        return self._count * 10

    def min_field_length(self, fieldname: str) -> int:
        return self._count

    def max_field_length(self, fieldname: str) -> int:
        return self._count * 100

    def stored_fields(self, docnum: int) -> dict[str, int]:
        return {"n": docnum}

    def close(self) -> None:
        self.closed = True


def test_per_document_reader_defaults() -> None:
    r = base.PerDocumentReader()
    assert r.close() is None
    assert r.supports_columns() is False
    assert r.has_column("f") is False
    assert r.field_docs("f") is None
    assert r.has_vector(0, "f") is False
    for call in (
        r.doc_count,
        r.doc_count_all,
        r.has_deletions,
        lambda: r.is_deleted(0),
        r.deleted_docs,
        r.list_columns,
        lambda: r.column_reader("f", None),
        lambda: r.doc_field_length(0, "f"),
        lambda: r.field_length("f"),
        lambda: r.min_field_length("f"),
        lambda: r.max_field_length("f"),
        lambda: r.vector(0, "f", None),
        lambda: r.stored_fields(0),
    ):
        with pytest.raises(NotImplementedError):
            call()


def test_per_document_reader_iteration_skips_deleted() -> None:
    r = _PDR(5, deleted={1, 3})
    assert list(r.all_doc_ids()) == [0, 2, 4]
    assert list(r.iter_docs()) == [(0, {"n": 0}), (2, {"n": 2}), (4, {"n": 4})]
    assert list(r.all_stored_fields()) == [{"n": 0}, {"n": 2}, {"n": 4}]


# ------------------------------------------------------ MultiPerDocumentReader


def test_multi_per_document_reader() -> None:
    r1 = _PDR(3, deleted={1})
    r2 = _PDR(2)
    m = base.MultiPerDocumentReader([r1, r2])
    assert m.doc_count_all() == 5
    assert m.doc_count() == 4
    assert m.has_deletions() is True
    assert m.is_deleted(1) is True
    assert m.is_deleted(0) is False
    assert m.is_deleted(3) is False
    assert sorted(m.deleted_docs()) == [1]
    assert list(m.all_doc_ids()) == [0, 2, 3, 4]
    assert m.doc_field_length(0, "f") == 100
    assert m.doc_field_length(4, "f") == 101  # doc 1 of reader 2
    assert m.field_length("f") == 50
    assert m.min_field_length("f") == 2
    assert m.max_field_length("f") == 300
    assert m._reader_and_docnum(3) == (1, 0)
    assert m._reader_and_docnum(2) == (0, 2)
    m.close()
    assert m.is_closed
    assert r1.closed
    assert r2.closed


def test_multi_per_document_reader_deleted_offsets() -> None:
    m = base.MultiPerDocumentReader([_PDR(2, deleted={0}), _PDR(3, deleted={2})])
    assert sorted(m.deleted_docs()) == [0, 4]


def test_multi_per_document_reader_columns() -> None:
    col = columns.NumericColumn("i")
    r1 = _PDR(2)
    r2 = _PDR(3, cols={"f"})
    m = base.MultiPerDocumentReader([r1, r2])
    assert m.has_column("f") is True
    assert m.has_column("g") is False
    with pytest.raises(ValueError, match="No column"):
        m.column_reader("g", col)
    cr = m.column_reader("f", col)
    # r1 has no column: default (0 for a numeric column); r2 provides 7
    assert [cr[i] for i in range(5)] == [0, 0, 7, 7, 7]
    single = base.MultiPerDocumentReader([r2])
    assert isinstance(single.column_reader("f", col), columns.EmptyColumnReader)


# -------------------------------------------------------- PerDocWriterWithColumns


def test_per_doc_writer_with_columns() -> None:
    class Col:
        def __init__(self) -> None:
            self.added: list[tuple[Any, Any]] = []

        def add(self, docnum: Any, value: Any) -> None:
            self.added.append((docnum, value))

    class W(base.PerDocWriterWithColumns):
        def __init__(self) -> None:
            super().__init__()
            self.cols: dict[str, Col] = {}
            self.created: list[str] = []

        def _has_column(self, fieldname: str) -> bool:
            return fieldname in self.cols

        def _create_column(self, fieldname: str, column: Any) -> None:
            self.created.append(fieldname)
            self.cols[fieldname] = Col()

        def _get_column(self, fieldname: str) -> Col:
            return self.cols[fieldname]

    w = W()
    w._docnum = 4
    w.add_column_value("f", None, "a")
    w._docnum = 5
    w.add_column_value("f", None, "b")
    assert w.created == ["f"]
    assert w.cols["f"].added == [(4, "a"), (5, "b")]
    abstract = base.PerDocWriterWithColumns()
    with pytest.raises(NotImplementedError):
        abstract._has_column("f")
    with pytest.raises(NotImplementedError):
        abstract._create_column("f", None)
    with pytest.raises(NotImplementedError):
        abstract._get_column("f")


# ----------------------------------------------------------------- Segment


class _Seg(base.Segment):
    def __init__(
        self, indexname: str = "IDX", total: int = 5, deleted: set[int] | None = None
    ) -> None:
        super().__init__(indexname)
        self._total = total
        self._deleted = deleted if deleted is not None else set()

    def doc_count_all(self) -> int:
        return self._total

    def deleted_count(self) -> int:
        return len(self._deleted)

    def deleted_docs(self) -> set[int]:
        return self._deleted

    def delete_document(self, docnum: int, delete: bool = True) -> None:
        (self._deleted.add if delete else self._deleted.discard)(docnum)

    def is_deleted(self, docnum: int) -> bool:
        return docnum in self._deleted


def test_segment_identity() -> None:
    a = _Seg()
    b = _Seg()
    assert a.segment_id().startswith("IDX_")
    assert a.index_name() == "IDX"
    assert a.segment_id() != b.segment_id()
    assert a == a
    assert a != b
    assert a != "not a segment"
    assert hash(a) == hash(a.segment_id())
    assert a.segment_id() in repr(a)
    assert a.make_filename(".pst") == f"{a.segment_id()}.pst"
    assert base.Segment._random_id(8).__len__() == 8


def test_segment_name_attribute_overrides_id() -> None:
    s = _Seg()
    s.name = "custom"  # type: ignore[attr-defined]
    assert s.segment_id() == "custom"


def test_segment_is_compound_flag() -> None:
    s = _Seg()
    assert s.is_compound() is False
    s.compound = True
    assert s.is_compound() is True
    del s.compound
    assert s.is_compound() is False


def test_segment_counts_and_deletion() -> None:
    s = _Seg(total=5)
    assert s.doc_count() == 5
    assert s.has_deletions() is False
    s.delete_document(2)
    assert s.doc_count() == 4
    assert s.has_deletions() is True
    s.delete_document(2, delete=False)
    assert s.doc_count() == 5
    assert s.should_assemble() is True


def test_segment_abstract_methods() -> None:
    s = base.Segment("X")
    for call in (
        s.codec,
        s.doc_count_all,
        s.deleted_count,
        s.deleted_docs,
        lambda: s.delete_document(1),
        lambda: s.is_deleted(1),
        lambda: s.set_doc_count(3),
    ):
        with pytest.raises(NotImplementedError):
            call()


def test_segment_file_helpers() -> None:
    st = RamStorage()
    s = _Seg()
    other = _Seg()
    f = s.create_file(st, ".a")
    f.write(b"hello")
    f.close()
    other.create_file(st, ".a").close()
    st.create_file("unrelated.txt").close()
    assert s.list_files(st) == [s.make_filename(".a")]
    rf = s.open_file(st, ".a")
    assert rf.read(5) == b"hello"
    rf.close()


def test_segment_compound_roundtrip() -> None:
    st = RamStorage()
    s = _Seg()
    for ext, data in ((".a", b"aaa"), (".b", b"bbbbbb")):
        f = s.create_file(st, ext)
        f.write(data)
        f.close()
    s.create_compound_file(st)
    assert s.compound is True
    assert st.list() == [s.make_filename(".seg")]
    cs = s.open_compound_file(st)
    try:
        assert sorted(cs.list()) == [s.make_filename(".a"), s.make_filename(".b")]
        f = cs.open_file(s.make_filename(".b"))
        assert f.read(6) == b"bbbbbb"
        f.close()
    finally:
        cs.close()
    s.validate(st)


def test_segment_validate_plain_files() -> None:
    st = RamStorage()
    s = _Seg()
    with pytest.raises(IndexCorruptedError, match="no data files"):
        s.validate(st)
    f = s.create_file(st, ".a")
    f.write(b"x")
    f.close()
    s.validate(st)
    f = s.create_file(st, ".b")
    f.close()
    with pytest.raises(IndexCorruptedError, match="empty"):
        s.validate(st)


def test_segment_validate_named_missing() -> None:
    with pytest.raises(IndexCorruptedError, match="missing"):
        _Seg()._validate_named(RamStorage(), "nope")


def test_segment_validate_compound_missing_and_corrupt() -> None:
    st = RamStorage()
    s = _Seg()
    s.compound = True
    with pytest.raises(IndexCorruptedError, match="missing"):
        s.validate(st)
    f = s.create_file(st, ".seg")
    f.write(b"garbage")
    f.close()
    with pytest.raises(IndexCorruptedError, match="Corrupted compound"):
        s.validate(st)


# --------------------------------------------------------------- WrappingSegment


def test_wrapping_segment_delegates() -> None:
    st = RamStorage()
    child = _Seg(total=4)
    w = base.WrappingSegment(child)
    assert w.index_name() == "IDX"
    assert w.segment_id() == child.segment_id()
    assert w.is_compound() is False
    assert w.should_assemble() is True
    assert w.make_filename(".x") == child.make_filename(".x")
    f = w.create_file(st, ".x")
    f.write(b"1")
    f.close()
    assert w.list_files(st) == [child.make_filename(".x")]
    w.open_file(st, ".x").close()
    assert w.doc_count_all() == 4
    assert w.doc_count() == 4
    w.delete_document(1)
    assert w.has_deletions() is True
    assert w.deleted_count() == 1
    assert w.deleted_docs() == {1}
    assert w.is_deleted(1) is True
    assert w.doc_count() == 3
    w.create_compound_file(st)
    assert child.compound is True
    assert w.is_compound() is True
    cs = w.open_compound_file(st)
    cs.close()
    with pytest.raises(NotImplementedError):
        w.codec()
    with pytest.raises(NotImplementedError):
        w.set_doc_count(1)
