"""Synchronization manager: run a dataset's source into its index (DSM-7).

Modes
    ``full`` reads every row and upserts it; documents absent from the source
    are **never** deleted. ``incremental`` reads only what changed since the
    persisted checkpoint (``iter_changes`` or ``iter_change_events``).

Deletions
    Only explicit delete events (a source ``Change`` of kind ``delete``, for
    example a soft-deleted row) remove documents: an absence is not a deletion.

Delivery
    Writes go through ``BatchIndexWriter.apply_changes`` (idempotent upserts).
    The checkpoint is saved only after the commit, so a failed run is replayed
    (at-least-once). A successful full run clears the checkpoint, so the next
    incremental run starts from the beginning of the changes (idempotent).

Scheduling
    :meth:`SyncManager.schedule` stores a :class:`SyncJob`; an external timer
    (cron, APScheduler, a loop) calls :meth:`SyncManager.run_due`. The manager
    starts no thread. One run at a time per dataset within a manager.
"""

from __future__ import annotations

import dataclasses
import threading
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from whoosh.index import Index
from whoosh_modern.data_sources.changes import Change as SourceChange
from whoosh_modern.data_sources.checkpoint import Checkpoint, CheckpointStore
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.contract import close_source
from whoosh_modern.data_sources.registry import ConnectorRegistry, get_registry
from whoosh_modern.data_sources.secrets import MASK, is_secret_ref, redact, resolve_secret
from whoosh_modern.datasets.dataset import Dataset, SourceRef
from whoosh_modern.datasets.store import DatasetStore
from whoosh_modern.indexing.batch_writer import BatchIndexWriter
from whoosh_modern.indexing.changes import Change as IndexChange
from whoosh_modern.sync.bridge import DocumentMapper, RowRejectedError, to_index_change
from whoosh_modern.sync.jobs import (
    MAX_ERROR_SAMPLES,
    RunStatus,
    SyncCounters,
    SyncError,
    SyncJob,
    SyncMode,
    SyncRun,
    SyncTrigger,
    utc_now,
)
from whoosh_modern.sync.store import JobStore

__all__ = ["SyncManager", "open_source"]

_CONFIG_FIELDS = {f.name for f in dataclasses.fields(DataSourceConfig)} - {"type", "options"}
_MESSAGE_LIMIT = 300


class _Secrets:
    """Resolves ``env:``/``keyring:`` references and remembers the values."""

    def __init__(self) -> None:
        self.values: set[str] = set()

    def resolve(self, value: Any) -> Any:
        """Return ``value`` with every secret reference replaced by its value."""
        if is_secret_ref(value):
            secret = resolve_secret(value)
            if secret:
                self.values.add(secret)
            return secret
        if isinstance(value, dict):
            return {k: self.resolve(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.resolve(v) for v in value]
        return value

    def scrub(self, text: str) -> str:
        """Mask URL credentials and resolved secret values in ``text``."""
        for secret in self.values:
            text = text.replace(secret, MASK)
        return str(redact(text))[:_MESSAGE_LIMIT]


def _build_source(ref: SourceRef, secrets: _Secrets, registry: ConnectorRegistry | None) -> Any:
    """Build the source, resolving secret references only now."""
    options = secrets.resolve(ref.options)
    known = {k: v for k, v in options.items() if k in _CONFIG_FIELDS}
    extra = {k: v for k, v in options.items() if k not in _CONFIG_FIELDS}
    config = DataSourceConfig(type=ref.connector, options=extra, **known)
    return (registry or get_registry()).create(config)


def open_source(ref: SourceRef, registry: ConnectorRegistry | None = None) -> Any:
    """Build the source ``ref`` describes; the caller closes it.

    Args:
        ref: The connector and its options; secret references are resolved.
        registry: Connector registry; the default one if omitted.

    Raises:
        ConnectorError: If the connector is unknown, misses a parameter or an
            optional dependency.
    """
    return _build_source(ref, _Secrets(), registry)


class SyncManager:
    """Run synchronizations and keep their history.

    Args:
        datasets: Where the datasets are stored.
        index: The target index, or a callable returning it for a dataset.
        jobs: Job and run history store.
        checkpoints: Checkpoint store (key = dataset name).
        registry: Connector registry; the default one if omitted.
        batch_size: Changes applied per ``apply_changes`` call.
        writer_factory: ``(index, id_field) -> writer`` replacing ``BatchIndexWriter``
            (for example an ``EnrichingBatchWriter``); the writer needs
            ``apply_changes``, ``close`` and ``cancel``.
    """

    def __init__(
        self,
        datasets: DatasetStore,
        index: Index | Callable[[Dataset], Index],
        jobs: JobStore,
        checkpoints: CheckpointStore,
        *,
        registry: ConnectorRegistry | None = None,
        batch_size: int = 1000,
        writer_factory: Callable[[Index, str], Any] | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self._datasets = datasets
        self._index = index
        self.jobs = jobs
        self.checkpoints = checkpoints
        self._registry = registry
        self._batch_size = batch_size
        self._writer_factory = writer_factory
        self._running: set[str] = set()
        self._guard = threading.Lock()

    # -- running ---------------------------------------------------------

    def run(
        self,
        dataset: Dataset | str,
        mode: SyncMode | str = SyncMode.INCREMENTAL,
        *,
        trigger: SyncTrigger = SyncTrigger.MANUAL,
        progress: Callable[[SyncCounters], None] | None = None,
    ) -> SyncRun:
        """Synchronize ``dataset`` once and return the recorded run.

        A failure of the source or the index is recorded in the run (status
        ``failed``), not raised.

        Args:
            dataset: A dataset or its name.
            mode: ``full`` or ``incremental``.
            trigger: What started the run.
            progress: Called with the counters so far after each batch.

        Returns:
            The finished run, also saved in the job store.

        Raises:
            SyncError: If the dataset is unknown or already being synchronized.
        """
        mode = SyncMode(mode)
        name = dataset.name if isinstance(dataset, Dataset) else dataset
        with self._exclusive(name):
            return self._run(self._resolve(dataset), mode, trigger, progress)

    @contextmanager
    def _exclusive(self, name: str) -> Iterator[None]:
        """Keep any other operation of this manager away from dataset ``name``."""
        with self._guard:
            if name in self._running:
                raise SyncError(f"dataset {name!r} is already being synchronized")
            self._running.add(name)
        try:
            yield
        finally:
            with self._guard:
                self._running.discard(name)

    def _run(
        self,
        ds: Dataset,
        mode: SyncMode,
        trigger: SyncTrigger,
        progress: Callable[[SyncCounters], None] | None,
    ) -> SyncRun:
        run = SyncRun(
            run_id=f"{utc_now():%Y%m%dT%H%M%S%f}-{uuid.uuid4().hex[:6]}",
            dataset=ds.name,
            mode=mode,
            trigger=trigger,
            started=utc_now().isoformat(),
        )
        secrets = _Secrets()
        try:
            self.jobs.save_run(run)
            self._execute(ds, run, secrets, progress)
            run.status = RunStatus.PARTIAL if run.counters.errors else RunStatus.SUCCEEDED
        except Exception as exc:
            run.status = RunStatus.FAILED
            run.counters.errors += 1
            self._sample(run, secrets, f"{type(exc).__name__}: {exc}")
        finally:
            run.finished = utc_now().isoformat()
            self.jobs.save_run(run)
        return run

    def delete_dataset(self, name: str) -> bool:
        """Delete dataset ``name`` from the store, with its job, history and checkpoint.

        The index and the source are left alone: they belong to the caller. The
        history is kept when the job store has no ``delete_runs``.

        Returns:
            Whether the dataset existed.

        Raises:
            SyncError: If the dataset is being synchronized.
        """
        with self._exclusive(name):
            existed = self._datasets.delete(name)
            self.jobs.delete_job(name)
            self.checkpoints.delete(name)
            delete_runs = getattr(self.jobs, "delete_runs", None)
            if delete_runs is not None:
                delete_runs(name)
        return existed

    def _resolve(self, dataset: Dataset | str) -> Dataset:
        if isinstance(dataset, Dataset):
            return dataset
        found = self._datasets.get(dataset)
        if found is None:
            raise SyncError(f"unknown dataset {dataset!r}")
        return found

    @staticmethod
    def _sample(run: SyncRun, secrets: _Secrets, message: str) -> None:
        if len(run.error_samples) < MAX_ERROR_SAMPLES:
            run.error_samples.append(secrets.scrub(message))

    def open_source(self, ref: SourceRef) -> Any:
        """Build the source ``ref`` describes, to look at it before a dataset uses it.

        The caller closes it
        (:func:`~whoosh_modern.data_sources.contract.close_source`).

        Raises:
            ConnectorError: If the connector is unknown, misses a parameter or
                an optional dependency.
        """
        return open_source(ref, self._registry)

    def _events(
        self, source: Any, mode: SyncMode, since: Checkpoint | None
    ) -> Iterator[SourceChange]:
        """Yield source events for ``mode``."""
        if mode is SyncMode.FULL:
            for row in source.iter_documents():
                yield SourceChange.upsert(row)
        elif hasattr(source, "iter_change_events"):
            yield from source.iter_change_events(since.cursor if since else None)
        elif hasattr(source, "iter_changes"):
            # Such sources yield nothing without the field: a silent empty run.
            if not getattr(source, "incremental_field", None):
                raise SyncError(
                    f"source {type(source).__name__} has no incremental_field, so an "
                    "incremental sync would read nothing: set one or use mode 'full'"
                )
            for row in source.iter_changes(since):
                yield SourceChange.upsert(row)
        else:
            raise SyncError(
                f"source {type(source).__name__} does not support incremental sync "
                "(no iter_changes / iter_change_events): use mode 'full'"
            )

    def _execute(
        self,
        ds: Dataset,
        run: SyncRun,
        secrets: _Secrets,
        progress: Callable[[SyncCounters], None] | None = None,
    ) -> None:
        counters = run.counters
        source = _build_source(ds.source_ref, secrets, self._registry)
        index = self._index(ds) if callable(self._index) else self._index
        mapper = DocumentMapper(ds.mapping, ds.id_field)
        since = self.checkpoints.load(ds.name) if run.mode is SyncMode.INCREMENTAL else None
        writer = (
            self._writer_factory(index, ds.id_field)
            if self._writer_factory
            else BatchIndexWriter(index, unique_field=ds.id_field)
        )
        try:
            batch: list[IndexChange] = []
            for event in self._events(source, run.mode, since):
                counters.read += 1
                try:
                    batch.append(to_index_change(event, mapper))
                except RowRejectedError as exc:
                    counters.errors += 1
                    self._sample(run, secrets, str(exc))
                    continue
                if len(batch) >= self._batch_size:
                    self._apply(writer, index, ds, batch, counters)
                    batch = []
                    if progress is not None:
                        progress(counters)
            self._apply(writer, index, ds, batch, counters)
            new_checkpoint = getattr(source, "checkpoint", None)
            writer.close()
        except BaseException:
            writer.cancel()
            raise
        finally:
            close_source(source)
        counters.unreadable = mapper.unreadable
        for message in mapper.samples:
            self._sample(run, secrets, message)
        # The commit succeeded: only now may the position move.
        if run.mode is SyncMode.FULL:
            self.checkpoints.delete(ds.name)
        elif isinstance(new_checkpoint, Checkpoint):
            self.checkpoints.save(ds.name, new_checkpoint)
            run.checkpoint_saved = True

    @staticmethod
    def _apply(
        writer: Any,
        index: Index,
        ds: Dataset,
        batch: list[IndexChange],
        counters: SyncCounters,
    ) -> None:
        """Apply one batch and update the created/updated/deleted counters."""
        if not batch:
            return
        # apply_changes keeps the last operation per id: count on that state.
        final: dict[str, str] = {}
        for change in batch:
            if change.doc_id is not None:
                key = str(change.doc_id)
            elif change.doc and ds.id_field in change.doc:
                key = str(change.doc[ds.id_field])
            else:
                continue
            final[key] = change.op
        upserted = {key for key, op in final.items() if op != "delete"}
        existing = _existing_ids(index, ds.id_field, upserted)
        stats = writer.apply_changes(batch)
        counters.updated += len(upserted & existing)
        counters.created += len(upserted - existing)
        counters.deleted += stats.deleted

    # -- scheduling ------------------------------------------------------

    def schedule(
        self,
        dataset: str,
        interval_seconds: float,
        mode: SyncMode | str = SyncMode.INCREMENTAL,
        *,
        enabled: bool = True,
    ) -> SyncJob:
        """Create or replace the recurring job of ``dataset``.

        Raises:
            SyncError: If the dataset does not exist.
        """
        if self._datasets.get(dataset) is None:
            raise SyncError(f"unknown dataset {dataset!r}")
        previous = self.jobs.get_job(dataset)
        job = SyncJob(
            dataset=dataset,
            mode=SyncMode(mode),
            interval_seconds=interval_seconds,
            enabled=enabled,
            last_run_at=previous.last_run_at if previous else "",
        )
        self.jobs.save_job(job)
        return job

    def due(self, now: datetime | None = None) -> list[SyncJob]:
        """Return the jobs that should run at ``now`` (default: current time)."""
        moment = now or utc_now()
        return [j for j in self.jobs.list_jobs() if j.is_due(moment)]

    def run_due(self, now: datetime | None = None) -> list[SyncRun]:
        """Run every due job once and return the runs.

        A job already running is skipped. ``last_run_at`` is stamped when the
        run starts, so a failing job waits one interval before its next try.
        """
        moment = now or utc_now()
        runs: list[SyncRun] = []
        for job in self.due(moment):
            with self._guard:
                if job.dataset in self._running:
                    continue
            self.jobs.save_job(dataclasses.replace(job, last_run_at=moment.isoformat()))
            try:
                runs.append(self.run(job.dataset, job.mode, trigger=SyncTrigger.SCHEDULED))
            except SyncError:
                continue
        return runs

    def history(self, dataset: str, limit: int = 20) -> list[SyncRun]:
        """Return the latest runs of ``dataset``, newest first."""
        return self.jobs.list_runs(dataset, limit)


def _existing_ids(index: Index, id_field: str, ids: Iterable[str]) -> set[str]:
    """Return which ``ids`` are already in the index (committed state)."""
    found: set[str] = set()
    wanted = list(ids)
    if not wanted:
        return found
    with index.searcher() as searcher:
        for value in wanted:
            try:
                if searcher.document_number(**{id_field: value}) is not None:
                    found.add(value)
            except Exception:  # noqa: BLE001 - non-term field: count as update
                found.add(value)
    return found
