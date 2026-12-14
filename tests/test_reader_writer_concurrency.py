"""Reader/writer concurrency tests for the file-based storage engine (lot R-3).

One writer thread commits many small batches while several searcher threads
refresh and query. Also checks that a searcher opened on an old generation keeps
working while a merging commit deletes (or fails to delete, on Windows) the old
segment files, and that a later commit cleans up the leftovers.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import TOC, create_in, open_dir
from whoosh.qparser import QueryParser

_SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))
_BATCHES = 20
_PER_BATCH = 5
_N_SEARCHERS = 4


@pytest.mark.slow
def test_concurrent_searchers_see_monotonic_counts(tmp_path: Path) -> None:
    ix = create_in(str(tmp_path), _SCHEMA)
    barrier = threading.Barrier(_N_SEARCHERS + 1)
    done = threading.Event()
    errors: list[BaseException] = []
    seen: list[list[int]] = [[] for _ in range(_N_SEARCHERS)]

    def writer() -> None:
        try:
            barrier.wait(timeout=10)
            for b in range(_BATCHES):
                w = ix.writer(timeout=10)
                for i in range(_PER_BATCH):
                    w.add_document(id=f"{b}-{i}", body=f"common batch{b}")
                w.commit()
        except BaseException as exc:  # noqa: BLE001 - surfaced by the test
            errors.append(exc)
        finally:
            done.set()

    def searcher(n: int) -> None:
        try:
            reader_ix = open_dir(str(tmp_path))
            s = reader_ix.searcher()
            barrier.wait(timeout=10)
            q = QueryParser("body", reader_ix.schema).parse("common")
            while True:
                finished = done.is_set()  # sample before the last query/refresh
                s = s.refresh()
                count = s.doc_count()
                hits = len(s.search(q, limit=None))
                # Docs and hits come from the same snapshot.
                assert hits == count
                seen[n].append(count)
                if finished:
                    break
            s.close()
        except BaseException as exc:  # noqa: BLE001 - surfaced by the test
            errors.append(exc)

    threads = [threading.Thread(target=writer)] + [
        threading.Thread(target=searcher, args=(n,)) for n in range(_N_SEARCHERS)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads), "thread hung"

    assert errors == []
    total = _BATCHES * _PER_BATCH
    for counts in seen:
        assert counts == sorted(counts), "doc count went backwards"
        assert counts[-1] == total
    assert open_dir(str(tmp_path)).doc_count() == total


def _segment_files(path: Path, indexname: str = "MAIN") -> set[str]:
    pat = TOC._segment_pattern(indexname)
    return {p.name for p in path.iterdir() if pat.match(p.name)}


def test_old_searcher_survives_merge_and_files_are_cleaned_later(tmp_path: Path) -> None:
    ix = create_in(str(tmp_path), _SCHEMA)
    for b in range(4):
        w = ix.writer()
        for i in range(_PER_BATCH):
            w.add_document(id=f"{b}-{i}", body=f"common batch{b}")
        w.commit(merge=False)
    old_files = _segment_files(tmp_path)
    assert old_files

    old_searcher = ix.searcher()
    old_gen = old_searcher.ixreader.generation()
    q = QueryParser("body", ix.schema).parse("common")
    assert len(old_searcher.search(q, limit=None)) == 4 * _PER_BATCH

    # Merging commit tries to delete the segment files the old searcher holds.
    w = ix.writer()
    w.add_document(id="extra", body="common extra")
    w.commit(optimize=True)

    assert ix.latest_generation() > old_gen
    # Old snapshot keeps answering, whether or not the files were deleted.
    assert len(old_searcher.search(q, limit=None)) == 4 * _PER_BATCH
    assert old_searcher.stored_fields(0)["id"] == "0-0"
    # Documented behaviour: on Windows the open files may survive this commit
    # (clean_files swallows the OSError); on POSIX they are unlinked at once.
    leftover_while_open = _segment_files(tmp_path) & old_files

    old_searcher.close()

    w = ix.writer()
    w.add_document(id="extra2", body="common extra2")
    w.commit(merge=False)

    assert not (_segment_files(tmp_path) & old_files), (
        f"old segment files not cleaned after close (held: {sorted(leftover_while_open)})"
    )
    with ix.searcher() as s:
        assert len(s.search(q, limit=None)) == 4 * _PER_BATCH + 2


def test_refresh_from_empty_index_and_after_merge_counts_exactly(tmp_path: Path) -> None:
    ix = create_in(str(tmp_path), _SCHEMA)
    s = ix.searcher()
    assert s.doc_count() == 0
    for b in range(3):
        w = ix.writer()
        w.add_document(id=str(b), body="common")
        w.commit(merge=False)
    s = s.refresh()
    assert s.doc_count() == 3
    w = ix.writer()
    w.add_document(id="x", body="common")
    w.commit(optimize=True)
    s = s.refresh()
    # Segments merged away must not be resurrected by the reuse path.
    assert s.doc_count() == 4
    assert len(s.ixreader.segments()) == 1
    s.close()


def test_reader_retries_when_commit_deletes_segment_after_toc_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge committed between TOC read and segment validation is not corruption.

    Reproduces the race seen on macOS CI: the reader read generation N, then a
    writer merged and deleted N's segments before ``validate`` ran.
    """
    from whoosh.codec.base import Segment

    ix = create_in(str(tmp_path), _SCHEMA)
    for i in range(3):
        with ix.writer() as w:
            w.add_document(id=str(i), body="alpha")

    original = Segment.validate
    fired = {"done": False}

    def validate_after_merge(self, storage):
        if not fired["done"]:
            fired["done"] = True
            ix.optimize()  # new generation; old segment files are deleted
        return original(self, storage)

    monkeypatch.setattr(Segment, "validate", validate_after_merge)
    with ix.reader() as r:
        assert r.doc_count() == 3
    assert fired["done"]


def test_toc_superseded_while_reading_is_re_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A TOC deleted by a concurrent commit between listing and opening is re-read.

    Reproduces the race seen on macOS CI: ``ix.schema`` listed generation 0,
    then a commit wrote generation 1 and deleted the generation 0 TOC.
    """
    ix = create_in(str(tmp_path), _SCHEMA)
    with ix.writer() as w:
        w.add_document(id="a", body="common")
    assert TOC._latest_generation(ix.storage, ix.indexname) == 1

    real = TOC._latest_generation.__func__
    calls = {"n": 0}

    def stale_then_real(cls, storage, indexname):
        calls["n"] += 1
        return 0 if calls["n"] == 1 else real(cls, storage, indexname)

    monkeypatch.setattr(TOC, "_latest_generation", classmethod(stale_then_real))
    assert "body" in ix.schema
    assert calls["n"] == 2


def test_toc_missing_for_good_still_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A TOC that stays missing is reported after the retries."""
    ix = create_in(str(tmp_path), _SCHEMA)
    with ix.writer() as w:
        w.add_document(id="a", body="common")
    monkeypatch.setattr(TOC, "_latest_generation", classmethod(lambda cls, s, n: 0))
    with pytest.raises(FileNotFoundError):
        ix.schema  # noqa: B018
