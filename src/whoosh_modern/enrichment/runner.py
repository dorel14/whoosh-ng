"""Local enrichment runner: outbox jobs to vectors, without a broker.

``EnrichmentRunner`` claims ``READY`` jobs by lease, reads the text to embed
from the stored fields of the index, embeds a batch, validates dimensions and
persists each vector in the side store, guarded by the job generation. A job
whose ``content_hash`` no longer matches the indexed hash is stale: it is
completed without writing anything (a newer job covers the document). Deleted
documents get a vector tombstone. The runner is synchronous; wire it to
``LocalDispatcher(runner)`` to run after each commit.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import contextlib
import logging
import random
import time
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from whoosh.index import Index
from whoosh_modern.enrichment.metrics import EnrichmentMetrics
from whoosh_modern.enrichment.models import EnrichmentRequest, EnrichmentTask, JobStatus
from whoosh_modern.enrichment.sqlite_store import (
    SqliteEnrichmentStore,
    SqliteVectorStore,
    shared_transaction,
)

logger = logging.getLogger(__name__)

__all__ = [
    "EnrichmentRunner",
    "PermanentEnrichmentError",
    "SparseEnrichmentRunner",
    "TransientEnrichmentError",
    "default_is_retryable",
    "embed_texts",
]


class TransientEnrichmentError(Exception):
    """A failure worth retrying with backoff (provider or broker unavailable)."""


class PermanentEnrichmentError(Exception):
    """A deterministic failure: the job goes to ``FAILED`` without retries."""


def default_is_retryable(exc: BaseException) -> bool:
    """Classify an error: False for permanent ones (bad input, dimensions), True otherwise.

    :class:`PermanentEnrichmentError`, ``ValueError``, ``TypeError`` and
    ``KeyError`` are permanent; everything else (``TimeoutError``, ``OSError``,
    ``sqlite3`` busy or locked, :class:`TransientEnrichmentError`, unknown
    errors) is retried until ``max_attempts``.
    """
    if isinstance(exc, TransientEnrichmentError):
        return True
    return not isinstance(exc, PermanentEnrichmentError | ValueError | TypeError | KeyError)


def embed_texts(provider: Any, texts: Sequence[str]) -> list[Sequence[float]]:
    """Embed with ``embed_batch`` when the provider has it, else loop on ``embed``."""
    if hasattr(provider, "embed_batch"):
        return list(provider.embed_batch(list(texts)))
    return [provider.embed(t) for t in texts]


class EnrichmentRunner:
    """Process the outbox of one index.

    Args:
        index: Index holding the documents (fields to embed must be stored).
        store: The outbox.
        vectors: The vector side store.
        provider: Embedding provider (``embed`` and optionally ``embed_batch``).
        index_id: Identifier of the index in the outbox.
        fields: Fields whose text is embedded, joined by newlines.
        unique_field: Schema unique field (auto-detected if single).
        hash_field: Stored field holding the content hash.
        owner: Lease owner name; use a distinct one per runner.
        batch_size: Jobs claimed and embedded per round.
        lease_seconds: Lease duration.
        max_attempts: Attempts after which a failing job becomes ``FAILED``.
        model_id: Model id stored with vectors (default: provider ``model_name``).
        is_retryable: Classifier ``exc -> bool``; False sends the job to
            ``FAILED`` at once (default: :func:`default_is_retryable`).
        backoff_base: Delay in seconds after the first failed attempt; it
            doubles per attempt (0 disables the backoff).
        backoff_max: Cap of the delay.
        jitter: Fraction of the delay randomly removed (0.5: 50 % to 100 %).
        kind: Only jobs of this kind are claimed and processed.
        metrics: Optional :class:`EnrichmentMetrics` updated after each batch.
    """

    def __init__(
        self,
        index: Index,
        store: SqliteEnrichmentStore,
        vectors: SqliteVectorStore,
        provider: Any,
        *,
        index_id: str,
        fields: Iterable[str],
        unique_field: str | None = None,
        hash_field: str = "enr_hash",
        owner: str = "runner",
        batch_size: int = 32,
        lease_seconds: float = 60.0,
        max_attempts: int = 3,
        model_id: str | None = None,
        is_retryable: Callable[[BaseException], bool] = default_is_retryable,
        backoff_base: float = 1.0,
        backoff_max: float = 300.0,
        jitter: float = 0.5,
        kind: str = "dense",
        metrics: EnrichmentMetrics | None = None,
    ) -> None:
        self._kind = kind
        self._metrics = metrics
        self._index = index
        self._store = store
        self._vectors = vectors
        self._provider = provider
        self._index_id = index_id
        self._fields = tuple(fields)
        self._hash_field = hash_field
        self._owner = owner
        self._batch = batch_size
        self._lease = lease_seconds
        self._max_attempts = max_attempts
        self._retryable = is_retryable
        self._backoff = (backoff_base, backoff_max, jitter)
        self._model = model_id or str(getattr(provider, "model_name", "default"))
        if unique_field is None:
            unique_field = next(
                (n for n, f in index.schema.items() if getattr(f, "unique", False)), None
            )
        if unique_field is None:
            raise ValueError("unique_field is required: the schema declares none")
        self._uid = unique_field

    def __call__(self, request: EnrichmentRequest | None = None) -> None:
        """``LocalDispatcher`` handler: drain the outbox (the request is only a nudge)."""
        self.run_until_idle()

    def run_once(self) -> dict[str, int]:
        """Claim one batch and process it, then propagate deletions.

        Returns:
            Counts: ``claimed``, ``done``, ``stale``, ``retried``, ``failed``, ``deleted``.
        """
        stats: dict[str, int] = dict.fromkeys(
            ("claimed", "done", "stale", "retried", "failed", "deleted"), 0
        )
        t0 = time.perf_counter()
        tasks = self._store.claim(
            self._owner, self._batch, self._lease, max_attempts=self._max_attempts, kind=self._kind
        )
        stats["claimed"] = len(tasks)
        if tasks:
            self._process(tasks, stats)
        stats["deleted"] = self._propagate_deletes()
        self._record(stats, t0)
        return stats

    def claim_ids(self) -> list[int]:
        """Lease one batch and return only the job ids (for pipelines that pass ids around)."""
        return [
            t.job_id
            for t in self._store.claim(
                self._owner,
                self._batch,
                self._lease,
                max_attempts=self._max_attempts,
                kind=self._kind,
            )  # fmt: skip
        ]

    def process_ids(self, job_ids: Iterable[int]) -> dict[str, int]:
        """Process jobs leased to this runner by :meth:`claim_ids`; others are skipped.

        A job whose lease was lost or that is no longer ``LEASED`` is ignored, which
        makes a redelivered step a no-op. Counts as in :meth:`run_once`.
        """
        stats: dict[str, int] = dict.fromkeys(
            ("claimed", "done", "stale", "retried", "failed", "deleted"), 0
        )
        t0 = time.perf_counter()
        path = getattr(self._store, "path", None)
        # One read transaction for the whole batch instead of one per job.
        with shared_transaction(path) if path is not None else contextlib.nullcontext():
            tasks = [
                t
                for t in map(self._store.get, job_ids)
                if t is not None
                and t.status is JobStatus.LEASED
                and t.lease is not None
                and t.lease.owner == self._owner
                and t.key.kind == self._kind
            ]
        stats["claimed"] = len(tasks)
        if tasks:
            self._process(tasks, stats)
        stats["deleted"] = self._propagate_deletes()
        self._record(stats, t0)
        return stats

    def run_until_idle(self, max_rounds: int = 10_000) -> dict[str, int]:
        """Run rounds until nothing is claimed; return the summed counts."""
        total: dict[str, int] = {}
        for _ in range(max_rounds):
            stats = self.run_once()
            for k, v in stats.items():
                total[k] = total.get(k, 0) + v
            if not stats["claimed"]:
                break
        return total

    # -- internals -------------------------------------------------------

    def _record(self, stats: dict[str, int], t0: float) -> None:
        if self._metrics is None or not self._metrics.enabled:
            return
        depth = sum(q.depth for q in self._store.status(self._index_id) if q.kind == self._kind)
        self._metrics.record(self._index_id, self._kind, stats, time.perf_counter() - t0, depth)

    def _fail(
        self, task: EnrichmentTask, error: str, stats: dict[str, int], *, final: bool = False
    ) -> None:
        retry = not final and task.attempts < self._max_attempts
        self._store.fail(
            task.job_id, self._owner, error, retry=retry,
            retry_after=self._delay(task.attempts) if retry else None,
        )  # fmt: skip
        stats["retried" if retry else "failed"] += 1
        logger.warning("enrichment job %s attempt %s failed: %s", task.job_id, task.attempts, error)

    def _delay(self, attempts: int) -> float:
        base, cap, jitter = self._backoff
        return min(cap, base * 2 ** max(attempts - 1, 0)) * (1 - jitter * random.random())

    def _embed(self, texts: Sequence[str]) -> list[Any]:
        return list(embed_texts(self._provider, texts))

    def _write(self, task: EnrichmentTask, vec: Any) -> bool:
        """Persist one result; False when a newer generation refused it."""
        dim = getattr(self._provider, "dimension", None)
        if dim is not None and len(vec) != dim:
            raise ValueError(f"expected {dim} dimensions, got {len(vec)}")
        return bool(
            self._vectors.put(
                task.key.index_id,
                task.key.doc_id,
                task.key.kind,
                task.key.generation,
                self._model,
                vec,
            )  # fmt: skip
        )

    def _process(self, tasks: list[EnrichmentTask], stats: dict[str, int]) -> None:
        texts: list[str] = []
        live: list[EnrichmentTask] = []
        with self._index.searcher() as searcher:
            for task in tasks:
                stored = searcher.document(**{self._uid: task.key.doc_id})
                if stored is None:
                    self._store.discard(task.job_id, self._owner, "document missing from the index")
                    stats["stale"] += 1
                elif stored.get(self._hash_field) != task.content_hash:
                    self._store.discard(task.job_id, self._owner, "stale content_hash")
                    stats["stale"] += 1
                else:
                    live.append(task)
                    texts.append("\n".join(str(stored.get(f, "")) for f in self._fields))
        if not live:
            return
        try:
            vecs = self._embed(texts)
            if len(vecs) != len(live):
                raise PermanentEnrichmentError(
                    f"provider returned {len(vecs)} vectors for {len(live)} texts"
                )
        except Exception as exc:
            if len(live) > 1 and not self._retryable(exc):
                # one bad document must not fail its whole batch: embed one by one
                for task, text in zip(live, texts, strict=True):
                    self._process_live([task], [text], stats)
                return
            for task in live:
                self._fail(task, f"embedding failed: {exc}", stats, final=not self._retryable(exc))
            return
        self._put(live, vecs, stats)

    def _process_live(
        self, live: list[EnrichmentTask], texts: list[str], stats: dict[str, int]
    ) -> None:
        try:
            vecs = self._embed(texts)
            if len(vecs) != len(live):
                raise PermanentEnrichmentError(f"provider returned {len(vecs)} vectors")
        except Exception as exc:
            for task in live:
                self._fail(task, f"embedding failed: {exc}", stats, final=not self._retryable(exc))
            return
        self._put(live, vecs, stats)

    def _batch_tx(self) -> contextlib.AbstractContextManager[None]:
        """One SQLite transaction for the batch when outbox and vectors share a file."""
        path = getattr(self._store, "path", None)
        if path is not None and path == getattr(self._vectors, "path", None):
            return shared_transaction(path)
        return contextlib.nullcontext()

    def _put(self, live: list[EnrichmentTask], vecs: list[Any], stats: dict[str, int]) -> None:
        with self._batch_tx():
            self._put_each(live, vecs, stats)

    def _put_each(self, live: list[EnrichmentTask], vecs: list[Any], stats: dict[str, int]) -> None:
        for task, vec in zip(live, vecs, strict=True):
            # One document's error must not roll back the rest of the batch transaction.
            try:
                self._write(task, vec)
                # put() returning False means a newer generation won: nothing to retry.
                done = self._store.complete(task.job_id, self._owner)
            except Exception as exc:  # a dimension mismatch is permanent, a busy db is not
                self._fail(task, str(exc), stats, final=not self._retryable(exc))
                continue
            if done:
                stats["done"] += 1

    def _propagate_deletes(self) -> int:
        count = 0
        for doc_id, kind, generation in self._store.deleted_docs(self._index_id):
            if kind != self._kind:
                continue
            rec = self._vectors.get(self._index_id, doc_id, kind)
            if rec is not None and not rec.deleted and rec.generation <= generation:
                count += bool(self._vectors.delete(self._index_id, doc_id, kind, generation))
        return count


class SparseEnrichmentRunner(EnrichmentRunner):
    """Runner of the ``sparse`` kind: ``provider`` is a ``SparseEncoder`` (``encode``).

    ``vectors`` is a :class:`SqliteSparseStore`. Dense and sparse results are
    stored apart, so one channel failing never hides the other. Use a distinct
    ``owner`` from the dense runner.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("kind", "sparse")
        kwargs.setdefault("owner", "sparse-runner")
        super().__init__(*args, **kwargs)

    def _embed(self, texts: Sequence[str]) -> list[Any]:
        return list(self._provider.encode(list(texts)))

    def _write(self, task: EnrichmentTask, vec: Any) -> bool:
        # No dimension check: a sparse vector is a {term: weight} mapping.
        key = task.key
        return bool(
            self._vectors.put(key.index_id, key.doc_id, key.kind, key.generation, self._model, vec)
        )
