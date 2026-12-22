"""Tests of the enriching batch writer (ENR-1b)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import Dataset, FieldMapping, FileDatasetStore, MappingSpec, SourceRef
from whoosh_modern.enrichment import (
    EnrichingBatchWriter,
    JobStatus,
    LocalDispatcher,
    SqliteEnrichmentStore,
    content_hash,
)
from whoosh_modern.indexing.changes import Change
from whoosh_modern.sync import FileJobStore, RunStatus, SyncManager, SyncMode


@pytest.fixture
def index() -> Index:
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True),
        body=fields.TEXT(stored=True),
        enr_hash=fields.STORED(),
    )
    return RamStorage().create_index(schema)


@pytest.fixture
def outbox(tmp_path: Path) -> SqliteEnrichmentStore:
    return SqliteEnrichmentStore(tmp_path / "e.sqlite")


def _writer(index: Index, outbox: Any, **kw: Any) -> EnrichingBatchWriter:
    return EnrichingBatchWriter(index, outbox, index_id="ix", fields=["body"], **kw)


def _status(outbox: SqliteEnrichmentStore, doc_id: str) -> list[JobStatus]:
    return [t.status for s in JobStatus for t in outbox.list_by_status(s) if t.key.doc_id == doc_id]


def _count(index: Index) -> int:
    with index.searcher() as s:
        return s.doc_count()


def test_intents_before_commit_then_ready(index: Index, outbox: SqliteEnrichmentStore) -> None:
    w = _writer(index, outbox)
    w.add_batch([{"id": "a", "body": "hello world"}])
    assert _status(outbox, "a") == [JobStatus.PENDING_COMMIT]
    assert _count(index) == 0
    w.close()
    assert _status(outbox, "a") == [JobStatus.READY]
    (task,) = outbox.list_by_status(JobStatus.READY)
    assert task.content_hash == content_hash({"body": "hello world"}, ["body"])


def test_lexical_search_immediately_available(index: Index, outbox: SqliteEnrichmentStore) -> None:
    with _writer(index, outbox) as w:
        w.add_document(id="a", body="searchable now")
    with index.searcher() as s:
        from whoosh.qparser import QueryParser

        hits = s.search(QueryParser("body", index.schema).parse("searchable"))
        assert [h["id"] for h in hits] == ["a"]


def test_updated_again_is_discarded(index: Index, outbox: SqliteEnrichmentStore) -> None:
    w = _writer(index, outbox)
    w.add_batch([{"id": "a", "body": "v1"}])
    w.commit()
    w.update_document(id="a", body="v2")
    w.cancel()  # update never committed; the index still holds v1
    assert sorted(_status(outbox, "a")) == sorted([JobStatus.READY, JobStatus.PENDING_COMMIT])
    w2 = _writer(index, outbox)
    w2.add_batch([{"id": "b", "body": "x"}])
    w2.close()  # reconcile: a/v2 hash differs from the indexed v1
    assert sorted(_status(outbox, "a")) == sorted([JobStatus.READY, JobStatus.DISCARDED])


def test_cancel_leaves_nothing_ready_and_absent_is_dropped(
    index: Index, outbox: SqliteEnrichmentStore
) -> None:
    w = _writer(index, outbox)
    w.add_batch([{"id": "a", "body": "x"}])
    w.cancel()
    assert outbox.list_by_status(JobStatus.READY) == []
    assert _status(outbox, "a") == [JobStatus.PENDING_COMMIT]
    outbox.reconcile(lambda i, d: None)
    assert _status(outbox, "a") == []


def test_delete_tombstones_after_commit(index: Index, outbox: SqliteEnrichmentStore) -> None:
    with _writer(index, outbox) as w:
        w.add_batch([{"id": "a", "body": "x"}])
    w = _writer(index, outbox)
    w.delete_document("a")
    assert outbox.deletion_generation("ix", "a") == 0
    w.close()
    assert outbox.deletion_generation("ix", "a") == 1
    assert _status(outbox, "a") == [JobStatus.CANCELLED]
    assert _count(index) == 0

    w = _writer(index, outbox)
    w.add_batch([{"id": "b", "body": "x"}])
    w.delete_batch(["b"])
    w.cancel()
    assert outbox.deletion_generation("ix", "b") == 0


def test_apply_changes_final_state_only(index: Index, outbox: SqliteEnrichmentStore) -> None:
    with _writer(index, outbox) as w:
        stats = w.apply_changes(
            [
                Change("add", {"id": "a", "body": "one"}),
                Change("update", {"id": "a", "body": "two"}),
                Change("add", {"id": "b", "body": "gone"}),
                Change("delete", doc_id="b"),
            ]
        )
    assert stats.deleted == 1
    assert [t.key.doc_id for t in outbox.list_by_status(JobStatus.READY)] == ["a"]
    assert outbox.deletion_generation("ix", "b") == 1
    with index.searcher() as s:
        assert s.document(id="a")["body"] == "two"


def test_dispatcher_notified_after_commit(index: Index, outbox: SqliteEnrichmentStore) -> None:
    seen: list[Any] = []
    w = _writer(index, outbox, dispatcher=LocalDispatcher(seen.append))
    w.add_batch([{"id": "a", "body": "x"}, {"id": "b", "body": "y"}])
    assert seen == []
    w.close()
    assert [(r.kind, r.document_ids) for r in seen] == [("dense", ("a", "b"))]


def test_dispatcher_failure_does_not_fail_commit(
    index: Index, outbox: SqliteEnrichmentStore
) -> None:
    def boom(_: Any) -> None:
        raise RuntimeError("x")

    with _writer(index, outbox, dispatcher=LocalDispatcher(boom)) as w:
        w.add_document(id="a", body="x")
    assert _count(index) == 1


def test_constructor_validation(index: Index, outbox: SqliteEnrichmentStore) -> None:
    with pytest.raises(ValueError, match="fields"):
        EnrichingBatchWriter(index, outbox, index_id="ix", fields=[])
    with pytest.raises(ValueError, match="nope"):
        EnrichingBatchWriter(index, outbox, index_id="ix", fields=["body"], hash_field="nope")
    w = _writer(index, outbox)
    with pytest.raises(TypeError):
        w.add_document()
    with pytest.raises(TypeError):
        w.update_document({"id": "a"}, body="x")


def test_sync_manager_writer_factory(tmp_path: Path) -> None:
    db = tmp_path / "src.db"
    con = sqlite3.connect(db)
    con.execute("create table items (id integer primary key, title text, ts integer)")
    con.executemany("insert into items values (?,?,?)", [(1, "alpha", 1), (2, "beta", 2)])
    con.commit()
    con.close()
    ds = Dataset(
        name="items",
        source_ref=SourceRef(
            "sql_table",
            {
                "connection": f"sqlite:///{db.as_posix()}",
                "table": "items",
                "id_field": "id",
                "incremental_field": "ts",
            },
        ),
        id_field="id",
        mapping=MappingSpec(
            (
                FieldMapping("id", role="id", required=True, options={"unique": True}),
                FieldMapping("title", role="text"),
            )
        ),
    )
    store = FileDatasetStore(tmp_path / "ds")
    store.save(ds)
    schema = ds.build_schema()
    schema.add("enr_hash", fields.STORED())
    index = RamStorage().create_index(schema)
    outbox = SqliteEnrichmentStore(tmp_path / "e.sqlite")
    manager = SyncManager(
        store,
        index,
        FileJobStore(tmp_path / "jobs"),
        FileCheckpointStore(tmp_path / "cp"),
        writer_factory=lambda ix, uid: EnrichingBatchWriter(
            ix, outbox, index_id="items", fields=["title"], unique_field=uid
        ),
    )
    run = manager.run("items", SyncMode.FULL)
    assert run.status is RunStatus.SUCCEEDED
    assert sorted(t.key.doc_id for t in outbox.list_by_status(JobStatus.READY)) == ["1", "2"]


def test_missing_unique_field_is_a_clear_error(index: Index, outbox: SqliteEnrichmentStore) -> None:
    w = _writer(index, outbox)
    with pytest.raises(ValueError, match="unique field 'id'"):
        w.add_batch([{"body": "no id"}])
    w.cancel()


def test_outbox_failure_after_commit_is_logged_and_retried(
    index: Index, outbox: SqliteEnrichmentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = _writer(index, outbox)
    w.add_batch([{"id": "a", "body": "hello"}])
    w.commit()
    w.delete_batch(["a"])

    def boom(*_a: Any, **_k: Any) -> int:
        raise sqlite3.OperationalError("database is locked")

    real = outbox.record_delete
    monkeypatch.setattr(outbox, "record_delete", boom)
    w.commit()  # index commit succeeded: no exception
    assert outbox.deletion_generation("ix", "a") == 0
    monkeypatch.setattr(outbox, "record_delete", real)
    w.commit()  # tombstone retried
    assert outbox.deletion_generation("ix", "a") == 1
    w.close()


def test_reconcile_failure_keeps_jobs_for_dispatch(
    index: Index, outbox: SqliteEnrichmentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []
    w = _writer(index, outbox, dispatcher=LocalDispatcher(seen.append))
    w.add_document(id="a", body="x")
    real = outbox.reconcile

    def boom(*_a: Any, **_k: Any) -> dict[str, int]:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(outbox, "reconcile", boom)
    w.commit()
    assert seen == []
    monkeypatch.setattr(outbox, "reconcile", real)
    w.commit()  # reconcile retried: the job from the first commit is dispatched
    assert [r.document_ids for r in seen] == [("a",)]
    w.close()


def test_reconcile_by_lookup_in_large_index_and_generations(
    index: Index, outbox: SqliteEnrichmentStore
) -> None:
    # 1 pending intent in 40 documents: the per-document lookup path (not the scan).
    with _writer(index, outbox) as w:
        w.add_batch([{"id": str(i), "body": f"text {i}"} for i in range(40)])
    with _writer(index, outbox) as w:
        w.update_batch([{"id": "3", "body": "changed"}])
    gens = sorted((t.key.generation, t.status) for t in outbox.list_by_status(JobStatus.READY)
                  if t.key.doc_id == "3")  # fmt: skip
    assert gens == [(1, JobStatus.READY), (2, JobStatus.READY)]
    # a document repeated in one batch gets increasing generations; only the last is indexed
    with _writer(index, outbox) as w:
        w.update_batch([{"id": "3", "body": "x"}, {"id": "3", "body": "y"}])
    by_gen = {t.key.generation: t.status for s in JobStatus for t in outbox.list_by_status(s)
              if t.key.doc_id == "3"}  # fmt: skip
    assert by_gen == {1: JobStatus.READY, 2: JobStatus.READY, 3: JobStatus.DISCARDED,
                      4: JobStatus.READY}  # fmt: skip
