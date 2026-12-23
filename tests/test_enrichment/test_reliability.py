"""Reliability of the enrichment layer: error categories, backoff, requeue, faults, model change."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.enrichment import (
    JobStatus,
    PermanentEnrichmentError,
    SqliteEnrichmentStore,
    SqliteVectorStore,
    TransientEnrichmentError,
    default_is_retryable,
)

from .test_runner import Env, FakeProvider


class Crash(BaseException):  # noqa: N818  (a process death is not an Exception)
    """Simulated worker crash: nothing in the runner may swallow it."""


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = Env(tmp_path)
    e.clock = Clock()  # type: ignore[attr-defined]
    e.outbox._clock = e.clock  # type: ignore[attr-defined]
    yield e
    e.app.close()


def _add(env: Env, **docs: str) -> None:
    with env.writer() as w:
        w.add_batch([{"id": k, "body": v} for k, v in docs.items()])


def _by(env: Env, status: JobStatus) -> list[Any]:
    return env.outbox.list_by_status(status)


class Boom(FakeProvider):
    def __init__(self, exc: Exception, times: int = 99) -> None:
        super().__init__()
        self.exc, self.times = exc, times

    def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        if self.times > 0:
            self.times -= 1
            raise self.exc
        return super().embed_batch(texts)


def test_classifier() -> None:
    assert default_is_retryable(TimeoutError())
    assert default_is_retryable(OSError())
    assert default_is_retryable(sqlite3.OperationalError("database is locked"))
    assert default_is_retryable(TransientEnrichmentError())
    assert not default_is_retryable(ValueError())
    assert not default_is_retryable(PermanentEnrichmentError())


def test_permanent_error_fails_at_once(env: Env) -> None:
    _add(env, a="alpha")
    stats = env.runner(Boom(ValueError("bad input"))).run_until_idle()
    assert stats["failed"] == 1
    assert stats["retried"] == 0
    (task,) = _by(env, JobStatus.FAILED)
    assert task.attempts == 1
    assert "bad input" in task.last_error


def test_custom_classifier(env: Env) -> None:
    _add(env, a="alpha")
    runner = env.runner(Boom(RuntimeError("x")), is_retryable=lambda e: False)
    assert runner.run_until_idle()["failed"] == 1


def test_bad_document_does_not_fail_its_batch(env: Env) -> None:
    class Picky(FakeProvider):
        def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
            if any("bad" in t for t in texts):
                raise ValueError("bad text")
            return super().embed_batch(texts)

    _add(env, a="alpha", b="bad", c="gamma")
    stats = env.runner(Picky()).run_until_idle()
    assert (stats["done"], stats["failed"]) == (2, 1)
    assert [t.key.doc_id for t in _by(env, JobStatus.FAILED)] == ["b"]


def test_transient_error_backs_off_then_succeeds(env: Env) -> None:
    _add(env, a="alpha")
    runner = env.runner(Boom(TimeoutError("slow"), times=2), backoff_base=10.0, jitter=0.0)
    assert runner.run_once()["retried"] == 1
    (task,) = _by(env, JobStatus.READY)
    assert task.not_before == env.clock.now + 10  # type: ignore[attr-defined]
    assert runner.run_once()["claimed"] == 0  # still waiting
    env.clock.now += 10  # type: ignore[attr-defined]
    assert runner.run_once()["retried"] == 1  # second timeout: delay doubles
    (task,) = _by(env, JobStatus.READY)
    assert task.not_before == env.clock.now + 20  # type: ignore[attr-defined]
    env.clock.now += 20  # type: ignore[attr-defined]
    assert runner.run_once()["done"] == 1
    assert env.vectors.get("ix", "a", "dense") is not None


def test_max_attempts_then_requeue(env: Env) -> None:
    _add(env, a="alpha")
    stats = env.runner(Boom(TimeoutError("down")), max_attempts=2).run_until_idle()
    assert (stats["retried"], stats["failed"]) == (1, 1)
    (task,) = _by(env, JobStatus.FAILED)
    assert "down" in task.last_error
    assert env.outbox.requeue_failed("other") == 0
    assert env.outbox.requeue_failed("ix") == 1
    assert env.runner(max_attempts=2).run_until_idle()["done"] == 1
    assert not _by(env, JobStatus.FAILED)


def test_crash_looping_job_ends_failed(env: Env) -> None:
    _add(env, a="alpha")
    for _ in range(2):  # the worker dies each time it claims the job
        env.outbox.claim("w", 1, 5.0)
        env.clock.now += 10  # type: ignore[attr-defined]
    assert env.outbox.claim("w", 1, 5.0, max_attempts=2) == []
    (task,) = _by(env, JobStatus.FAILED)
    assert "max attempts" in task.last_error


def test_expired_lease_returns_to_ready(env: Env) -> None:
    _add(env, a="alpha")
    env.outbox.claim("dead", 1, 5.0)
    env.clock.now += 6  # type: ignore[attr-defined]
    assert env.outbox.reclaim_expired() == 1
    assert len(_by(env, JobStatus.READY)) == 1


def test_crash_between_embed_and_put(env: Env) -> None:
    _add(env, a="alpha")

    def crash(*a: Any, **k: Any) -> bool:
        raise Crash

    real, env.vectors.put = env.vectors.put, crash  # type: ignore[method-assign]
    with pytest.raises(Crash):
        env.runner(owner="w1", lease_seconds=5.0).run_once()
    env.vectors.put = real  # type: ignore[method-assign]
    assert env.vectors.get("ix", "a", "dense") is None
    env.clock.now += 6  # type: ignore[attr-defined]
    assert env.runner(owner="w2").run_until_idle()["done"] == 1
    assert len(_by(env, JobStatus.DONE)) == 1


def test_crash_between_put_and_complete(env: Env) -> None:
    _add(env, a="alpha")

    def crash(*a: Any, **k: Any) -> bool:
        raise Crash

    real, env.outbox.complete = env.outbox.complete, crash  # type: ignore[method-assign]
    with pytest.raises(Crash):
        env.runner(owner="w1", lease_seconds=5.0).run_once()
    env.outbox.complete = real  # type: ignore[method-assign]
    # The batch is one transaction: the vector rolls back with the unfinished job.
    assert env.vectors.get("ix", "a", "dense") is None
    env.clock.now += 6  # type: ignore[attr-defined]
    assert env.runner(owner="w2").run_until_idle()["done"] == 1
    assert env.vectors.get("ix", "a", "dense") is not None
    assert len(_by(env, JobStatus.DONE)) == 1


def test_crash_between_put_and_complete_separate_files(env: Env, tmp_path: Path) -> None:
    """Vectors in another file: no shared transaction, the vector stays written."""
    _add(env, a="alpha")
    env.vectors = SqliteVectorStore(tmp_path / "vectors.sqlite")

    def crash(*a: Any, **k: Any) -> bool:
        raise Crash

    real, env.outbox.complete = env.outbox.complete, crash  # type: ignore[method-assign]
    with pytest.raises(Crash):
        env.runner(owner="w1", lease_seconds=5.0).run_once()
    env.outbox.complete = real  # type: ignore[method-assign]
    first = env.vectors.get("ix", "a", "dense")
    assert first is not None  # written, job not done yet
    env.clock.now += 6  # type: ignore[attr-defined]
    assert env.runner(owner="w2").run_until_idle()["done"] == 1
    again = env.vectors.get("ix", "a", "dense")
    assert again is not None
    assert again.vector == first.vector  # idempotent replace


def test_duplicate_delivery(env: Env) -> None:
    _add(env, a="alpha")
    runner = env.runner()
    ids = runner.claim_ids()
    assert runner.process_ids(ids)["done"] == 1
    assert runner.process_ids(ids)["done"] == 0  # redelivered: no-op
    assert len(_by(env, JobStatus.DONE)) == 1


def test_sqlite_busy_on_put_is_retried(env: Env) -> None:
    _add(env, a="alpha")
    real = env.vectors.put
    calls = {"n": 0}

    def flaky(*a: Any, **k: Any) -> bool:
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **k)

    env.vectors.put = flaky  # type: ignore[method-assign]
    stats = env.runner().run_until_idle()
    assert (stats["retried"], stats["done"]) == (1, 1)
    assert len(_by(env, JobStatus.DONE)) == 1


def test_delete_during_processing_leaves_no_vector(env: Env) -> None:
    _add(env, a="alpha")

    class DeleteWhileEmbedding(FakeProvider):
        def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
            env.outbox.record_delete("ix", "a")
            return super().embed_batch(texts)

    stats = env.runner(DeleteWhileEmbedding()).run_until_idle()
    assert stats["done"] == 0
    rec = env.vectors.get("ix", "a", "dense")
    assert rec is None or rec.deleted
    assert not _by(env, JobStatus.DONE)


def test_old_database_is_migrated(tmp_path: Path) -> None:
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE enrichment_tasks (job_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "idem_key TEXT NOT NULL UNIQUE, index_id TEXT NOT NULL, doc_id TEXT NOT NULL, "
        "kind TEXT NOT NULL, generation INTEGER NOT NULL, model_revision TEXT NOT NULL, "
        "profile_version TEXT NOT NULL, content_hash TEXT NOT NULL, "
        "deletion_generation INTEGER NOT NULL, status TEXT NOT NULL, "
        "attempts INTEGER NOT NULL DEFAULT 0, lease_owner TEXT, lease_expires REAL, "
        "last_error TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL)"
    )
    con.execute(
        "INSERT INTO enrichment_tasks VALUES (1,'k','ix','a','dense',1,'','','h',0,'ready',"
        "0,NULL,NULL,NULL,1,1)"
    )
    con.commit()
    con.close()
    store = SqliteEnrichmentStore(db)
    SqliteEnrichmentStore(db)  # reopening is a no-op
    (task,) = store.claim("w")
    assert task.not_before is None
    assert sqlite3.connect(db).execute("PRAGMA user_version").fetchone()[0] == 1


def test_reprocess_after_model_change(env: Env) -> None:
    _add(env, a="alpha", b="beta")
    env.runner(model_id="m1").run_until_idle()
    assert env.vectors.get("ix", "a", "dense").model_id == "m1"  # type: ignore[union-attr]
    env.outbox.record_delete("ix", "b")
    assert env.outbox.reprocess("ix", "m2", limit=1) == 1  # batched
    assert env.outbox.reprocess("ix", "m2") == 0  # b was deleted, a already queued
    env.runner(model_id="m2").run_until_idle()
    rec = env.vectors.get("ix", "a", "dense")
    assert rec is not None
    assert (rec.model_id, rec.generation) == ("m2", 2)
    assert env.outbox.reprocess("ix", "m2") == 0  # resumable: nothing left


def test_reprocess_skips_deleted_batch(env: Env) -> None:
    """A LIMIT batch made only of deleted documents must not stall the requeue."""
    _add(env, a="alpha", b="beta")
    env.runner(model_id="m1").run_until_idle()
    env.outbox.record_delete("ix", "a")  # a comes first in job order
    assert env.outbox.reprocess("ix", "m2", limit=1) == 1  # b, not 0


def test_complete_error_fails_one_document_not_the_batch(env: Env) -> None:
    """A raising complete() retries that job; the rest of the batch still commits."""
    _add(env, a="alpha", b="beta")
    real = env.outbox.complete
    calls = {"n": 0}

    def flaky(job_id: int, owner: str) -> bool:
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("disk I/O error")
        return real(job_id, owner)

    env.outbox.complete = flaky  # type: ignore[method-assign]
    stats = env.runner().run_once()
    assert (stats["done"], stats["retried"]) == (1, 1)
    env.outbox.complete = real  # type: ignore[method-assign]
    assert env.runner().run_until_idle()["done"] == 1
    assert len(_by(env, JobStatus.DONE)) == 2
