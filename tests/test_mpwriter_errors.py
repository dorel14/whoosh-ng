"""A multiprocessing writer must not lose documents without saying so."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh import fields
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh.index import FileIndex
from whoosh.multiproc import MpWriter, SerialMpWriter
from whoosh.writing import IndexingError


def _index(path: Path) -> FileIndex:
    schema = fields.Schema(a=fields.TEXT(stored=True), z=fields.NUMERIC)
    return FileStorage(str(path)).create_index(schema)


@pytest.mark.parametrize("multisegment", [False, True], ids=["merged", "multisegment"])
def test_refused_document_fails_the_commit(tmp_path: Path, multisegment: bool) -> None:
    ix = _index(tmp_path)
    with ix.writer() as w:
        w.add_document(a="avant")
    writer = MpWriter(ix, procs=2, batchsize=2, multisegment=multisegment)
    for i in range(40):
        writer.add_document(a=f"doc{i}", z="non" if i == 5 else 1)

    with pytest.raises(IndexingError, match="Nothing was committed"):
        writer.commit()

    assert writer.is_closed
    writer.cancel()  # What a with block does after the error: no second error
    assert ix.doc_count() == 1
    with ix.writer() as w:  # The lock was released
        w.add_document(a="apres")
    assert ix.doc_count() == 2


@pytest.mark.parametrize("multisegment", [False, True], ids=["merged", "multisegment"])
def test_commit(tmp_path: Path, multisegment: bool) -> None:
    ix = _index(tmp_path)
    writer = MpWriter(ix, procs=2, batchsize=2, multisegment=multisegment)
    for i in range(9):
        writer.add_document(a=f"doc{i}")
    writer.commit()

    assert ix.doc_count() == 9


@pytest.mark.parametrize("memory", [False, True], ids=["files", "ram"])
def test_serial_writer_with_an_idle_task(tmp_path: Path, memory: bool) -> None:
    schema = fields.Schema(a=fields.TEXT(stored=True))
    ix = RamStorage().create_index(schema) if memory else _index(tmp_path)
    writer = SerialMpWriter(ix, procs=3)
    writer.add_document(a="seul")
    writer.commit()

    with ix.searcher() as s:
        assert s.doc_count() == 1
        assert list(s.documents(a="seul")) == [{"a": "seul"}]


def test_documents_without_indexed_content(tmp_path: Path) -> None:
    ix = FileStorage(str(tmp_path)).create_index(fields.Schema(s=fields.STORED))
    writer = MpWriter(ix, procs=2, batchsize=1)
    for i in range(4):
        writer.add_document(s=i)
    writer.commit()

    with ix.reader() as r:
        assert sorted(d["s"] for _, d in r.iter_docs()) == [0, 1, 2, 3]


def _writer_with_tasks(ix: FileIndex) -> MpWriter:
    writer = MpWriter(ix, procs=2, batchsize=1)
    writer.add_document(a="x")
    writer.add_document(a="y")
    return writer


def _kill(writer: MpWriter) -> None:
    for task in writer.tasks:
        task.kill()
        task.join()


def test_killed_subprocesses_do_not_block_add_document(tmp_path: Path) -> None:
    ix = _index(tmp_path)
    writer = _writer_with_tasks(ix)
    _kill(writer)

    def fill() -> None:
        for i in range(200):
            writer.add_document(a=f"doc{i}")

    with pytest.raises(IndexingError, match="stopped unexpectedly"):
        fill()

    assert writer.is_closed
    assert ix.doc_count() == 0


def test_killed_subprocesses_do_not_block_commit(tmp_path: Path) -> None:
    ix = _index(tmp_path)
    writer = _writer_with_tasks(ix)
    _kill(writer)

    with pytest.raises(IndexingError, match="Nothing was committed"):
        writer.commit()

    assert writer.is_closed
    assert ix.doc_count() == 0


def test_cancel_stops_the_subprocesses(tmp_path: Path) -> None:
    ix = _index(tmp_path)
    writer = _writer_with_tasks(ix)
    writer.cancel()

    assert not any(task.is_alive() for task in writer.tasks)
    with ix.writer() as w:
        w.add_document(a="apres")
    assert ix.doc_count() == 1


def test_failed_commit_stops_the_subprocesses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = _writer_with_tasks(_index(tmp_path))

    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(writer, "_merge_segments", fail)

    with pytest.raises(OSError, match="disk full"):
        writer.commit()

    assert not any(task.is_alive() for task in writer.tasks)
    writer.cancel()
