"""Enriching batch writer: lexical indexing plus outbox intents.

``EnrichingBatchWriter`` wraps a ``BatchIndexWriter`` and records, for each
document written, an enrichment intent in the outbox. No embedding is computed
in the write path; workers consume the outbox later.

Content hash: a SHA-256 of the values of the configured enrichment fields,
stored in the index in a stored field (``enr_hash`` by default, which the
schema must declare). After a commit, :meth:`SqliteEnrichmentStore.reconcile`
compares each intent's hash with the stored one, so an intent whose update was
never committed is discarded (binding rule A).

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

from whoosh.index import Index
from whoosh_modern.enrichment.models import EnrichmentRequest, JobStatus
from whoosh_modern.enrichment.protocols import EnrichmentDispatcher, EnrichmentStore
from whoosh_modern.indexing.batch_writer import BatchIndexWriter
from whoosh_modern.indexing.changes import Change, ChangeStats

logger = logging.getLogger(__name__)

__all__ = ["EnrichingBatchWriter", "content_hash"]


def content_hash(doc: dict[str, Any], fields: Iterable[str]) -> str:
    """Hash the values of ``fields`` of ``doc`` (missing values count as empty)."""
    text = "\x1f".join(str(doc.get(f, "")) for f in fields)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EnrichingBatchWriter:
    """A ``BatchIndexWriter`` that also feeds the enrichment outbox.

    Intents are written ``PENDING_COMMIT`` before the documents are written;
    after a successful :meth:`commit` or :meth:`close` they are reconciled
    against the index and the dispatcher is told about the ``READY`` ones.
    Deletions are recorded (tombstone and deletion generation) only after the
    commit, so a failed or cancelled run leaves nothing behind. After
    :meth:`cancel`, intents stay ``PENDING_COMMIT`` until the next reconcile
    drops or discards them. ``delete_by_term`` and ``delete_by_query`` are
    not offered: they cannot name the documents to tombstone.

    Args:
        index: The target index. Its schema must declare ``hash_field``.
        store: The outbox.
        index_id: Identifier of the index in the outbox.
        fields: Fields whose text is enriched (and hashed).
        unique_field: The schema's unique field (auto-detected if single).
        kinds: Enrichment kinds to request for each document.
        dispatcher: Notified after commit; none by default.
        hash_field: Stored schema field holding the content hash.
        model_revision: Part of the idempotency key: one string, or a ``{kind: revision}``
            mapping covering every kind.
        profile_version: Part of the idempotency key.
        **batch_kwargs: Forwarded to ``BatchIndexWriter``.

    Raises:
        ValueError: If ``fields`` is empty or ``hash_field`` is not in the schema.
    """

    def __init__(
        self,
        index: Index,
        store: EnrichmentStore,
        *,
        index_id: str,
        fields: Iterable[str],
        unique_field: str | None = None,
        kinds: Iterable[str] = ("dense",),
        dispatcher: EnrichmentDispatcher | None = None,
        hash_field: str = "enr_hash",
        model_revision: str | Mapping[str, str] = "",
        profile_version: str = "",
        **batch_kwargs: Any,
    ) -> None:
        self._fields = tuple(fields)
        if not self._fields:
            raise ValueError("fields must not be empty")
        if hash_field not in index.schema.names():
            raise ValueError(f"the schema must declare a stored field {hash_field!r}")
        self._index = index
        self._store = store
        self._index_id = index_id
        self._kinds = tuple(kinds)
        self._dispatcher = dispatcher
        self._hash_field = hash_field
        self._revision = model_revision
        if not isinstance(model_revision, str) and (
            missing := set(self._kinds) - set(model_revision)
        ):
            raise ValueError(f"model_revision lacks kind(s) {sorted(missing)}")
        self._profile = profile_version
        self._inner = BatchIndexWriter(index, unique_field=unique_field, **batch_kwargs)
        self._uid = self._inner._resolve_unique_field()  # pyright: ignore[reportPrivateUsage]
        self._jobs: list[int] = []
        self._deletes: dict[str, None] = {}

    # -- intents ---------------------------------------------------------

    def _intend(self, docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Record the intents of ``docs`` (one transaction); return them with the hash set."""
        if missing := sum(self._uid not in d for d in docs):
            raise ValueError(f"{missing} document(s) lack the unique field {self._uid!r}")
        digests = [content_hash(d, self._fields) for d in docs]
        ids = [str(d[self._uid]) for d in docs]
        for kind in self._kinds:
            rev = self._revision if isinstance(self._revision, str) else self._revision[kind]
            entries = [(i, kind, h) for i, h in zip(ids, digests, strict=True)]
            self._jobs += self._store.enqueue_next(self._index_id, entries, rev, self._profile)
        for doc_id in ids:
            self._deletes.pop(doc_id, None)
        return [{**d, self._hash_field: h} for d, h in zip(docs, digests, strict=True)]

    def _prepared(self, doc: dict[str, Any] | None, fields: dict[str, Any]) -> dict[str, Any]:
        if doc is not None and fields:
            raise TypeError("pass the document as a dict or as keyword arguments, not both")
        if doc is None and not fields:
            raise TypeError("a document is required")
        return self._intend([dict(doc) if doc is not None else fields])[0]

    # -- writing ---------------------------------------------------------

    def add_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Add one document and record its intent."""
        self._inner.add_document(self._prepared(doc, fields))

    def update_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Upsert one document and record its intent."""
        self._inner.update_document(self._prepared(doc, fields))

    def add_batch(self, docs: list[dict[str, Any]]) -> int:
        """Add documents and record their intents."""
        return self._inner.add_batch(self._intend(docs))

    def update_batch(self, docs: list[dict[str, Any]]) -> int:
        """Upsert documents and record their intents."""
        return self._inner.update_batch(self._intend(docs))

    def delete_batch(self, ids: Iterable[str]) -> int:
        """Delete documents; their tombstones are written after the commit."""
        id_list = [str(i) for i in ids]
        self._deletes.update(dict.fromkeys(id_list))
        return self._inner.delete_batch(id_list)

    def delete_document(self, doc_id: str) -> None:
        """Delete one document (see :meth:`delete_batch`)."""
        self.delete_batch([doc_id])

    def apply_changes(self, changes: Iterable[Change]) -> ChangeStats:
        """Apply changes; only the final state of each id records an intent."""
        items = list(changes)
        last: dict[str, int] = {}
        for i, c in enumerate(items):
            raw = c.doc_id if c.op == "delete" else (c.doc or {}).get(self._uid)
            if raw is not None:
                last[str(raw)] = i
        final = set(last.values())
        keep = [c for i, c in enumerate(items) if i in final and c.op != "delete" and c.doc]
        prepared = iter(self._intend([c.doc for c in keep if c.doc]))
        out = []
        for i, c in enumerate(items):
            if i in final and c.op == "delete":
                self._deletes[str(c.doc_id)] = None
            elif i in final and c.op != "delete" and c.doc:
                c = replace(c, doc=next(prepared))
            out.append(c)
        return self._inner.apply_changes(out)

    # -- commit ----------------------------------------------------------

    def commit(self) -> None:
        """Commit, then reconcile the outbox and notify the dispatcher."""
        self._inner.commit()
        self._after_commit()

    def close(self) -> int:
        """Close the writer (committing), then reconcile and notify."""
        total = self._inner.close()
        self._after_commit()
        return total

    def cancel(self) -> None:
        """Abort: nothing is tombstoned; pending intents wait for the next reconcile."""
        self._inner.cancel()
        self._jobs.clear()
        self._deletes.clear()

    def __enter__(self) -> EnrichingBatchWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _hash_lookup(self, searcher: Any, pending: int) -> Callable[[str, str], str | None]:
        """Return ``(index_id, doc_id) -> indexed hash``.

        A per-document term lookup costs ~3x one stored-field read in a full
        scan (measured on a 100k-document index), so when the pending intents
        are a third of the index or more one scan of the stored fields replaces
        them. The first document with a given id wins, as with
        ``searcher.document``.
        """
        reader = searcher.reader()
        if self._index.schema[self._uid].stored and pending * 3 >= reader.doc_count():
            seen: dict[str, str | None] = {}
            for stored in reader.all_stored_fields():
                if (uid := stored.get(self._uid)) is not None:
                    seen.setdefault(str(uid), stored.get(self._hash_field))
            return lambda _i, d: seen.get(d)

        def lookup(_index_id: str, doc_id: str) -> str | None:
            # document_number skips the query machinery of searcher.document (~2.7x faster).
            docnum = searcher.document_number(**{self._uid: doc_id})
            return None if docnum is None else reader.stored_fields(docnum).get(self._hash_field)

        return lookup

    def _after_commit(self) -> None:
        # The index commit already succeeded: outbox errors are logged, never
        # raised. Unwritten tombstones are retried at the next commit; pending
        # intents stay for the next reconcile.
        try:
            for doc_id in list(self._deletes):
                self._store.record_delete(self._index_id, doc_id)
                del self._deletes[doc_id]
            with self._index.searcher() as searcher:
                self._store.reconcile(
                    self._hash_lookup(searcher, len(self._jobs)), index_id=self._index_id
                )
        except Exception:
            # self._jobs is kept: the next commit's reconcile readies them and dispatches.
            logger.exception("enrichment outbox update failed after commit; will retry")
            return
        jobs, self._jobs = self._jobs, []
        if self._dispatcher is None:
            return
        by_kind: dict[str, list[str]] = {}
        for job_id in jobs:
            task = self._store.get(job_id)
            if task is not None and task.status is JobStatus.READY:
                by_kind.setdefault(task.key.kind, []).append(task.key.doc_id)
        for kind, ids in by_kind.items():
            self._notify(EnrichmentRequest(self._index_id, tuple(ids), kind))

    def _notify(self, request: EnrichmentRequest) -> None:
        """Dispatch without ever failing the (already successful) commit."""
        assert self._dispatcher is not None
        try:
            # A private loop in a thread works whether or not the caller runs one.
            with ThreadPoolExecutor(1) as pool:
                pool.submit(asyncio.run, self._dispatcher.dispatch(request)).result()
        except Exception:
            logger.exception("enrichment dispatch failed; the outbox keeps the jobs")

    @property
    def doc_count(self) -> int:
        """Documents written so far (see ``BatchIndexWriter.doc_count``)."""
        return self._inner.doc_count
