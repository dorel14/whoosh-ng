"""SQLite implementations of the outbox and of the vector side store.

Both live in one file (``enrichment.sqlite``) so a single
:class:`whoosh_modern.backup.SQLiteStore` captures vectors, outbox and resume
state consistently. Each operation opens its own short connection and runs in
one ``BEGIN IMMEDIATE`` transaction, which makes the stores safe to share
between threads and processes.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import sqlite3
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
    VectorRecord,
)

__all__ = ["SqliteEnrichmentStore", "SqliteVectorStore"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS enrichment_tasks (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    idem_key TEXT NOT NULL UNIQUE,
    index_id TEXT NOT NULL, doc_id TEXT NOT NULL, kind TEXT NOT NULL,
    generation INTEGER NOT NULL, model_revision TEXT NOT NULL, profile_version TEXT NOT NULL,
    content_hash TEXT NOT NULL, deletion_generation INTEGER NOT NULL,
    status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    lease_owner TEXT, lease_expires REAL, last_error TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tasks_status ON enrichment_tasks(status);
CREATE INDEX IF NOT EXISTS ix_tasks_doc ON enrichment_tasks(index_id, doc_id);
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
CREATE TABLE IF NOT EXISTS store_meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""

_TASK_COLS = (
    "job_id, index_id, doc_id, kind, generation, model_revision, profile_version, "
    "content_hash, deletion_generation, status, attempts, lease_owner, lease_expires, last_error"
)


class _SqliteBase:
    """Shared connection handling and schema creation."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path)
        self._clock = clock
        con = sqlite3.connect(self.path, timeout=30.0)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(_SCHEMA)
        finally:
            con.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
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
    )


def _move(con: sqlite3.Connection, job_id: int, old: JobStatus, new: JobStatus, now: float) -> None:
    if not old.can_become(new):
        raise IllegalTransitionError(f"{old.value} -> {new.value}")
    con.execute(
        "UPDATE enrichment_tasks SET status=?, updated_at=?, lease_owner=NULL, lease_expires=NULL "
        "WHERE job_id=?",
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
        ids: list[int] = []
        with self._tx() as con:
            for doc_id, kind, digest in entries:
                row = con.execute(
                    "SELECT MAX(generation) FROM enrichment_tasks "
                    "WHERE index_id=? AND doc_id=? AND kind=?",
                    (index_id, doc_id, kind),
                ).fetchone()
                key = JobIdempotencyKey(
                    index_id, doc_id, (row[0] or 0) + 1, kind, model_revision, profile_version
                )
                ids.append(self._enqueue(con, key, digest).job_id)
        return ids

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
                f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=?"
                + ("" if index_id is None else " AND index_id=?"),
                (JobStatus.PENDING_COMMIT.value, *(() if index_id is None else (index_id,))),
            ).fetchall()
            for task in map(_task, rows):
                found = indexed_hash(task.key.index_id, task.key.doc_id)
                if found is None:
                    con.execute("DELETE FROM enrichment_tasks WHERE job_id=?", (task.job_id,))
                    counts["dropped"] += 1
                elif found == task.content_hash:
                    _move(con, task.job_id, task.status, JobStatus.READY, now)
                    counts["ready"] += 1
                else:
                    _move(con, task.job_id, task.status, JobStatus.DISCARDED, now)
                    counts["discarded"] += 1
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

    def has_generation(self, index_id: str, doc_id: str, generation: int) -> bool:
        """True when a job of that generation was ever recorded for the document."""
        with self._tx() as con:
            row = con.execute(
                "SELECT 1 FROM enrichment_tasks WHERE index_id=? AND doc_id=? AND generation=?",
                (index_id, doc_id, generation),
            ).fetchone()
        return row is not None

    def reclaim_expired(self) -> int:
        """Return jobs whose lease expired to ``READY``; return how many."""
        with self._tx() as con:
            return self._reclaim(con, self._clock())

    def _reclaim(self, con: sqlite3.Connection, now: float) -> int:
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
            _move(con, task.job_id, task.status, JobStatus.READY, now)
        return len(rows)

    def claim(
        self, owner: str, limit: int = 1, lease_seconds: float = 60.0
    ) -> list[EnrichmentTask]:
        """Lease up to ``limit`` ready jobs; expired leases are reclaimed first."""
        now = self._clock()
        with self._tx() as con:
            self._reclaim(con, now)
            rows = con.execute(
                f"SELECT {_TASK_COLS} FROM enrichment_tasks WHERE status=? ORDER BY job_id LIMIT ?",
                (JobStatus.READY.value, limit),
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

    def _finish(self, job_id: int, owner: str, new: JobStatus, error: str | None) -> bool:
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
            con.execute("UPDATE enrichment_tasks SET last_error=? WHERE job_id=?", (error, job_id))
            return new is not JobStatus.CANCELLED

    def complete(self, job_id: int, owner: str) -> bool:
        """Mark a leased job done; False when the lease is lost or the document was deleted."""
        return self._finish(job_id, owner, JobStatus.DONE, None)

    def discard(self, job_id: int, owner: str, reason: str) -> bool:
        """Mark a leased job ``DISCARDED`` (stale: the indexed content changed)."""
        return self._finish(job_id, owner, JobStatus.DISCARDED, reason)

    def fail(self, job_id: int, owner: str, error: str, *, retry: bool = True) -> bool:
        """Release a leased job as ``READY`` (retry) or ``FAILED``."""
        return self._finish(job_id, owner, JobStatus.READY if retry else JobStatus.FAILED, error)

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
        self, generation_exists: Callable[[str, str, int], bool]
    ) -> list[VectorRecord]:
        """Return live vectors whose ``(index_id, doc_id, generation)`` the index lacks.

        Meant for the ``check`` hook of ``whoosh_modern.backup.SQLiteStore``:
        after a restore no vector may refer to a generation missing from the index.
        """
        with self._tx() as con:
            rows = self._select(con, "WHERE data IS NOT NULL", ())
        return [r for r in rows if not generation_exists(r.index_id, r.doc_id, r.generation)]
