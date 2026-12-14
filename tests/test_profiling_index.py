"""PerDocWriter, PostingPool and Segment profilers on real tiny indexes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.index import create_in
from whoosh_modern.profiling import PerDocWriterProfiler, PostingPoolProfiler, SegmentProfiler


def _schema() -> fields.Schema:
    return fields.Schema(
        title=fields.TEXT(stored=True, vector=True),
        tag=fields.ID(stored=True),
    )


class _FakePerDoc:
    def __init__(self, with_vectors: bool = True) -> None:
        self.calls: list[tuple[str, Any]] = []
        if with_vectors:
            self.add_vector_items = self._avi

    def add_field(self, fieldname: str, field: Any, value: Any, length: int) -> str:
        self.calls.append(("add_field", fieldname))
        return "af"

    def start_doc(self, docnum: int) -> str:
        self.calls.append(("start_doc", docnum))
        return "sd"

    def finish_doc(self) -> str:
        self.calls.append(("finish_doc", None))
        return "fd"

    def _avi(self, fieldname: str, field: Any, items: Any) -> str:
        self.calls.append(("add_vector_items", fieldname))
        return "avi"


def test_perdoc_profiler_counts_on_real_writer() -> None:
    ix = RamStorage().create_index(_schema())
    writer = ix.writer()
    pdw = writer.perdocwriter
    prof = PerDocWriterProfiler(pdw)
    assert prof.report() == "PerDocWriterProfiler not active."
    with prof:
        for i in range(3):
            writer.add_document(title=f"hello world {i}", tag=f"t{i}")
    writer.commit()

    d = prof.to_dict()
    assert d["start_doc"]["count"] == 3
    assert d["finish_doc"]["count"] == 3
    assert d["add_field"]["count"] == 6  # two fields per doc
    assert d["add_vector_items"]["count"] == 3  # title has a vector
    assert d["total_time"] == pytest.approx(
        sum(d[k]["time"] for k in ("add_field", "start_doc", "finish_doc", "add_vector_items"))
    )
    pcts = d["add_field_pct"] + d["start_doc_pct"] + d["finish_doc_pct"] + d["add_vector_items_pct"]
    assert pcts == pytest.approx(100.0)
    with prof:
        pass
    # patched state ended: methods restored (instance attrs are the originals)
    assert pdw.add_field == prof._orig_add_field


def test_perdoc_profiler_fake_writer_report_and_restore() -> None:
    fake = _FakePerDoc()
    prof = PerDocWriterProfiler(fake)
    originals = (fake.add_field, fake.start_doc, fake.finish_doc, fake.add_vector_items)
    with prof:
        prof._patch()  # idempotent
        assert fake.start_doc(7) == "sd"
        assert fake.add_field("f", None, "v", 1) == "af"
        assert fake.add_vector_items("f", None, []) == "avi"
        assert fake.finish_doc() == "fd"
        rep = prof.report()
    assert [c[0] for c in fake.calls] == [
        "start_doc",
        "add_field",
        "add_vector_items",
        "finish_doc",
    ]
    assert fake.calls[0] == ("start_doc", 7)
    assert (fake.add_field, fake.start_doc, fake.finish_doc, fake.add_vector_items) == originals
    assert "add_field() calls      : 1" in rep
    assert "Total" in rep
    assert "100.0" in rep


def test_perdoc_profiler_no_ops_and_no_vector_support() -> None:
    fake = _FakePerDoc(with_vectors=False)
    prof = PerDocWriterProfiler(fake)
    with prof:
        assert not hasattr(fake, "add_vector_items")
        rep = prof.report()
        assert "(no operations recorded)" in rep
    d = prof.to_dict()
    assert d["total_time"] == 0
    assert d["add_field_pct"] == 0
    assert d["add_vector_items"]["count"] == 0


class _FakePool:
    def __init__(self) -> None:
        self.items: list[Any] = []
        self.saves = 0

    def add(self, item: Any) -> str:
        self.items.append(item)
        return "added"

    def save(self) -> str:
        self.saves += 1
        return "saved"


def test_posting_pool_profiler_fake_pool() -> None:
    pool = _FakePool()
    orig_add, orig_save = pool.add, pool.save
    prof = PostingPoolProfiler(pool)
    assert prof.report() == "PostingPoolProfiler not active."
    with prof:
        prof._patch()
        assert pool.add(("f", b"t", 0, 1.0, b"")) == "added"
        pool.add(("f", b"u", 0, 1.0, b""))
        assert pool.save() == "saved"
        rep = prof.report()
    assert pool.add == orig_add
    assert pool.save == orig_save
    assert len(pool.items) == 2
    assert pool.saves == 1
    d = prof.to_dict()
    assert d["add"]["count"] == 2
    assert d["save"]["count"] == 1
    assert d["add_pct"] + d["save_pct"] == pytest.approx(100.0)
    assert "add() calls   : 2" in rep
    assert "save() calls  : 1" in rep


def test_posting_pool_profiler_empty_and_real_writer() -> None:
    prof = PostingPoolProfiler(_FakePool())
    with prof:
        assert "(no operations recorded)" in prof.report()
    d = prof.to_dict()
    assert d["total_time"] == 0
    assert d["add_pct"] == 0
    assert d["save_pct"] == 0

    ix = RamStorage().create_index(_schema())
    writer = ix.writer()
    rp = PostingPoolProfiler(writer.pool)
    with rp:
        writer.add_document(title="aa bb cc", tag="x")
    writer.commit()
    # aa, bb, cc + the ID term + vector-free postings
    assert rp.to_dict()["add"]["count"] == 4


def _make_index(path: Path, batches: list[int]) -> Any:
    ix = create_in(str(path), _schema())
    n = 0
    for size in batches:
        w = ix.writer()
        for _ in range(size):
            w.add_document(title=f"doc number {n}", tag=f"t{n}")
            n += 1
        w.commit(merge=False)
    return ix


def test_segment_profiler_manual_timing() -> None:
    prof = SegmentProfiler()
    assert prof.stop_segment() == 0.0
    assert prof.total_segments == 0
    prof.start_segment("a")
    prof.start_segment("b")  # implicitly stops "a"
    elapsed = prof.stop_segment()
    assert elapsed >= 0
    prof.start_segment("a")
    prof.stop_segment()
    assert prof.segment_ids == ["a", "b"]
    d = prof.to_dict()
    assert [s["segment_id"] for s in d["segments"]] == ["a", "b"]
    assert [s["visits"] for s in d["segments"]] == [2, 1]

    prof.record_segment_stats("a", doc_count=5, deleted_count=1, size_bytes=2048)
    prof.record_segment_stats("c", doc_count=3, size_bytes=1024)
    assert prof.segment_ids == ["a", "b", "c"]
    assert prof.total_documents == 8
    assert prof.total_deleted == 1
    assert prof.total_size_bytes == 3072
    d = prof.to_dict()
    assert d["total_segments"] == 3
    assert d["segments"][0]["doc_count"] == 5
    assert d["segments"][2]["visits"] == 0
    rep = prof.report()
    assert "Total segments: 3" in rep
    assert "Total documents: 8" in rep
    assert "Total deleted: 1" in rep
    assert "docs=5, deleted=1, size=2.0KB, visits=2" in rep


def test_segment_profiler_empty_report() -> None:
    prof = SegmentProfiler()
    rep = prof.report()
    assert "Total segments: 0" in rep
    assert prof.total_time == 0
    assert prof.to_dict()["segments"] == []


def test_segment_profiler_analyze_real_multi_segment_index(tmp_path: Path) -> None:
    ix = _make_index(tmp_path, [3, 2, 4])
    with ix.writer() as w:
        w.delete_by_term("tag", "t0")
    prof = SegmentProfiler()
    prof.analyze_index(ix)
    assert prof.total_segments == 3
    assert prof.total_documents + prof.total_deleted == 9
    assert prof.total_deleted == 1
    assert prof.total_size_bytes > 0
    d = prof.to_dict()
    assert sum(s["doc_count"] for s in d["segments"]) == prof.total_documents
    assert all(s["visits"] == 1 for s in d["segments"])
    assert all(s["size_bytes"] > 0 for s in d["segments"])
    assert prof.report().count("visits=1") == 3


def test_segment_profiler_analyze_swallows_missing_files(tmp_path: Path) -> None:
    ix = _make_index(tmp_path, [2])

    class _Seg:
        def segment_id(self) -> str:
            return "seg"

        def doc_count(self) -> int:
            return 2

        def deleted_count(self) -> int:
            return 0

        def list_files(self, storage: Any) -> list[str]:
            return ["missing-file", "also-missing"]

    class _Storage:
        def file_length(self, name: str) -> int:
            raise OSError(name)

    class _Reader:
        def __enter__(self) -> _Reader:
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def is_atomic(self) -> bool:
            return True

        def storage(self) -> _Storage:
            return _Storage()

        def segments(self) -> list[_Seg]:
            return [_Seg()]

    class _Ix:
        def reader(self) -> _Reader:
            return _Reader()

    del ix
    prof = SegmentProfiler()
    prof.analyze_index(_Ix())
    assert prof.segment_ids == ["seg"]
    assert prof.total_size_bytes == 0
    assert prof.total_documents == 2
