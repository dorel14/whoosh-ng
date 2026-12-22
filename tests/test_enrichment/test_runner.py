"""Tests of the local enrichment runner, refresh_vectors and backup (ENR-2)."""

from __future__ import annotations

import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields
from whoosh_modern import SearchApplication
from whoosh_modern.backup import LocalDestination, RestoreError
from whoosh_modern.enrichment import (
    EnrichingBatchWriter,
    EnrichmentRunner,
    JobStatus,
    LocalDispatcher,
    SqliteEnrichmentStore,
    SqliteVectorStore,
)
from whoosh_modern.middleware.storage import FileStorageProvider
from whoosh_modern.vector.numpy_provider import NumpyProvider

DIM = 4


class FakeProvider:
    """Deterministic provider: the vector depends on the first letter of the text."""

    dimension = DIM
    model_name = "fake"

    def __init__(self, dim: int = DIM, fail: int = 0) -> None:
        self.dim, self.fail, self.calls = dim, fail, 0

    def embed(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        v[(ord(text[0]) - ord("a")) % self.dim] = 1.0
        return v

    def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        self.calls += 1
        if self.fail > 0:
            self.fail -= 1
            raise RuntimeError("model down")
        return [self.embed(t) for t in texts]


class _Source:
    name = "empty"

    def __init__(self) -> None:
        self.schema = fields.Schema(
            id=fields.ID(stored=True, unique=True),
            body=fields.TEXT(stored=True),
            enr_hash=fields.STORED(),
        )

    def discover_schema(self) -> fields.Schema:
        return self.schema

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter(())

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        return iter(())

    def health_check(self) -> bool:
        return True


class Env:
    def __init__(self, root: Path, **app_kw: Any) -> None:
        self.db = root / "enrichment.sqlite"
        self.outbox = SqliteEnrichmentStore(self.db)
        self.vectors = SqliteVectorStore(self.db)
        self.provider = NumpyProvider()
        self.app = SearchApplication(
            source=_Source(),
            storage=FileStorageProvider(str(root / "index")),
            vector_provider=self.provider,
            vector_store=self.vectors,
            enrichment_index_id="ix",
            **app_kw,
        )
        self.app.build()

    def writer(self, **kw: Any) -> EnrichingBatchWriter:
        return EnrichingBatchWriter(
            self.app.index, self.outbox, index_id="ix", fields=["body"], **kw
        )

    def runner(self, provider: Any = None, **kw: Any) -> EnrichmentRunner:
        kw.setdefault("backoff_base", 0.0)  # retries run in the same drain
        return EnrichmentRunner(
            self.app.index, self.outbox, self.vectors, provider or FakeProvider(),
            index_id="ix", fields=["body"], **kw,
        )  # fmt: skip

    def ids(self, vec: Sequence[float]) -> list[str]:
        return [h.doc_id for h in self.provider.search(vec, k=10)]


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = Env(tmp_path)
    yield e
    e.app.close()


def _statuses(env: Env, doc_id: str) -> list[JobStatus]:
    return [
        t.status for s in JobStatus for t in env.outbox.list_by_status(s) if t.key.doc_id == doc_id
    ]


def test_end_to_end(env: Env) -> None:
    with env.writer() as w:
        w.add_batch([{"id": "a", "body": "alpha text"}, {"id": "b", "body": "beta text"}])
    assert len(env.app.search("alpha")) == 1  # lexical at once
    assert env.ids([1, 0, 0, 0]) == []  # no vector yet
    stats = env.runner().run_until_idle()
    assert stats["done"] == 2
    assert env.app.refresh_vectors() == 2
    assert env.ids([1, 0, 0, 0])[0] == "a"
    assert env.ids([0, 1, 0, 0])[0] == "b"
    hits = env.app.hybrid_search("alpha", query_vector=[1, 0, 0, 0])
    assert hits
    assert hits[0].doc_id == "a"
    assert env.app.refresh_vectors() == 0  # watermark


def test_local_dispatcher_triggers_runner(env: Env) -> None:
    runner = env.runner()
    with env.writer(dispatcher=LocalDispatcher(runner)) as w:
        w.add_document(id="a", body="alpha")
    assert _statuses(env, "a") == [JobStatus.DONE]


def test_stale_job_discarded_after_update(env: Env) -> None:
    w = env.writer()
    w.add_document(id="a", body="alpha one")
    w.commit()
    w.update_document(id="a", body="beta two")
    w.close()
    stats = env.runner().run_until_idle()
    assert stats["stale"] == 1
    assert stats["done"] == 1
    env.app.refresh_vectors()
    assert env.ids([0, 1, 0, 0]) == ["a"]


def test_stale_when_index_changed_behind_job(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    with env.writer() as w2:  # second write, jobs of the first not yet run
        w2.update_document(id="a", body="beta")
    stats = env.runner(batch_size=1).run_until_idle()
    assert stats["stale"] == 1
    assert len(env.outbox.list_by_status(JobStatus.DISCARDED)) == 1


def test_delete_propagates(env: Env) -> None:
    with env.writer() as w:
        w.add_batch([{"id": "a", "body": "alpha"}, {"id": "b", "body": "beta"}])
    runner = env.runner()
    runner.run_until_idle()
    env.app.refresh_vectors()
    assert sorted(env.ids([1, 1, 0, 0])) == ["a", "b"]
    with env.writer() as w:
        w.delete_document("a")
    assert runner.run_once()["deleted"] == 1
    assert runner.run_once()["deleted"] == 0  # idempotent
    env.app.refresh_vectors()
    assert env.ids([1, 1, 0, 0]) == ["b"]
    with env.writer() as w:  # re-added: the vector comes back
        w.add_document(id="a", body="alpha again")
    runner.run_until_idle()
    env.app.refresh_vectors()
    assert sorted(env.ids([1, 1, 0, 0])) == ["a", "b"]


def test_lease_expiry_reclaimed_by_second_runner(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    (task,) = env.outbox.claim("dead-worker", 1, lease_seconds=0.01)
    time.sleep(0.05)
    stats = env.runner(owner="second").run_until_idle()
    assert stats["done"] == 1
    assert _statuses(env, "a") == [JobStatus.DONE]
    assert not env.outbox.complete(task.job_id, "dead-worker")


def test_embedding_failure_retried_then_failed(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    provider = FakeProvider(fail=1)
    stats = env.runner(provider).run_until_idle()
    assert stats["retried"] == 1
    assert stats["done"] == 1
    with env.writer() as w:
        w.add_document(id="b", body="beta")
    stats = env.runner(FakeProvider(fail=99), max_attempts=2).run_until_idle()
    assert stats["retried"] == 1
    assert stats["failed"] == 1
    (task,) = env.outbox.list_by_status(JobStatus.FAILED)
    assert task.attempts == 2
    assert "model down" in (task.last_error or "")


def test_document_missing_from_index_is_discarded(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    with env.app.index.writer() as iw:  # removed behind the outbox's back
        iw.delete_by_term("id", "a")
    stats = env.runner().run_until_idle()
    assert stats["failed"] == 0
    assert stats["stale"] == 1
    assert _statuses(env, "a") == [JobStatus.DISCARDED]


def test_dimension_mismatch_fails_job(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    p = FakeProvider(dim=3)
    p.dimension = DIM  # claims 4, returns 3
    stats = env.runner(p).run_until_idle()
    assert stats["failed"] == 1
    assert stats["done"] == 0
    assert env.vectors.get("ix", "a", "dense") is None


def test_provider_without_embed_batch(env: Env) -> None:
    class Single:
        def embed(self, text: str) -> list[float]:
            return [1.0, 0.0, 0.0, 0.0]

    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    assert env.runner(Single()).run_until_idle()["done"] == 1


def test_force_refresh_reloads_everything(env: Env) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    assert env.app.refresh_vectors() == 1
    env.provider.remove(["a"])  # simulate a lost provider state
    assert env.app.refresh_vectors() == 0
    assert env.ids([1, 0, 0, 0]) == []
    assert env.app.refresh_vectors(force=True) == 1
    assert env.ids([1, 0, 0, 0]) == ["a"]


def test_provider_error_keeps_events_for_next_refresh(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    real = env.provider.add

    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("provider down")

    monkeypatch.setattr(env.provider, "add", boom)
    with pytest.raises(RuntimeError):
        env.app.refresh_vectors()
    monkeypatch.setattr(env.provider, "add", real)
    assert env.app.refresh_vectors() == 1  # replayed, not lost
    assert env.ids([1, 0, 0, 0]) == ["a"]


def test_provider_error_on_delete_keeps_the_delete(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    env.app.refresh_vectors()
    with env.writer() as w:
        w.delete_document("a")
    env.runner().run_until_idle()
    real = env.provider.remove

    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("provider down")

    monkeypatch.setattr(env.provider, "remove", boom)
    with pytest.raises(RuntimeError):
        env.app.refresh_vectors()
    monkeypatch.setattr(env.provider, "remove", real)
    assert env.app.refresh_vectors() == 1  # the delete is replayed
    assert env.ids([1, 0, 0, 0]) == []


def test_second_instance_has_own_watermark(env: Env, tmp_path: Path) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    other = NumpyProvider()
    app2 = SearchApplication(
        source=_Source(), storage=FileStorageProvider(str(tmp_path / "index")),
        vector_provider=other, vector_store=env.vectors, enrichment_index_id="ix",
    )  # fmt: skip
    app2.build()
    assert [h.doc_id for h in other.search([1, 0, 0, 0], k=3)] == ["a"]  # loaded at build
    app2.close()


def test_periodic_refresh_stops_on_close(tmp_path: Path) -> None:
    e = Env(tmp_path, vector_refresh_interval=0.05)
    thread = e.app._refresh_thread
    assert thread is not None
    assert thread.is_alive()
    with e.writer() as w:
        w.add_document(id="a", body="alpha")
    e.runner().run_until_idle()
    for _ in range(100):
        if e.ids([1, 0, 0, 0]):
            break
        time.sleep(0.05)
    assert e.ids([1, 0, 0, 0]) == ["a"]
    e.app.close()
    assert not thread.is_alive()


def test_backup_restore_includes_enrichment(env: Env, tmp_path: Path) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    dest = LocalDestination(tmp_path / "arch")
    manifest = env.app.backup(dest)
    assert any(s.name == "enrichment" for s in manifest.stores)
    with env.writer() as w:  # post-backup state, must vanish on restore
        w.add_document(id="b", body="beta")
    env.runner().run_until_idle()
    env.app.restore(manifest.backup_id, dest)
    assert env.ids([1, 1, 0, 0]) == ["a"]
    assert env.vectors.get("ix", "b", "dense") is None


def test_restore_refuses_orphan_vectors(env: Env, tmp_path: Path) -> None:
    with env.writer() as w:
        w.add_document(id="a", body="alpha")
    env.runner().run_until_idle()
    env.vectors.put("ix", "ghost", "dense", 1, "fake", [1.0, 0, 0, 0])  # no such document
    dest = LocalDestination(tmp_path / "arch")
    manifest = env.app.backup(dest)
    with pytest.raises(RestoreError, match="ghost"):
        env.app.restore(manifest.backup_id, dest)
