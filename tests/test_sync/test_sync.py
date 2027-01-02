"""Tests for the synchronization manager (DSM-7)."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh_modern.data_sources.changes import Change
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import (
    Dataset,
    FieldMapping,
    FileDatasetStore,
    MappingSpec,
    SourceRef,
)
from whoosh_modern.sync import (
    FileJobStore,
    JobStore,
    RowRejectedError,
    RunStatus,
    SyncError,
    SyncJob,
    SyncManager,
    SyncMode,
    SyncTrigger,
    to_index_change,
)
from whoosh_modern.sync.bridge import DocumentMapper


def _mapping(**price: Any) -> MappingSpec:
    return MappingSpec(
        (
            FieldMapping("id", role="id", required=True, options={"unique": True}),
            FieldMapping("title", role="text"),
            FieldMapping("price", role="numeric", convert="float", **price),
        )
    )


def _make_db(path: Path) -> str:
    con = sqlite3.connect(path)
    con.execute("create table items (id integer primary key, title text, price real, ts integer)")
    con.executemany(
        "insert into items values (?,?,?,?)",
        [(1, "alpha", 1.5, 1), (2, "beta", 2.5, 2), (3, "gamma", 3.5, 3)],
    )
    con.commit()
    con.close()
    return f"sqlite:///{path.as_posix()}"


def _dataset(url: str, mapping: MappingSpec | None = None) -> Dataset:
    return Dataset(
        name="items",
        source_ref=SourceRef(
            "sql_table",
            {"connection": url, "table": "items", "id_field": "id", "incremental_field": "ts"},
        ),
        id_field="id",
        mapping=mapping or _mapping(),
    )


class _Env:
    def __init__(self, tmp_path: Path, ds: Dataset, registry: Any = None) -> None:
        self.ds = ds
        self.datasets = FileDatasetStore(tmp_path / "ds")
        self.datasets.save(ds)
        self.index = RamStorage().create_index(ds.build_schema())
        self.jobs = FileJobStore(tmp_path / "jobs")
        self.checkpoints = FileCheckpointStore(tmp_path / "cp")
        self.manager = SyncManager(
            self.datasets, self.index, self.jobs, self.checkpoints, registry=registry
        )

    def titles(self) -> set[str]:
        with self.index.searcher() as s:
            return {d["title"] for d in s.documents()}


@pytest.fixture
def db(tmp_path: Path) -> str:
    return _make_db(tmp_path / "src.db")


@pytest.fixture
def env(tmp_path: Path, db: str) -> _Env:
    return _Env(tmp_path, _dataset(db))


def _sql(db: str, statement: str, *args: Any) -> None:
    con = sqlite3.connect(db.removeprefix("sqlite:///"))
    con.execute(statement, args)
    con.commit()
    con.close()


class _FakeSource:
    """Duck-typed source with change events."""

    def __init__(self, events: list[Change], fail: bool = False) -> None:
        self.events = events
        self.fail = fail
        self.checkpoint = None

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        for e in self.events:
            if e.kind == "upsert" and e.document is not None:
                yield e.document

    def iter_change_events(self, since: Any) -> Iterator[Change]:
        yield from self.events
        if self.fail:
            raise RuntimeError("boom postgresql://bob:hunter2@db/app")


class _Registry:
    def __init__(self, source: Any) -> None:
        self.source = source
        self.configs: list[Any] = []

    def create(self, config: Any) -> Any:
        self.configs.append(config)
        return self.source


def test_full_sync_counts_and_indexes(env: _Env) -> None:
    run = env.manager.run("items", SyncMode.FULL)
    assert run.status is RunStatus.SUCCEEDED
    assert run.counters.read == 3
    assert run.counters.created == 3
    assert run.counters.updated == 0
    assert env.titles() == {"alpha", "beta", "gamma"}
    again = env.manager.run("items", "full")
    assert again.counters.created == 0
    assert again.counters.updated == 3
    assert env.index.doc_count() == 3


def test_incremental_after_changes(env: _Env, db: str) -> None:
    first = env.manager.run("items")
    assert first.counters.created == 3
    assert first.checkpoint_saved
    assert env.checkpoints.load("items") is not None
    _sql(db, "insert into items values (4,'delta',4.5,4)")
    _sql(db, "update items set title='BETA', ts=5 where id=2")
    run = env.manager.run("items", SyncMode.INCREMENTAL)
    assert run.counters.read == 2
    assert run.counters.created == 1
    assert run.counters.updated == 1
    assert env.titles() == {"alpha", "BETA", "gamma", "delta"}
    idle = env.manager.run("items")
    assert idle.counters.read == 0
    assert idle.status is RunStatus.SUCCEEDED


def test_absent_docs_are_not_deleted(env: _Env, db: str) -> None:
    env.manager.run("items", "full")
    _sql(db, "delete from items where id=1")
    env.manager.run("items", "full")
    env.manager.run("items", "incremental")
    assert "alpha" in env.titles()
    assert env.index.doc_count() == 3


def test_explicit_delete_events_delete(tmp_path: Path, db: str) -> None:
    events = [
        Change.upsert({"id": 1, "title": "a", "price": 1}),
        Change.upsert({"id": 2, "title": "b", "price": 2}),
    ]
    reg = _Registry(_FakeSource(events))
    e = _Env(tmp_path, _dataset(db), reg)
    e.manager.run("items")
    assert e.titles() == {"a", "b"}
    reg.source = _FakeSource([Change.delete(1)])
    run = e.manager.run("items")
    assert run.counters.deleted == 1
    assert e.titles() == {"b"}


def test_checkpoint_only_after_commit(env: _Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from whoosh_modern.indexing.batch_writer import BatchIndexWriter

    def boom(self: Any) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(BatchIndexWriter, "close", boom)
    run = env.manager.run("items")
    assert run.status is RunStatus.FAILED
    assert env.checkpoints.load("items") is None
    assert not run.checkpoint_saved
    assert env.index.doc_count() == 0
    monkeypatch.undo()
    ok = env.manager.run("items")
    assert ok.status is RunStatus.SUCCEEDED
    assert env.index.doc_count() == 3


def test_full_clears_checkpoint(env: _Env) -> None:
    env.manager.run("items")
    assert env.checkpoints.load("items") is not None
    env.manager.run("items", "full")
    assert env.checkpoints.load("items") is None


def test_history_persisted_and_listed(env: _Env, tmp_path: Path) -> None:
    env.manager.run("items", "full")
    env.manager.run("items")
    runs = env.manager.history("items")
    assert [r.mode for r in runs] == [SyncMode.INCREMENTAL, SyncMode.FULL]
    reopened = FileJobStore(tmp_path / "jobs")
    assert isinstance(reopened, JobStore)
    assert len(reopened.list_runs("items", 1)) == 1
    assert reopened.list_runs("items")[1].counters.created == 3
    assert reopened.list_runs("items", 0) == []


def test_history_is_bounded(tmp_path: Path) -> None:
    store = FileJobStore(tmp_path, history_limit=2)
    from whoosh_modern.sync import SyncRun

    for i in range(4):
        store.save_run(SyncRun(run_id=f"r{i}", dataset="d", mode=SyncMode.FULL))
    assert [r.run_id for r in store.list_runs("d")] == ["r3", "r2"]


def test_concurrent_run_refused(tmp_path: Path, db: str) -> None:
    gate, entered = threading.Event(), threading.Event()

    class Slow(_FakeSource):
        def iter_documents(self) -> Iterator[dict[str, Any]]:
            entered.set()
            gate.wait(5)
            yield {"id": 1, "title": "a", "price": 1}

    e = _Env(tmp_path, _dataset(db), _Registry(Slow([])))
    out: list[Any] = []
    t = threading.Thread(target=lambda: out.append(e.manager.run("items", "full")))
    t.start()
    assert entered.wait(5)
    with pytest.raises(SyncError, match="already"):
        e.manager.run("items", "full")
    gate.set()
    t.join(10)
    assert out[0].status is RunStatus.SUCCEEDED
    assert e.manager.run("items", "full").status is RunStatus.SUCCEEDED


def test_unknown_dataset_and_incremental_unsupported(tmp_path: Path, db: str) -> None:
    class Plain:
        def iter_documents(self) -> Iterator[dict[str, Any]]:
            yield {"id": 1, "title": "a", "price": 1}

    e = _Env(tmp_path, _dataset(db), _Registry(Plain()))
    with pytest.raises(SyncError, match="unknown dataset"):
        e.manager.run("nope")
    run = e.manager.run("items", "incremental")
    assert run.status is RunStatus.FAILED
    assert "full" in run.error_samples[0]


def test_incremental_without_incremental_field_fails(tmp_path: Path, db: str) -> None:
    ds = _dataset(db)
    options = {k: v for k, v in ds.source_ref.options.items() if k != "incremental_field"}
    ds = Dataset(
        name=ds.name,
        source_ref=SourceRef("sql_table", options),
        id_field="id",
        mapping=ds.mapping,
    )
    e = _Env(tmp_path, ds)
    run = e.manager.run("items", "incremental")
    assert run.status is RunStatus.FAILED  # not an empty "succeeded" run
    assert "incremental_field" in run.error_samples[0]
    assert e.manager.run("items", "full").counters.read == 3


def test_error_samples_redacted_and_bounded(tmp_path: Path, db: str, monkeypatch: Any) -> None:
    monkeypatch.setenv("SYNC_TEST_PW", "s3cretvalue")
    ds = _dataset(db)
    ds = Dataset(
        name=ds.name,
        source_ref=SourceRef("fake", {"password": "env:SYNC_TEST_PW"}),
        id_field="id",
        mapping=ds.mapping,
    )
    src = _FakeSource([Change.upsert({"id": 1, "title": "a", "price": 1})], fail=True)
    reg = _Registry(src)
    e = _Env(tmp_path, ds, reg)
    run = e.manager.run("items")
    assert run.status is RunStatus.FAILED
    text = " ".join(run.error_samples)
    assert "hunter2" not in text
    assert "s3cretvalue" not in text
    assert reg.configs[0].options["password"] == "s3cretvalue"  # resolved at connect time only
    assert "s3cretvalue" not in e.jobs._runs_path("items").read_text(encoding="utf-8")


def test_bad_rows_make_a_partial_run(tmp_path: Path, db: str) -> None:
    mapping = _mapping(on_error="raise")
    events = [Change.upsert({"id": i, "title": "t", "price": "bad"}) for i in range(15)]
    events.append(Change.upsert({"id": 99, "title": "ok", "price": "2"}))
    e = _Env(tmp_path, _dataset(db, mapping), _Registry(_FakeSource(events)))
    run = e.manager.run("items")
    assert run.status is RunStatus.PARTIAL
    assert run.counters.errors == 15
    assert run.counters.created == 1
    assert len(run.error_samples) == 10


def test_scheduler_due_logic(env: _Env) -> None:
    now = datetime(2030, 1, 1, tzinfo=UTC)
    with pytest.raises(SyncError):
        env.manager.schedule("ghost", 60)
    with pytest.raises(ValueError, match="interval"):
        SyncJob("items", interval_seconds=0)
    job = env.manager.schedule("items", 60, "full")
    assert job.mode is SyncMode.FULL
    assert [j.dataset for j in env.manager.due(now)] == ["items"]
    runs = env.manager.run_due(now)
    assert len(runs) == 1
    assert runs[0].trigger is SyncTrigger.SCHEDULED
    assert env.manager.due(now + timedelta(seconds=30)) == []
    assert len(env.manager.due(now + timedelta(seconds=61))) == 1
    env.manager.schedule("items", 60, "full", enabled=False)
    assert env.manager.due(now + timedelta(days=1)) == []
    assert env.jobs.get_job("items") is not None
    assert env.jobs.delete_job("items")
    assert not env.jobs.delete_job("items")


def test_bridge_conversion() -> None:
    mapper = DocumentMapper(_mapping(), "id")
    ch = to_index_change(Change.upsert({"id": 7, "title": "x", "price": "1.5", "junk": 1}), mapper)
    assert ch.op == "update"
    assert ch.doc == {"id": "7", "title": "x", "price": 1.5}
    assert to_index_change(Change.delete(7), mapper).doc_id == "7"
    with pytest.raises(RowRejectedError):
        mapper.map_document({"title": "no id"})


def test_counters_follow_last_op_per_id(tmp_path: Path, db: str) -> None:
    first = [
        Change.upsert({"id": 1, "title": "a", "price": 1}),
        Change.upsert({"id": 2, "title": "b", "price": 2}),
    ]
    reg = _Registry(_FakeSource(first))
    e = _Env(tmp_path, _dataset(db), reg)
    e.manager.run("items")
    reg.source = _FakeSource(
        [
            Change.upsert({"id": 3, "title": "c", "price": 3}),  # new
            Change.upsert({"id": 2, "title": "b2", "price": 2}),
            Change.delete(2),  # last op on 2 is a delete
            Change.upsert({"id": 1, "title": "a2", "price": 1}),  # existing
        ]
    )
    run = e.manager.run("items")
    assert (run.counters.created, run.counters.updated, run.counters.deleted) == (1, 1, 1)
    assert e.titles() == {"a2", "c"}


def test_corrupt_files_do_not_break_listing(env: _Env) -> None:
    env.manager.schedule("items", 60)
    env.manager.run("items")
    bad_job = env.jobs.directory / "jobs" / "broken.json"
    bad_job.write_text("{not json", encoding="utf-8")
    assert [j.dataset for j in env.jobs.list_jobs()] == ["items"]
    runs = env.jobs.directory / "runs" / "items.json"
    runs.write_text("{not json", encoding="utf-8")
    assert env.jobs.list_runs("items") == []
    env.manager.run("items")
    assert len(env.jobs.list_runs("items")) == 1
    assert (runs.parent / "items.json.corrupt").exists()


def test_delete_dataset_forgets_everything(env: _Env) -> None:
    env.manager.run("items", "full")
    env.manager.schedule("items", 60)
    assert env.manager.delete_dataset("items")
    assert env.manager.history("items") == []
    assert env.manager.jobs.get_job("items") is None
    with pytest.raises(SyncError, match="unknown dataset"):
        env.manager.run("items")
    assert not env.manager.delete_dataset("items")
