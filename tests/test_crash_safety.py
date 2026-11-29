"""Crash-safety tests for the file-based storage engine (production lot R-1).

A child process (``spawn`` context, Windows-compatible) opens an index, adds
documents and is killed with ``Process.kill()`` at chosen points of
``SegmentWriter.commit``. The injection point is the writer's ``callback``
argument: the child blocks inside it, signals the parent, and the parent kills
it. Also covers a corrupted newest TOC file and an interrupted merge.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import multiprocessing
import time
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh.index import (
    EmptyIndexError,
    FileIndex,
    IndexCorruptedError,
    create_in,
    open_dir,
)
from whoosh.qparser import QueryParser

_SCHEMA = fields.Schema(id=fields.ID(stored=True, unique=True), body=fields.TEXT(stored=True))
_TIMEOUT = 30.0


def _child(path: str, mode: str, start: int, count: int, ready: Any) -> None:
    """Child body: add docs, then block at ``mode`` until killed by the parent."""
    ix = open_dir(path)
    w = ix.writer()
    for i in range(start, start + count):
        w.add_document(id=str(i), body=f"uncommitted words {i}")

    def block() -> None:
        ready.set()
        time.sleep(600)

    if mode == "before_commit":
        block()
        return

    seen = {"merge": 0}

    def callback(stage: str, **kwargs: Any) -> None:
        if mode == "mid_commit" and stage == "toc" and kwargs.get("started"):
            # Segment files are on disk, TOC not yet written.
            block()
        if mode == "mid_merge" and stage == "merge":
            seen["merge"] += 1
            if seen["merge"] == 2:  # merge finished, TOC not yet written
                block()

    w.commit(optimize=(mode == "mid_merge"), callback=callback)


def _kill_child(path: Path, mode: str, start: int, count: int) -> None:
    ctx = multiprocessing.get_context("spawn")
    ready = ctx.Event()
    proc = ctx.Process(target=_child, args=(str(path), mode, start, count, ready))
    proc.start()
    try:
        assert ready.wait(_TIMEOUT), "child never reached the injection point"
        proc.kill()
        proc.join(_TIMEOUT)
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join(_TIMEOUT)
    assert proc.exitcode != 0


def _make_index(path: Path, batches: int = 1, per_batch: int = 5) -> int:
    """Create an index with ``batches`` committed segments; return doc count."""
    path.mkdir(exist_ok=True)
    ix = create_in(str(path), _SCHEMA)
    n = 0
    for _ in range(batches):
        w = ix.writer()
        for _ in range(per_batch):
            w.add_document(id=str(n), body=f"committed words {n}")
            n += 1
        w.commit(merge=False)
    return n


def _assert_healthy(path: Path, expected: int) -> None:
    ix = open_dir(str(path))
    assert ix.doc_count() == expected
    with ix.searcher() as s:
        assert s.doc_count() == expected
        q = QueryParser("body", ix.schema).parse("committed")
        assert len(s.search(q, limit=None)) == expected
        assert len(s.search(QueryParser("body", ix.schema).parse("uncommitted"))) == 0


def _assert_writer_usable(path: Path, expected: int) -> None:
    ix = open_dir(str(path))
    w = ix.writer(timeout=5)  # raises LockError if the lock is stale
    w.add_document(id="new", body="committed fresh")
    w.commit()
    assert open_dir(str(path)).doc_count() == expected + 1


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["before_commit", "mid_commit"])
def test_kill_during_commit_keeps_last_generation(tmp_path: Path, mode: str) -> None:
    expected = _make_index(tmp_path / "ix")
    gen_before = open_dir(str(tmp_path / "ix")).latest_generation()

    _kill_child(tmp_path / "ix", mode, 1000, 20)

    assert open_dir(str(tmp_path / "ix")).latest_generation() == gen_before
    _assert_healthy(tmp_path / "ix", expected)
    # OS-level lock (msvcrt/flock) dies with the process: no stale lock cleanup needed.
    _assert_writer_usable(tmp_path / "ix", expected)


@pytest.mark.slow
def test_kill_during_merge_keeps_index_openable(tmp_path: Path) -> None:
    expected = _make_index(tmp_path / "ix", batches=4, per_batch=5)

    _kill_child(tmp_path / "ix", "mid_merge", 2000, 10)

    _assert_healthy(tmp_path / "ix", expected)
    _assert_writer_usable(tmp_path / "ix", expected)


def test_orphan_segment_files_are_cleaned_by_next_commit(tmp_path: Path) -> None:
    expected = _make_index(tmp_path / "ix")
    _kill_child(tmp_path / "ix", "mid_commit", 1000, 20)
    before = {p.name for p in (tmp_path / "ix").iterdir()}

    _assert_writer_usable(tmp_path / "ix", expected)

    from whoosh.index import TOC

    ix = open_dir(str(tmp_path / "ix"))
    live = {s.segment_id() for s in ix._read_toc().segments}
    segpat = TOC._segment_pattern(ix.indexname)
    leftovers = [
        p.name
        for p in (tmp_path / "ix").iterdir()
        if (m := segpat.match(p.name)) and m.group(1) not in live
    ]
    assert before  # sanity: the killed child left files behind
    assert leftovers == []


def _newest_toc(path: Path) -> Path:
    tocs = sorted(path.glob("_MAIN_*.toc"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))
    return tocs[-1]


@pytest.mark.parametrize("damage", ["garbage", "truncated", "empty"])
def test_corrupted_latest_toc_raises_clear_error(tmp_path: Path, damage: str) -> None:
    path = tmp_path / "ix"
    _make_index(path, batches=2)
    toc = _newest_toc(path)
    data = toc.read_bytes()
    if damage == "garbage":
        toc.write_bytes(b"\xde\xad\xbe\xef" * 64)
    elif damage == "truncated":
        toc.write_bytes(data[: len(data) // 2])
    else:
        toc.write_bytes(b"")

    # Whoosh never falls back to an older generation: the newest TOC wins.
    with pytest.raises(IndexCorruptedError):
        FileIndex(open_dir(str(path)).storage).doc_count()
    with pytest.raises(IndexCorruptedError):
        open_dir(str(path)).searcher()


def test_missing_toc_is_empty_index_error(tmp_path: Path) -> None:
    path = tmp_path / "ix"
    path.mkdir()
    with pytest.raises(EmptyIndexError):
        open_dir(str(path))
