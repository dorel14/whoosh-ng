"""Tests of the enrichment job model, outbox, vector store and dispatchers."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from pathlib import Path

import pytest

from whoosh_modern.backup import LocalDestination, SQLiteStore
from whoosh_modern.backup.restore import restore_index
from whoosh_modern.backup.snapshot import backup_index
from whoosh_modern.embeddings.protocol import EmbeddingProvider, embed_batch
from whoosh_modern.enrichment import (
    EnrichmentRequest,
    IllegalTransitionError,
    JobIdempotencyKey,
    JobStatus,
    LocalDispatcher,
    NoOpDispatcher,
    SqliteEnrichmentStore,
    SqliteVectorStore,
)
from whoosh_modern.enrichment.models import TRANSITIONS


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "enrichment.sqlite"


@pytest.fixture
def outbox(db: Path, clock: Clock) -> SqliteEnrichmentStore:
    return SqliteEnrichmentStore(db, clock)


@pytest.fixture
def vectors(db: Path) -> SqliteVectorStore:
    return SqliteVectorStore(db)


def key(doc: str = "d1", gen: int = 1, kind: str = "dense") -> JobIdempotencyKey:
    return JobIdempotencyKey("idx", doc, gen, kind, "m1", "p1")


def ready(outbox: SqliteEnrichmentStore, doc: str = "d1") -> int:
    task = outbox.enqueue(key(doc), "h")
    outbox.reconcile(lambda i, d: "h")
    return task.job_id


# --- state machine -------------------------------------------------------------------


def test_transition_table() -> None:
    assert JobStatus.READY.can_become(JobStatus.LEASED)
    assert not JobStatus.DONE.can_become(JobStatus.READY)
    assert not JobStatus.PENDING_COMMIT.can_become(JobStatus.LEASED)
    assert {s for s in JobStatus if s.terminal} == {
        JobStatus.DONE,
        JobStatus.DISCARDED,
        JobStatus.CANCELLED,
    }
    assert set(TRANSITIONS) == set(JobStatus)


def test_illegal_retry(outbox: SqliteEnrichmentStore) -> None:
    job = ready(outbox)
    with pytest.raises(IllegalTransitionError):
        outbox.retry(job)  # READY is not FAILED
    with pytest.raises(KeyError):
        outbox.retry(999)


def test_failed_then_explicit_retry(outbox: SqliteEnrichmentStore) -> None:
    job = ready(outbox)
    (t,) = outbox.claim("w1")
    assert outbox.fail(t.job_id, "w1", "boom", retry=False)
    assert outbox.get(job).status is JobStatus.FAILED
    outbox.retry(job)
    assert outbox.get(job).status is JobStatus.READY


# --- reconciliation (binding A) -------------------------------------------------------


def test_reconcile_cases(outbox: SqliteEnrichmentStore) -> None:
    gone = outbox.enqueue(key("gone"), "h1")
    same = outbox.enqueue(key("same"), "h2")
    diff = outbox.enqueue(key("diff"), "h3")
    hashes = {"same": "h2", "diff": "OLD"}
    counts = outbox.reconcile(lambda i, d: hashes.get(d))
    assert counts == {"dropped": 1, "ready": 1, "discarded": 1}
    assert outbox.get(gone.job_id) is None
    assert outbox.get(same.job_id).status is JobStatus.READY
    assert outbox.get(diff.job_id).status is JobStatus.DISCARDED
    assert outbox.reconcile(lambda i, d: None) == {"dropped": 0, "ready": 0, "discarded": 0}


def test_delete_tombstone_and_generation(outbox: SqliteEnrichmentStore) -> None:
    job = ready(outbox)
    assert outbox.deletion_generation("idx", "d1") == 0
    assert outbox.record_delete("idx", "d1") == 1
    assert outbox.get(job).status is JobStatus.CANCELLED
    assert outbox.record_delete("idx", "d1") == 2
    new = outbox.enqueue(key("d1", gen=2), "h")
    assert new.deletion_generation == 2


def test_delete_during_processing_cancels_completion(outbox: SqliteEnrichmentStore) -> None:
    ready(outbox)
    (t,) = outbox.claim("w1")
    outbox.record_delete("idx", "d1")
    assert outbox.get(t.job_id).status is JobStatus.CANCELLED
    assert not outbox.complete(t.job_id, "w1")


# --- leases and idempotency -----------------------------------------------------------


def test_idempotent_enqueue(outbox: SqliteEnrichmentStore) -> None:
    a = outbox.enqueue(key(), "h")
    b = outbox.enqueue(key(), "other")
    assert a.job_id == b.job_id
    assert b.content_hash == "h"
    assert outbox.enqueue(key(gen=2), "h").job_id != a.job_id


def test_claim_complete(outbox: SqliteEnrichmentStore) -> None:
    ready(outbox, "a")
    ready(outbox, "b")
    (t,) = outbox.claim("w1", limit=1)
    assert t.status is JobStatus.LEASED
    assert t.lease
    assert t.lease.owner == "w1"
    assert len(outbox.claim("w2", limit=5)) == 1  # only the other one is left
    assert not outbox.complete(t.job_id, "intruder")
    assert outbox.complete(t.job_id, "w1")
    assert outbox.get(t.job_id).status is JobStatus.DONE
    assert not outbox.complete(t.job_id, "w1")


def test_lease_expiry_and_reclaim(outbox: SqliteEnrichmentStore, clock: Clock) -> None:
    ready(outbox)
    (t,) = outbox.claim("w1", lease_seconds=10)
    assert outbox.claim("w2") == []  # lease still valid
    clock.t += 11
    assert not outbox.complete(t.job_id, "w1")  # expired
    (again,) = outbox.claim("w2")
    assert again.job_id == t.job_id
    assert again.attempts == 2
    assert not outbox.complete(t.job_id, "w1")  # stale worker
    assert outbox.complete(t.job_id, "w2")
    assert [a[1] for a in outbox.attempts(t.job_id)] == ["w1", "w2"]
    assert outbox.attempts(t.job_id)[0][2] == "lease expired"


def test_reclaim_expired_counts(outbox: SqliteEnrichmentStore, clock: Clock) -> None:
    ready(outbox)
    outbox.claim("w1", lease_seconds=5)
    clock.t += 6
    assert outbox.reclaim_expired() == 1
    assert outbox.reclaim_expired() == 0


def test_fail_retry_releases(outbox: SqliteEnrichmentStore) -> None:
    ready(outbox)
    (t,) = outbox.claim("w1")
    assert outbox.fail(t.job_id, "w1", "net")
    task = outbox.get(t.job_id)
    assert task.status is JobStatus.READY
    assert task.last_error == "net"


# --- vector store (binding B) ---------------------------------------------------------


def test_vector_seq_tombstone_watermark(vectors: SqliteVectorStore) -> None:
    assert vectors.current_seq() == 0
    assert vectors.put("i", "a", "dense", 1, "m", [1.0, 2.0])
    assert vectors.put("i", "b", "dense", 1, "m", [3.0, 4.0])
    mark = vectors.current_seq()
    assert mark == 2
    assert vectors.put("i", "a", "dense", 2, "m", [5.0, 6.0])
    seq = vectors.delete("i", "b", "dense", 1)
    events = list(vectors.iter_changes(mark))
    assert [(e.doc_id, e.deleted) for e in events] == [("a", False), ("b", True)]
    assert events[1].seq == seq == vectors.current_seq()
    assert events[0].vector == (5.0, 6.0)
    assert list(vectors.iter_changes(seq)) == []
    # full snapshot = latest state per key
    assert [(e.doc_id, e.deleted) for e in vectors.iter_changes(0)] == [("a", False), ("b", True)]


def test_vector_stale_and_resurrection(vectors: SqliteVectorStore) -> None:
    assert vectors.put("i", "a", "dense", 2, "m", [1.0, 1.0])
    assert not vectors.put("i", "a", "dense", 1, "m", [9.0, 9.0])  # stale worker
    assert vectors.put("i", "a", "dense", 2, "m", [2.0, 2.0])  # idempotent replace
    vectors.delete("i", "a", "dense", 2)
    assert not vectors.put("i", "a", "dense", 2, "m", [3.0, 3.0])  # late result after delete
    assert vectors.put("i", "a", "dense", 3, "m", [4.0, 4.0])  # re-added document
    assert vectors.get("i", "a", "dense").vector == (4.0, 4.0)
    assert vectors.delete("i", "a", "dense", 2) == 0  # stale delete refused
    assert vectors.get("i", "a", "dense").vector == (4.0, 4.0)
    assert vectors.get("i", "zz", "dense") is None


def test_vector_dimension_validation(vectors: SqliteVectorStore) -> None:
    vectors.put("i", "a", "dense", 1, "m", [1.0, 2.0])
    with pytest.raises(ValueError, match="dimensions"):
        vectors.put("i", "b", "dense", 1, "m", [1.0])
    with pytest.raises(ValueError, match="empty"):
        vectors.put("i", "b", "dense", 1, "m", [])
    assert vectors.put("i", "b", "dense", 1, "other-model", [1.0])


def test_has_generation_is_per_kind(outbox: SqliteEnrichmentStore) -> None:
    outbox.enqueue(key(kind="dense"), "h")
    assert outbox.has_generation("idx", "d1", "dense", 1)
    assert not outbox.has_generation("idx", "d1", "sparse", 1)


def test_find_orphans(vectors: SqliteVectorStore) -> None:
    vectors.put("i", "a", "dense", 1, "m", [1.0])
    vectors.put("i", "b", "dense", 2, "m", [1.0])
    vectors.delete("i", "c", "dense", 1)
    orphans = vectors.find_orphans(lambda i, d, k, g: (d, g) == ("a", 1))
    assert [o.doc_id for o in orphans] == ["b"]


# --- threads --------------------------------------------------------------------------


def test_concurrent_threads(outbox: SqliteEnrichmentStore, vectors: SqliteVectorStore) -> None:
    for n in range(20):
        ready(outbox, f"d{n}")
    claimed: list[int] = []
    errors: list[BaseException] = []

    def work(w: int) -> None:
        try:
            for n in range(10):
                vectors.put("i", f"w{w}-{n}", "dense", 1, "m", [float(n)])
            while batch := outbox.claim(f"w{w}", limit=2):
                claimed.extend(t.job_id for t in batch)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors
    assert sorted(claimed) == list(range(1, 21))  # each job claimed exactly once
    assert vectors.current_seq() == 40
    assert len({e.seq for e in vectors.iter_changes(0)}) == 40


# --- dispatchers ----------------------------------------------------------------------


def test_dispatchers() -> None:
    seen: list[str] = []

    async def handler(req: EnrichmentRequest) -> None:
        seen.append(req.request_id)
        if req.kind == "bad":
            raise RuntimeError

    async def run() -> None:
        noop = NoOpDispatcher()
        req = EnrichmentRequest("idx", ("a",), "dense")
        assert not (await noop.dispatch(req)).accepted
        assert await noop.get_status(req.request_id) is None
        local = LocalDispatcher(handler)
        assert (await local.dispatch(req)).accepted
        assert await local.get_status(req.request_id) is JobStatus.DONE
        bad = EnrichmentRequest("idx", ("a",), "bad")
        await local.dispatch(bad)
        assert await local.get_status(bad.request_id) is JobStatus.FAILED
        sync = LocalDispatcher(lambda r: None)
        await sync.dispatch(req)
        assert await sync.get_status(req.request_id) is JobStatus.DONE

    asyncio.run(run())
    assert len(seen) == 2


# --- embed_batch (binding F) ----------------------------------------------------------


class _Single:
    def embed(self, text: str) -> list[float]:
        return [float(len(text))]


class _Subclass(EmbeddingProvider):
    def embed(self, text: str) -> list[float]:
        return [float(len(text))]


def test_embed_batch_fallbacks() -> None:
    assert embed_batch(_Single(), ["a", "bb"]) == [[1.0], [2.0]]
    assert _Subclass().embed_batch(["a", "bb"]) == [[1.0], [2.0]]

    class Native(_Single):
        def embed_batch(self, texts):
            return [[9.0] for _ in texts]

    assert embed_batch(Native(), ["a"]) == [[9.0]]


# --- backup / restore (binding D) -----------------------------------------------------


def test_backup_restore_enrichment_sqlite(tmp_path: Path, db: Path) -> None:
    from whoosh.fields import ID, TEXT, Schema
    from whoosh.index import create_in

    index_dir = tmp_path / "index"
    index_dir.mkdir()
    ix = create_in(str(index_dir), Schema(id=ID(stored=True), body=TEXT))
    with ix.writer() as w:
        w.add_document(id="a", body="hello")

    outbox = SqliteEnrichmentStore(db)
    vectors = SqliteVectorStore(db)
    outbox.enqueue(key("a"), "h")
    vectors.put("idx", "a", "dense", 1, "m", [1.0, 2.0])

    def check(index_dir: Path, store_dir: Path, manifest) -> None:
        restored = SqliteVectorStore(store_dir / "enrichment.sqlite")
        if restored.find_orphans(lambda i, d, k, g: (d, g) == ("a", 1)):
            raise ValueError("vector refers to a missing generation")

    store = SQLiteStore("enrichment", db, check=check)
    dest = LocalDestination(tmp_path / "bk")
    manifest = backup_index(ix, dest, stores=[store])

    vectors.delete("idx", "a", "dense", 1)
    outbox.record_delete("idx", "a")
    restore_index(dest, manifest.backup_id, index_dir, stores=[store])

    assert SqliteVectorStore(db).get("idx", "a", "dense").vector == (1.0, 2.0)
    assert SqliteEnrichmentStore(db).deletion_generation("idx", "a") == 0
    con = sqlite3.connect(db)
    assert con.execute("pragma integrity_check").fetchone()[0] == "ok"
    con.close()


def test_shared_transaction_commits_once_and_isolates_failures(tmp_path: Path) -> None:
    """Calls inside shared_transaction are savepoints: a failing one rolls back alone."""
    from whoosh_modern.enrichment.sqlite_store import shared_transaction

    db = tmp_path / "e.sqlite"
    vectors = SqliteVectorStore(db)
    with shared_transaction(db):
        assert vectors.put("ix", "a", "dense", 1, "m", [1.0, 0.0])
        with pytest.raises(ValueError, match="dim"):
            vectors.put("ix", "b", "dense", 1, "m", [1.0])  # wrong dimensions
        assert SqliteVectorStore(db).get("ix", "a", "dense") is not None  # same transaction
    assert vectors.get("ix", "a", "dense") is not None
    assert vectors.get("ix", "b", "dense") is None

    def crash() -> None:
        with shared_transaction(db):
            vectors.put("ix", "c", "dense", 1, "m", [1.0, 0.0])
            raise RuntimeError("crash")

    with pytest.raises(RuntimeError):
        crash()
    assert vectors.get("ix", "c", "dense") is None  # whole block rolled back
