"""Tests for BatchIndexWriter upsert/delete support."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh.qparser import QueryParser
from whoosh_modern.indexing import BatchIndexWriter, Change, ChangeStats


def _make(tmp_path: Path, unique: bool = True, two_unique: bool = False):
    kw: dict = {"id": fields.ID(stored=True, unique=unique), "body": fields.TEXT(stored=True)}
    if two_unique:
        kw["alt"] = fields.ID(stored=True, unique=True)
    return create_in(str(tmp_path), fields.Schema(**kw))


def _search(ix, text: str) -> list[str]:
    with ix.searcher() as s:
        q = QueryParser("body", ix.schema).parse(text)
        return sorted(h["id"] for h in s.search(q, limit=None))


def _seed(ix, n: int = 3) -> None:
    with BatchIndexWriter(ix) as w:
        w.add_batch([{"id": str(i), "body": f"old{i} common"} for i in range(n)])


def test_upsert_replaces(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    _seed(ix)
    with BatchIndexWriter(ix) as w:
        assert w.update_batch([{"id": "1", "body": "fresh", "junk": 1}]) == 1
    assert ix.doc_count() == 3
    assert _search(ix, "fresh") == ["1"]
    assert _search(ix, "old1") == []


def test_delete(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    _seed(ix)
    with BatchIndexWriter(ix) as w:
        assert w.delete_batch(["0", "2"]) == 2
    assert ix.doc_count() == 1
    assert _search(ix, "common") == ["1"]


def test_apply_changes_mixed(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    _seed(ix)
    changes = [
        Change("add", doc={"id": "9", "body": "nine"}),
        Change("update", doc={"id": "0", "body": "zero"}),
        Change("delete", doc_id="1"),
        Change("update", doc={"id": "2", "body": "two2"}),
    ]
    with BatchIndexWriter(ix) as w:
        stats = w.apply_changes(changes)
    assert stats == ChangeStats(added=1, updated=2, deleted=1)
    assert ix.doc_count() == 3
    assert _search(ix, "zero") == ["0"]
    assert _search(ix, "two2") == ["2"]
    assert _search(ix, "old1") == []


def test_apply_changes_malformed(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    with BatchIndexWriter(ix) as w:
        with pytest.raises(ValueError, match="doc_id"):
            w.apply_changes([Change("delete")])
        with pytest.raises(ValueError, match="requires doc"):
            w.apply_changes([Change("add")])


def test_auto_detect_and_explicit_unique(tmp_path: Path) -> None:
    ix = _make(tmp_path, two_unique=True)
    w = BatchIndexWriter(ix)
    with pytest.raises(ValueError, match="several"):
        w.delete_batch(["x"])
    w2 = BatchIndexWriter(ix, unique_field="id")
    assert w2.update_batch([{"id": "a", "body": "x"}]) == 1
    w2.close()
    with pytest.raises(ValueError, match="not in the schema"):
        BatchIndexWriter(ix, unique_field="nope").delete_batch(["x"])
    with pytest.raises(ValueError, match="not declared unique"):
        BatchIndexWriter(ix, unique_field="body").delete_batch(["x"])


def test_error_without_unique_field(tmp_path: Path) -> None:
    ix = _make(tmp_path, unique=False)
    w = BatchIndexWriter(ix)
    with pytest.raises(ValueError, match="no unique"):
        w.update_batch([{"id": "a", "body": "x"}])
    with pytest.raises(ValueError, match="no unique"):
        w.delete_batch(["a"])


def test_add_only_needs_no_unique_field(tmp_path: Path) -> None:
    ix = _make(tmp_path, unique=False)
    with BatchIndexWriter(ix) as w:
        assert w.add_batch([{"id": "a", "body": "x"}, {"id": "a", "body": "y"}]) == 2
    assert ix.doc_count() == 2


def test_batch_splitting_with_updates(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    _seed(ix, 10)
    w = BatchIndexWriter(ix, batch_size=3, commit_every=1)
    docs = [{"id": str(i), "body": f"new{i}"} for i in range(10)]
    assert w.update_batch(docs) == 10
    assert w.batch_count == 4
    assert w.delete_batch([str(i) for i in range(5)]) == 5
    w.close()
    assert ix.doc_count() == 5
    assert _search(ix, "new7") == ["7"]


def test_add_then_update_same_id_in_apply_changes(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    with BatchIndexWriter(ix) as w:
        stats = w.apply_changes(
            [
                Change("add", doc={"id": "1", "body": "first"}),
                Change("update", doc={"id": "1", "body": "latest"}),
            ]
        )
    assert stats.added + stats.updated == 1
    assert ix.doc_count() == 1
    assert _search(ix, "latest") == ["1"]
    assert _search(ix, "first") == []


def test_add_then_delete_same_id(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    with BatchIndexWriter(ix) as w:
        stats = w.apply_changes(
            [Change("add", doc={"id": "1", "body": "x"}), Change("delete", doc_id="1")]
        )
    assert stats == ChangeStats(deleted=1)
    assert ix.doc_count() == 0


def test_delete_then_add_same_id(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    _seed(ix, 1)
    with BatchIndexWriter(ix) as w:
        w.apply_changes(
            [Change("delete", doc_id="0"), Change("add", doc={"id": "0", "body": "reborn"})]
        )
    assert ix.doc_count() == 1
    assert _search(ix, "reborn") == ["0"]


def test_add_batch_then_update_batch_same_session(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    w = BatchIndexWriter(ix)
    w.add_batch([{"id": "1", "body": "first"}])
    w.update_batch([{"id": "1", "body": "second"}])
    w.update_batch([{"id": "1", "body": "third"}, {"id": "1", "body": "fourth"}])
    w.add_batch([{"id": "2", "body": "two"}])
    w.delete_batch(["2"])
    w.close()
    assert ix.doc_count() == 1
    assert _search(ix, "fourth") == ["1"]


def test_add_only_multi_subbatch_with_commit_every(tmp_path: Path) -> None:
    ix = _make(tmp_path, unique=False)
    with BatchIndexWriter(ix, batch_size=2, commit_every=1) as w:
        assert w.add_batch([{"id": str(i), "body": "x"} for i in range(5)]) == 5
    assert ix.doc_count() == 5


def test_cancel_drops_uncommitted_keeps_committed(tmp_path: Path) -> None:
    ix = _make(tmp_path)
    w = BatchIndexWriter(ix, batch_size=2, commit_every=1)
    w.add_batch([{"id": "a", "body": "word"}, {"id": "b", "body": "word"}])  # committed
    w.add_batch([{"id": "c", "body": "word"}])  # still buffered... commit_every=1 commits it
    w2 = BatchIndexWriter(ix, batch_size=2)
    w2.add_batch([{"id": "z", "body": "word"}])
    w2.cancel()
    w2.cancel()  # idempotent
    assert w2.doc_count == 0
    assert ix.doc_count() == 3
    assert _search(ix, "word") == ["a", "b", "c"]
    # the lock was released: a new writer can open and commit
    with BatchIndexWriter(ix) as w3:
        w3.add_batch([{"id": "d", "body": "word"}])
    assert ix.doc_count() == 4


def test_exit_on_exception_still_commits(tmp_path: Path) -> None:
    ix = _make(tmp_path)

    def body() -> None:
        with BatchIndexWriter(ix) as w:
            w.add_batch([{"id": "a", "body": "word"}])
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        body()
    assert ix.doc_count() == 1
    with BatchIndexWriter(ix) as w:
        w.add_batch([{"id": "b", "body": "word"}])
    assert ix.doc_count() == 2


def test_repeated_close_merges_small_segments(tmp_path: Path):
    ix = _make(tmp_path)
    for i in range(30):
        bw = BatchIndexWriter(ix)
        bw.update_batch([{"id": str(i), "body": "x"}])
        bw.close()
    with ix.reader() as reader:
        # Without merging, 30 syncs leave 30 segments.
        assert len(ix._segments()) < 10  # pyright: ignore[reportPrivateUsage]
        assert reader.doc_count() == 30
