"""SQLite implementations of the outbox and of the vector and sparse side stores.

All live in one file (``enrichment.sqlite``) so a single
:class:`whoosh_modern.backup.SQLiteStore` captures vectors, outbox and resume
state consistently. Each operation opens its own short connection and runs in
one ``BEGIN IMMEDIATE`` transaction, which makes the stores safe to share
between threads and processes.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from array import array
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from whoosh_modern.enrichment.models import (
    EnrichmentTask,
    IllegalTransitionError,
    JobIdempotencyKey,
    JobLease,
    JobStatus,
    QueueStatus,
    SparseRecord,
    VectorRecord,
)

__all__ = ["SqliteEnrichmentStore", "SqliteSparseStore", "SqliteVectorStore", "shared_transaction"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS enrichment_tasks (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    idem_key TEXT NOT NULL UNIQUE,
    index_id TEXT NOT NULL, doc_id TEXT NOT NULL, kind TEXT NOT NULL,
    generation INTEGER NOT NULL, model_revision TEXT NOT NULL, profile_version TEXT NOT NULL,
    content_hash TEXT NOT NULL, deletion_generation INTEGER NOT NULL,
    status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    lease_owner TEXT, lease_expires REAL, last_error TEXT, not_before REAL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tasks_status ON enrichment_tasks(status);
CREATE INDEX IF NOT EXISTS ix_tasks_doc ON enrichment_tasks(index_id, doc_id);
CREATE INDEX IF NOT EXISTS ix_tasks_kind ON enrichment_tasks(index_id, kind, status, job_id);
CREATE TABLE IF NOT EXISTS enrichment_attempts (
    job_id INTEGER NOT NULL, attempt INTEGER NOT NULL, owner TEXT NOT NULL,
    started_at REAL NOT NULL, finished_at REAL, error TEXT,
    PRIMARY KEY (job_id, attempt)
);
CREATE TABLE IF NOT EXISTS doc_tombstones (
    index_id TEXT NOT NULL, doc_id TEXT NOT NULL, generation INTEGER NOT NULL,
    PRIMARY KEY (index_id, doc_id)
);
CREATE TABLE IF NOT EXISTS vector_records (
    index_id TEXT NOT NULL, doc_id TEXT NOT NULL, kind TEXT NOT NULL,
    seq INTEGER NOT NULL, generation INTEGER NOT NULL, model_id TEXT NOT NULL,
    dims INTEGER NOT NULL, data BLOB,
    PRIMARY KEY (index_id, doc_id, kind)
);
CREATE INDEX IF NOT EXISTS ix_vectors_seq ON vector_records(seq);
CREATE TABLE IF NOT EXISTS sparse_records (
    index_id TEXT NOT NULL, doc_id TEXT NOT NULL, kind TEXT NOT NULL,
    generation INTEGER NOT NULL, model_id TEXT NOT NULL, data TEXT,
    PRIMARY KEY (index_id, doc_id, kind)
);
CREATE TABLE IF NOT EXISTS enrichment_paused (
    index_id TEXT NOT NULL, kind TEXT NOT NULL,  -- kind '' pauses every kind of the index
    PRIMARY KEY (index_id, kind)
);
CREATE TABLE IF NOT EXISTS store_meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""

_VERSION = 1  # schema version stored in ``PRAGMA user_version``
_CHUNK = 500  # ids per IN (...) query, well under SQLite's variable limit

_TASK_COLS = (
    "job_id, index_id, doc_id, kind, generation, model_revision, profile_version, "
    "content_hash, deletion_generation, status, attempts, lease_owner, lease_expires, last_error, "
    "not_before"
)


_SHARED = threading.local()  # path -> connection of the open shared_transaction


@contextmanager
def shared_transaction(path: str | Path) -> Iterator[None]:
    """Run every store call on ``path`` in this thread inside one transaction.

    Each call becomes a savepoint, so a failing call still rolls back alone,
    but the whole block commits once: one disk sync instead of one per call.
    A crash before the end rolls everything back, which is safe because every
    outbox operation is idempotent (leased jobs are reclaimed). Re-entrant.
    """
    key = str(Path(path).resolve())
    cons: dict[str, sqlite3.Connection] = _SHARED.__dict__.setdefault("cons", {})
    if key in cons:
        yield
        return
    con = sqlite3.connect(key, timeout=30.0, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
        cons[key] = con
        try:
            yield
        except BaseException:
            con.execute("ROLLBACK")
            raise
        finally:
            del cons[key]
        con.execute("COMMIT")
    finally:
        con.close()


class _SqliteBase:
    """Shared connection handling and schema creation."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path)
        self._key = str(self.path.resolve())  # shared_transaction key, resolved once
        self._clock = clock
        con = sqlite3.connect(self.path, timeout=30.0)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(_SCHEMA)
            self._migrate(con)
        finally:
            con.close()

    @staticmethod
    def _migrate(con: sqlite3.Connection) -> None:
        """Forward migration, versioned by ``PRAGMA user_version`` (1: ``not_before``)."""
        if con.execute("PRAGMA user_version").fetchone()[0] >= _VERSION:
            return
        cols = {r[1] for r in con.execute("PRAGMA table_info(enrichment_tasks)")}
        if "not_before" not in cols:
            # the other store of the file may win the race
            with contextlib.suppress(sqlite3.OperationalError):
                con.execute("ALTER TABLE enrichment_tasks ADD COLUMN not_before REAL")
        con.execute(f"PRAGMA user_version={_VERSION}")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        shared = _SHARED.__dict__.get("cons", {}).get(self._key)
        if shared is not None:
            shared.execute("SAVEPOINT op")
            try:
                yield shared
            except BaseException:
                shared.execute("ROLLBACK TO op")
                shared.execute("RELEASE op")
                raise
            shared.execute("RELEASE op")
            return
        con = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")
        finally:
            con.close()


def _task(row: tuple) -> EnrichmentTask:
    (
        job_id,
        index_id,
        doc_id,
        kind,
        gen,
        rev,
        prof,
        chash,
        dgen,
        status,
        attempts,
        owner,
        exp,
        err,
        not_before,
    ) = row
    return EnrichmentTask(
        job_id=job_id,
        key=JobIdempotencyKey(index_id, doc_id, gen, kind, rev, prof),
        content_hash=chash,
        deletion_generation=dgen,
        status=JobStatus(status),
        attempts=attempts,
        lease=JobLease(job_id, owner, exp) if owner is not None else None,
        last_error=err,
        not_before=not_before,
    )


def _move(con: sqlite3.Connection, job_id: int, old: JobStatus, new: JobStatus, now: float) -> None:
    if not old.can_become(new):
        raise IllegalTransitionError(f"{old.value} -> {new.value}")
    con.execute(
        "UPDATE enrichment_tasks SET status=?, updated_at=?, lease_owner=NULL, lease_expires=NULL, "
        "not_before=NULL WHERE job_id=?",
        (new.value, now, job_id),
    )


class SqliteEnrichmentStore(_SqliteBase):
    """Outbox with reconciliation by ``content_hash``, tombstones and leases."""

    def _fetch(self, con: sqlite3.Connection, job_id: int) -> EnrichmentTask | None:
        row = con.execute(
            f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE job_id=?", (job_id,)
        ).fetchone()
        return _task(row) if row else None

    def get(self, job_id: int) -> EnrichmentTask | None:
        """Return a task, or None."""
        with self._tx() as con:
            return self._fetch(con, job_id)

    def list_by_status(self, status: JobStatus) -> list[EnrichmentTask]:
        """Return the tasks in ``status``, oldest first."""
        with self._tx() as con:
            rows = con.execute(
                f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=? ORDER BY job_id",
                (status.value,),
            ).fetchall()
        return [_task(r) for r in rows]

    def attempts(self, job_id: int) -> list[tuple[int, str, str | None]]:
        """Return ``(attempt, owner, error)`` for each attempt of a job."""
        with self._tx() as con:
            return con.execute(
                "SELECT attempt, owner, error FROM enrichment_attempts "
                "WHERE job_id=? ORDER BY attempt",
                (job_id,),
            ).fetchall()

    def deletion_generation(self, index_id: str, doc_id: str) -> int:
        """Return the document's deletion generation (0 if never deleted)."""
        with self._tx() as con:
            return self._dgen(con, index_id, doc_id)

    @staticmethod
    def _dgen(con: sqlite3.Connection, index_id: str, doc_id: str) -> int:
        row = con.execute(
            "SELECT generation FROM doc_tombstones WHERE index_id=? AND doc_id=?",
            (index_id, doc_id),
        ).fetchone()
        return row[0] if row else 0

    def _enqueue(
        self, con: sqlite3.Connection, key: JobIdempotencyKey, content_hash: str
    ) -> EnrichmentTask:
        row = con.execute(
            f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE idem_key=?", (str(key),)
        ).fetchone()
        if row:
            return _task(row)
        now = self._clock()
        cur = con.execute(
            "INSERT INTO enrichment_tasks (idem_key, index_id, doc_id, kind, generation, "
            "model_revision, profile_version, content_hash, deletion_generation, status, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(key), key.index_id, key.doc_id, key.kind, key.generation,
                key.model_revision, key.profile_version, content_hash,
                self._dgen(con, key.index_id, key.doc_id),
                JobStatus.PENDING_COMMIT.value, now, now,
            ),
        )  # fmt: skip
        task = self._fetch(con, cur.lastrowid or 0)
        assert task is not None
        return task

    def enqueue(self, key: JobIdempotencyKey, content_hash: str) -> EnrichmentTask:
        """Record a job as ``PENDING_COMMIT``; an existing key returns the existing task."""
        with self._tx() as con:
            return self._enqueue(con, key, content_hash)

    def enqueue_next(
        self,
        index_id: str,
        entries: Sequence[tuple[str, str, str]],
        model_revision: str = "",
        profile_version: str = "",
    ) -> list[int]:
        """Enqueue ``(doc_id, kind, content_hash)`` entries in one transaction.

        Each entry takes the next generation of its document and kind (1 for
        the first), so a document repeated in ``entries`` gets increasing ones.

        Returns:
            The job ids, in order.
        """
        now = self._clock()
        docs = sorted({e[0] for e in entries})
        gens: dict[tuple[str, str], int] = {}
        dgens: dict[str, int] = {}
        rows: list[tuple] = []
        with self._tx() as con:
            for i in range(0, len(docs), _CHUNK):
                part = docs[i : i + _CHUNK]
                marks = ",".join("?" * len(part))
                for d, k, g in con.execute(
                    "SELECT doc_id, kind, MAX(generation) FROM enrichment_tasks "
                    f"WHERE index_id=? AND doc_id IN ({marks}) GROUP BY doc_id, kind",
                    (index_id, *part),
                ):
                    gens[d, k] = g
                dgens.update(
                    con.execute(
                        "SELECT doc_id, generation FROM doc_tombstones "
                        f"WHERE index_id=? AND doc_id IN ({marks})",
                        (index_id, *part),
                    )
                )
            first = con.execute("SELECT COALESCE(MAX(job_id), 0) FROM enrichment_tasks").fetchone()[
                0
            ]
            for doc_id, kind, digest in entries:
                gen = gens[doc_id, kind] = gens.get((doc_id, kind), 0) + 1
                key = JobIdempotencyKey(
                    index_id, doc_id, gen, kind, model_revision, profile_version
                )
                rows.append(
                    (str(key), index_id, doc_id, kind, gen, model_revision, profile_version, digest,
                     dgens.get(doc_id, 0), JobStatus.PENDING_COMMIT.value, now, now)
                )  # fmt: skip
            # A fresh generation never collides with an existing idempotency key.
            con.executemany(
                "INSERT INTO enrichment_tasks (idem_key, index_id, doc_id, kind, generation, "
                "model_revision, profile_version, content_hash, deletion_generation, status, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            # Under the write lock the new rows are the ones above ``first``, in insertion order.
            return [r[0] for r in con.execute(
                "SELECT job_id FROM enrichment_tasks WHERE job_id>? ORDER BY job_id", (first,)
            )]  # fmt: skip

    def reconcile(
        self, indexed_hash: Callable[[str, str], str | None], index_id: str | None = None
    ) -> dict[str, int]:
        """Resolve every ``PENDING_COMMIT`` entry against the index.

        Args:
            indexed_hash: ``(index_id, doc_id) -> content_hash`` of the content
                actually indexed, or None when the document is absent.
            index_id: Only resolve the entries of this index (None: all). A
                writer must pass its own id, or it would drop the pending
                entries of other indexes sharing the outbox.

        Returns:
            Counts under ``dropped`` (document absent: the entry is deleted),
            ``ready`` (hash equal) and ``discarded`` (hash differs).
        """
        now = self._clock()
        counts = {"dropped": 0, "ready": 0, "discarded": 0}
        with self._tx() as con:
            rows = con.execute(
                "SELECT job_id, index_id, doc_id, content_hash FROM enrichment_tasks WHERE status=?"
                + ("" if index_id is None else " AND index_id=?"),
                (JobStatus.PENDING_COMMIT.value, *(() if index_id is None else (index_id,))),
            ).fetchall()
            dropped: list[tuple[int]] = []
            moves: dict[JobStatus, list[tuple]] = {JobStatus.READY: [], JobStatus.DISCARDED: []}
            for job_id, idx, doc_id, chash in rows:
                found = indexed_hash(idx, doc_id)
                if found is None:
                    dropped.append((job_id,))
                elif found == chash:
                    moves[JobStatus.READY].append((JobStatus.READY.value, now, job_id))
                else:
                    moves[JobStatus.DISCARDED].append((JobStatus.DISCARDED.value, now, job_id))
            con.executemany("DELETE FROM enrichment_tasks WHERE job_id=?", dropped)
            for new, params in moves.items():
                if not JobStatus.PENDING_COMMIT.can_become(new):
                    raise IllegalTransitionError(f"pending_commit -> {new.value}")
                con.executemany(
                    "UPDATE enrichment_tasks SET status=?, updated_at=?, lease_owner=NULL, "
                    "lease_expires=NULL WHERE job_id=?",
                    params,
                )
            counts["dropped"] = len(dropped)
            counts["ready"] = len(moves[JobStatus.READY])
            counts["discarded"] = len(moves[JobStatus.DISCARDED])
        return counts

    def record_delete(self, index_id: str, doc_id: str) -> int:
        """Write a tombstone and cancel the document's open jobs.

        Returns:
            The new deletion generation of the document.
        """
        now = self._clock()
        with self._tx() as con:
            gen = self._dgen(con, index_id, doc_id) + 1
            con.execute(
                "INSERT INTO doc_tombstones (index_id, doc_id, generation) VALUES (?,?,?) "
                "ON CONFLICT(index_id, doc_id) DO UPDATE SET generation=excluded.generation",
                (index_id, doc_id, gen),
            )
            rows = con.execute(
                f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE index_id=? AND doc_id=?",
                (index_id, doc_id),
            ).fetchall()
            for task in map(_task, rows):
                if task.status.can_become(JobStatus.CANCELLED):
                    _move(con, task.job_id, task.status, JobStatus.CANCELLED, now)
        return gen

    def deleted_docs(self, index_id: str) -> list[tuple[str, str, int]]:
        """Return ``(doc_id, kind, generation)`` of deleted documents with no later re-add.

        ``generation`` is the highest job generation seen for the document and
        kind: the generation a vector tombstone must carry to win over its vector.
        """
        with self._tx() as con:
            rows = con.execute(
                "SELECT k.doc_id, k.kind, MAX(k.generation) FROM doc_tombstones t "
                "JOIN enrichment_tasks k ON k.index_id=t.index_id AND k.doc_id=t.doc_id "
                "WHERE t.index_id=? GROUP BY k.doc_id, k.kind "
                "HAVING MAX(k.deletion_generation) < MAX(t.generation)",
                (index_id,),
            ).fetchall()
        return [tuple(r) for r in rows]  # type: ignore[misc]

    def has_generation(self, index_id: str, doc_id: str, kind: str, generation: int) -> bool:
        """True when a job of that kind and generation was ever recorded for the document."""
        with self._tx() as con:
            row = con.execute(
                "SELECT 1 FROM enrichment_tasks "
                "WHERE index_id=? AND doc_id=? AND kind=? AND generation=?",
                (index_id, doc_id, kind, generation),
            ).fetchone()
        return row is not None

    def reclaim_expired(self, *, max_attempts: int | None = None) -> int:
        """Return jobs whose lease expired to ``READY``; return how many.

        Args:
            max_attempts: A job that already used this many attempts goes to
                ``FAILED`` instead (a poison job that keeps crashing its worker).
        """
        with self._tx() as con:
            return self._reclaim(con, self._clock(), max_attempts)

    def _reclaim(self, con: sqlite3.Connection, now: float, max_attempts: int | None = None) -> int:
        rows = con.execute(
            f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=? AND lease_expires<=?",
            (JobStatus.LEASED.value, now),
        ).fetchall()
        for task in map(_task, rows):
            con.execute(
                "UPDATE enrichment_attempts SET finished_at=?, error='lease expired' "
                "WHERE job_id=? AND attempt=?",
                (now, task.job_id, task.attempts),
            )
            if max_attempts is not None and task.attempts >= max_attempts:
                _move(con, task.job_id, task.status, JobStatus.FAILED, now)
                con.execute(
                    "UPDATE enrichment_tasks SET last_error=? WHERE job_id=?",
                    ("lease expired: max attempts reached", task.job_id),
                )
            else:
                _move(con, task.job_id, task.status, JobStatus.READY, now)
        return len(rows)

    def claim(
        self,
        owner: str,
        limit: int = 1,
        lease_seconds: float = 60.0,
        *,
        max_attempts: int | None = None,
        kind: str | None = None,
    ) -> list[EnrichmentTask]:
        """Lease up to ``limit`` ready jobs; expired leases are reclaimed first.

        ``kind`` restricts the claim to one kind (``dense``, ``sparse``).
        Paused queues (:meth:`pause`) are skipped; their jobs stay queued.

        A job waiting for its retry backoff (``not_before`` in the future) is
        skipped. ``max_attempts`` is passed to :meth:`reclaim_expired`.
        """
        now = self._clock()
        with self._tx() as con:
            self._reclaim(con, now, max_attempts)
            rows = con.execute(
                f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=? "
                "AND (not_before IS NULL OR not_before<=?) AND (? IS NULL OR kind=?) "
                "AND NOT EXISTS (SELECT 1 FROM enrichment_paused p WHERE "
                "p.index_id=enrichment_tasks.index_id AND p.kind IN ('', enrichment_tasks.kind)) "
                "ORDER BY job_id LIMIT ?",
                (JobStatus.READY.value, now, kind, kind, limit),
            ).fetchall()
            out = []
            for task in map(_task, rows):
                con.execute(
                    "UPDATE enrichment_tasks SET status=?, attempts=attempts+1, lease_owner=?, "
                    "lease_expires=?, updated_at=? WHERE job_id=?",
                    (JobStatus.LEASED.value, owner, now + lease_seconds, now, task.job_id),
                )
                con.execute(
                    "INSERT INTO enrichment_attempts (job_id, attempt, owner, started_at) "
                    "VALUES (?,?,?,?)",
                    (task.job_id, task.attempts + 1, owner, now),
                )
                fresh = self._fetch(con, task.job_id)
                assert fresh is not None
                out.append(fresh)
        return out

    def _finish(
        self,
        job_id: int,
        owner: str,
        new: JobStatus,
        error: str | None,
        retry_after: float | None = None,
    ) -> bool:
        now = self._clock()
        with self._tx() as con:
            task = self._fetch(con, job_id)
            if (
                task is None
                or task.status is not JobStatus.LEASED
                or task.lease is None
                or task.lease.owner != owner
                or task.lease.expired(now)
            ):
                return False
            con.execute(
                "UPDATE enrichment_attempts SET finished_at=?, error=? "
                "WHERE job_id=? AND attempt=?",
                (now, error, job_id, task.attempts),
            )
            if new is JobStatus.DONE and (
                self._dgen(con, task.key.index_id, task.key.doc_id) != task.deletion_generation
            ):
                new = JobStatus.CANCELLED  # deleted while the worker ran
            _move(con, job_id, task.status, new, now)
            con.execute(
                "UPDATE enrichment_tasks SET last_error=?, not_before=? WHERE job_id=?",
                (
                    error,
                    now + retry_after if retry_after and new is JobStatus.READY else None,
                    job_id,
                ),
            )
            return new is not JobStatus.CANCELLED

    def complete(self, job_id: int, owner: str) -> bool:
        """Mark a leased job done; False when the lease is lost or the document was deleted."""
        return self._finish(job_id, owner, JobStatus.DONE, None)

    def discard(self, job_id: int, owner: str, reason: str) -> bool:
        """Mark a leased job ``DISCARDED`` (stale: the indexed content changed)."""
        return self._finish(job_id, owner, JobStatus.DISCARDED, reason)

    def fail(
        self,
        job_id: int,
        owner: str,
        error: str,
        *,
        retry: bool = True,
        retry_after: float | None = None,
    ) -> bool:
        """Release a leased job as ``READY`` (retry) or ``FAILED``.

        Args:
            job_id: The leased job.
            owner: The lease owner.
            error: Error text, kept in ``last_error`` and in the attempt row.
            retry: False sends the job to ``FAILED`` (permanent error or poison job).
            retry_after: Backoff in seconds before the job can be claimed again.
        """
        return self._finish(
            job_id, owner, JobStatus.READY if retry else JobStatus.FAILED, error, retry_after
        )

    def requeue_failed(
        self,
        index_id: str | None = None,
        *,
        job_ids: Sequence[int] | None = None,
        reset_attempts: bool = True,
    ) -> int:
        """Move ``FAILED`` jobs back to ``READY`` (explicit retry of the dead letters).

        Args:
            index_id: Only the jobs of this index (None: all).
            job_ids: Only these jobs (None: all failed ones).
            reset_attempts: Give the jobs a fresh attempt budget (their attempt
                history is dropped; ``last_error`` stays).

        Returns:
            The number of requeued jobs. List them first with
            ``list_by_status(JobStatus.FAILED)``.
        """
        now = self._clock()
        with self._tx() as con:
            n = 0
            for task in self._failed(con, index_id, job_ids):
                _move(con, task.job_id, task.status, JobStatus.READY, now)
                if reset_attempts:
                    con.execute(
                        "UPDATE enrichment_tasks SET attempts=0 WHERE job_id=?", (task.job_id,)
                    )
                    # attempt rows are keyed by number: drop the old history with the count
                    con.execute("DELETE FROM enrichment_attempts WHERE job_id=?", (task.job_id,))
                n += 1
            return n

    def pause(self, index_id: str, kind: str | None = None) -> None:
        """Stop runners from claiming the queue of ``index_id`` (all kinds or one).

        Persisted in the sqlite file. Enqueueing still works and nothing is
        dropped; jobs already leased finish normally.
        """
        with self._tx() as con:
            con.execute(
                "INSERT OR IGNORE INTO enrichment_paused VALUES (?,?)", (index_id, kind or "")
            )

    def resume(self, index_id: str, kind: str | None = None) -> None:
        """Undo :meth:`pause`; without ``kind`` every pause of the index is cleared."""
        with self._tx() as con:
            if kind is None:
                con.execute("DELETE FROM enrichment_paused WHERE index_id=?", (index_id,))
            else:
                con.execute(
                    "DELETE FROM enrichment_paused WHERE index_id=? AND kind=?", (index_id, kind)
                )

    def is_paused(self, index_id: str, kind: str | None = None) -> bool:
        """True when the index, or the given kind of it, is paused."""
        con = sqlite3.connect(self.path, timeout=30.0)
        try:
            return (
                con.execute(
                    "SELECT 1 FROM enrichment_paused WHERE index_id=? AND kind IN ('', ?)",
                    (index_id, kind or ""),
                ).fetchone()
                is not None
            )
        finally:
            con.close()

    def status(self, index_id: str | None = None) -> list[QueueStatus]:
        """Queue state per index and kind (all indexes, or only ``index_id``).

        Read-only; ``paused`` is True when the queue is paused for the whole
        index or for that kind.
        """
        now = self._clock()
        con = sqlite3.connect(self.path, timeout=30.0)
        try:
            args = (index_id, index_id)
            counts: dict[tuple[str, str], dict[str, int]] = {}
            for ix, kind, st, n in con.execute(
                "SELECT index_id, kind, status, COUNT(*) FROM enrichment_tasks "
                "WHERE (? IS NULL OR index_id=?) GROUP BY index_id, kind, status",
                args,
            ):
                counts.setdefault((ix, kind), {})[st] = n
            oldest = {
                (ix, kind): created
                for ix, kind, created in con.execute(
                    "SELECT index_id, kind, MIN(created_at) FROM enrichment_tasks "
                    "WHERE status=? AND (? IS NULL OR index_id=?) GROUP BY index_id, kind",
                    (JobStatus.READY.value, *args),
                )
            }
            paused = set(
                con.execute(
                    "SELECT index_id, kind FROM enrichment_paused WHERE (? IS NULL OR index_id=?)",
                    args,
                )
            )
            out = []
            for (ix, kind), c in sorted(counts.items()):
                errors = tuple(
                    r[0]
                    for r in con.execute(
                        "SELECT last_error FROM enrichment_tasks WHERE index_id=? AND kind=? "
                        "AND status=? AND last_error IS NOT NULL ORDER BY updated_at DESC LIMIT 5",
                        (ix, kind, JobStatus.FAILED.value),
                    )
                )
                total = sum(c.values())
                out.append(
                    QueueStatus(
                        index_id=ix,
                        kind=kind,
                        counts=c,
                        depth=c.get("ready", 0),
                        oldest_ready_age=(now - oldest[ix, kind]) if (ix, kind) in oldest else None,
                        failed=c.get("failed", 0),
                        progress=c.get("done", 0) / total,
                        paused=(ix, "") in paused or (ix, kind) in paused,
                        errors=errors,
                    )
                )
            return out
        finally:
            con.close()

    def _failed(
        self, con: sqlite3.Connection, index_id: str | None, job_ids: Sequence[int] | None
    ) -> list[EnrichmentTask]:
        rows = con.execute(
            f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=? ORDER BY job_id",
            (JobStatus.FAILED.value,),
        ).fetchall()
        wanted = None if job_ids is None else set(job_ids)
        return [
            t
            for t in map(_task, rows)
            if (index_id is None or t.key.index_id == index_id)
            and (wanted is None or t.job_id in wanted)
        ]

    def reprocess(
        self,
        index_id: str,
        model_revision: str,
        *,
        kind: str = "dense",
        limit: int | None = None,
        profile_version: str | None = None,
    ) -> int:
        """Re-enrich after a model change, without reindexing the text.

        Every document whose latest ``DONE`` job of ``kind`` carries another
        ``model_revision`` gets a new ``READY`` job at the next generation
        (same ``content_hash``). Run the runner with ``model_id=model_revision``
        afterwards: its vectors replace the old ones. With ``profile_version``, a
        document done under another profile version is requeued too, and the new
        job carries that version. The call is idempotent
        and resumable: documents already requeued or done on the new revision
        are skipped, so call it again with ``limit`` until it returns 0.

        Returns:
            The number of jobs created.
        """
        now = self._clock()
        stale = "" if profile_version is None else " OR profile_version!=?"
        with self._tx() as con:
            rows = con.execute(
                f"SELECT {_TASK_COLS} FROM enrichment_tasks t WHERE index_id=? AND kind=? "
                "AND generation=(SELECT MAX(generation) FROM enrichment_tasks "
                "WHERE index_id=t.index_id AND doc_id=t.doc_id AND kind=t.kind) "
                f"AND status=? AND (model_revision!=?{stale}) "
                # skip documents deleted since in SQL, so a LIMIT batch of them cannot stall
                "AND COALESCE((SELECT generation FROM doc_tombstones d WHERE "
                "d.index_id=t.index_id AND d.doc_id=t.doc_id), 0)=t.deletion_generation "
                "ORDER BY job_id" + ("" if limit is None else " LIMIT ?"),
                (
                    index_id,
                    kind,
                    JobStatus.DONE.value,
                    model_revision,
                    *(() if profile_version is None else (profile_version,)),
                    *(() if limit is None else (limit,)),
                ),
            ).fetchall()
            n = 0
            for old in map(_task, rows):
                key = JobIdempotencyKey(
                    index_id, old.key.doc_id, old.key.generation + 1, kind,
                    model_revision, profile_version or old.key.profile_version,
                )  # fmt: skip
                con.execute(
                    "INSERT INTO enrichment_tasks (idem_key, index_id, doc_id, kind, generation, "
                    "model_revision, profile_version, content_hash, deletion_generation, status, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(key), index_id, key.doc_id, kind, key.generation, model_revision,
                     key.profile_version, old.content_hash, old.deletion_generation,
                     JobStatus.READY.value, now, now),
                )  # fmt: skip
                n += 1
            return n

    def retry(self, job_id: int) -> None:
        """Explicitly move a ``FAILED`` job back to ``READY``.

        Raises:
            IllegalTransitionError: The job is not ``FAILED``.
        """
        with self._tx() as con:
            task = self._fetch(con, job_id)
            if task is None:
                raise KeyError(job_id)
            _move(con, job_id, task.status, JobStatus.READY, self._clock())


class SqliteVectorStore(_SqliteBase):
    """Vectors plus change and delete events ordered by a monotonic ``seq``.

    A reader keeps its own watermark and calls :meth:`iter_changes` with it.
    Deletions stay as tombstone rows (``vector`` is None) so they propagate.
    """

    @staticmethod
    def _next_seq(con: sqlite3.Connection) -> int:
        con.execute(
            "INSERT INTO store_meta (key, value) VALUES ('seq', 1) "
            "ON CONFLICT(key) DO UPDATE SET value=value+1"
        )
        return con.execute("SELECT value FROM store_meta WHERE key='seq'").fetchone()[0]

    def put(
        self,
        index_id: str,
        doc_id: str,
        kind: str,
        generation: int,
        model_id: str,
        vector: Sequence[float],
    ) -> bool:
        """Store a vector (idempotent replace).

        Returns:
            False when a newer generation, or a tombstone of an equal or newer
            generation, refuses the write (stale worker).

        Raises:
            ValueError: Empty vector, or dimensions differ from the vectors
                already stored for the same index, kind and model.
        """
        if not vector:
            raise ValueError("empty vector")
        with self._tx() as con:
            row = con.execute(
                "SELECT generation FROM vector_records WHERE index_id=? AND doc_id=? AND kind=?",
                (index_id, doc_id, kind),
            ).fetchone()
            if row and row[0] > generation:
                return False
            if row and row[0] == generation and self._is_tombstone(con, index_id, doc_id, kind):
                return False
            dims = con.execute(
                "SELECT dims FROM vector_records WHERE index_id=? AND kind=? AND model_id=? "
                "AND data IS NOT NULL LIMIT 1",
                (index_id, kind, model_id),
            ).fetchone()
            if dims and dims[0] != len(vector):
                raise ValueError(f"expected {dims[0]} dimensions, got {len(vector)}")
            con.execute(
                "INSERT OR REPLACE INTO vector_records "
                "(index_id, doc_id, kind, seq, generation, model_id, dims, data) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (index_id, doc_id, kind, self._next_seq(con), generation, model_id,
                 len(vector), array("f", vector).tobytes()),
            )  # fmt: skip
        return True

    @staticmethod
    def _is_tombstone(con: sqlite3.Connection, index_id: str, doc_id: str, kind: str) -> bool:
        row = con.execute(
            "SELECT data IS NULL FROM vector_records WHERE index_id=? AND doc_id=? AND kind=?",
            (index_id, doc_id, kind),
        ).fetchone()
        return bool(row and row[0])

    def delete(self, index_id: str, doc_id: str, kind: str, generation: int) -> int:
        """Replace the vector by a tombstone of ``generation``.

        Returns:
            The event ``seq``, or 0 when a newer generation refuses the delete
            (stale worker).
        """
        with self._tx() as con:
            row = con.execute(
                "SELECT generation FROM vector_records WHERE index_id=? AND doc_id=? AND kind=?",
                (index_id, doc_id, kind),
            ).fetchone()
            if row and row[0] > generation:
                return 0
            seq = self._next_seq(con)
            con.execute(
                "INSERT OR REPLACE INTO vector_records "
                "(index_id, doc_id, kind, seq, generation, model_id, dims, data) "
                "VALUES (?,?,?,?,?,'',0,NULL)",
                (index_id, doc_id, kind, seq, generation),
            )
        return seq

    def current_seq(self) -> int:
        """Highest ``seq`` handed out so far (0 when empty)."""
        with self._tx() as con:
            row = con.execute("SELECT value FROM store_meta WHERE key='seq'").fetchone()
        return row[0] if row else 0

    def get(self, index_id: str, doc_id: str, kind: str) -> VectorRecord | None:
        """Return the current record (a tombstone included), or None."""
        with self._tx() as con:
            rows = self._select(
                con, "WHERE index_id=? AND doc_id=? AND kind=?", (index_id, doc_id, kind)
            )
        return rows[0] if rows else None

    @staticmethod
    def _select(con: sqlite3.Connection, where: str, args: tuple) -> list[VectorRecord]:
        rows = con.execute(
            "SELECT seq, index_id, doc_id, kind, generation, model_id, data FROM vector_records "
            f"{where} ORDER BY seq",
            args,
        ).fetchall()
        out = []
        for seq, index_id, doc_id, kind, gen, model, data in rows:
            vec = None
            if data is not None:
                buf = array("f")
                buf.frombytes(data)
                vec = tuple(buf)
            out.append(VectorRecord(seq, index_id, doc_id, kind, gen, model, vec))
        return out

    def iter_changes(self, since_seq: int = 0) -> Iterator[VectorRecord]:
        """Yield change and delete events with ``seq > since_seq``, in order."""
        with self._tx() as con:
            rows = self._select(con, "WHERE seq>?", (since_seq,))
        yield from rows

    def find_orphans(
        self, generation_exists: Callable[[str, str, str, int], bool]
    ) -> list[VectorRecord]:
        """Return live vectors whose ``(index_id, doc_id, kind, generation)`` is not indexed.

        Meant for the ``check`` hook of ``whoosh_modern.backup.SQLiteStore``:
        after a restore no vector may refer to a generation missing from the index.
        """
        with self._tx() as con:
            rows = self._select(con, "WHERE data IS NOT NULL", ())
        return [
            r for r in rows if not generation_exists(r.index_id, r.doc_id, r.kind, r.generation)
        ]


class SqliteSparseStore(_SqliteBase):
    """Sparse vectors (``{term: weight}``) next to the dense ones, same file and rules.

    Independent from :class:`SqliteVectorStore`: a document can have a dense
    vector, a sparse one, both or none. A write of an older generation, or at
    the generation of a tombstone, is refused.
    """

    def put(
        self,
        index_id: str,
        doc_id: str,
        kind: str,
        generation: int,
        model_id: str,
        vector: dict[str, float],
    ) -> bool:
        """Store a sparse vector; False when a newer generation or a tombstone refuses it."""
        with self._tx() as con:
            row = con.execute(
                "SELECT generation, data IS NULL FROM sparse_records "
                "WHERE index_id=? AND doc_id=? AND kind=?",
                (index_id, doc_id, kind),
            ).fetchone()
            if row and (row[0] > generation or (row[0] == generation and row[1])):
                return False
            con.execute(
                "INSERT OR REPLACE INTO sparse_records VALUES (?,?,?,?,?,?)",
                (
                    index_id,
                    doc_id,
                    kind,
                    generation,
                    model_id,
                    json.dumps(dict(vector), separators=(",", ":")),
                ),
            )
        return True

    def delete(self, index_id: str, doc_id: str, kind: str, generation: int) -> int:
        """Write a tombstone; return 1, or 0 when a newer generation refuses it."""
        with self._tx() as con:
            row = con.execute(
                "SELECT generation FROM sparse_records WHERE index_id=? AND doc_id=? AND kind=?",
                (index_id, doc_id, kind),
            ).fetchone()
            if row and row[0] > generation:
                return 0
            con.execute(
                "INSERT OR REPLACE INTO sparse_records VALUES (?,?,?,?,'',NULL)",
                (index_id, doc_id, kind, generation),
            )
        return 1

    def get(self, index_id: str, doc_id: str, kind: str = "sparse") -> SparseRecord | None:
        """Return the record (or tombstone) of a document, or None."""
        with self._tx() as con:
            row = con.execute(
                "SELECT generation, model_id, data FROM sparse_records "
                "WHERE index_id=? AND doc_id=? AND kind=?",
                (index_id, doc_id, kind),
            ).fetchone()
        if row is None:
            return None
        vec = None if row[2] is None else json.loads(row[2])
        return SparseRecord(index_id, doc_id, kind, row[0], row[1], vec)
