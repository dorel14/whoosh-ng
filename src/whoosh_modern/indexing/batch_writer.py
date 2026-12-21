"""Batch index writer for high-throughput indexing.

Provides a modern batch writing path that optimizes document ingestion
for large datasets without modifying the whoosh core library.

Author: dorel14
Version: 3.1.0

Key optimizations:
- Pre-filters document fields to only those in the schema
- Uses multisegment mode to avoid merge overhead during indexing
- Supports configurable batch commits to reduce I/O
- Caches schema field lookups for O(1) per-field validation
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from whoosh.index import Index
from whoosh.query import Query
from whoosh.writing import SegmentWriter
from whoosh_modern.indexing.changes import Change, ChangeStats

logger = logging.getLogger(__name__)


class BatchIndexWriter:
    """Optimized batch writer for large-scale indexing.

    Wraps a core Whoosh writer with optimizations for batch
    processing of millions of documents. Does NOT modify the
    core whoosh writer.

    Optimizations:
    - Pre-computes schema field names for fast filtering
    - Skips fields not in the schema (avoiding per-doc overhead)
    - Uses multisegment=True to defer merging
    - Supports batch commits to reduce I/O pressure

    Example::

        writer = BatchIndexWriter(index, batch_size=5000)
        for batch in source.stream_batches(batch_size=5000):
            writer.add_batch(batch)
        writer.close()
    """

    def __init__(
        self,
        index: Index,
        batch_size: int = 5000,
        limitmb: int = 512,
        commit_every: int | None = None,
        multisegment: bool = True,
        callback: Callable[..., None] | None = None,
        commit_profiler: Any = None,
        unique_field: str | None = None,
        **writer_kwargs: Any,
    ) -> None:
        """Initialize the batch index writer.

        Args:
            index: The Whoosh index to write documents into.
            batch_size: Number of documents processed per batch. Defaults to 5000.
            limitmb: Memory limit in MB for the writer's buffer. Defaults to 512.
            commit_every: If set, commit every N batches. If ``None``, no
                intermediate commits occur until ``close``. Defaults to None.
            multisegment: If True, writes each batch as a separate segment to
                defer merging. Defaults to True.
            callback: Optional callback invoked after each commit. Defaults to None.
            commit_profiler: Optional profiler object called before each commit.
                Defaults to None.
            unique_field: Name of the schema field with ``unique=True`` used
                by updates and deletes. Auto-detected when the schema has a
                single unique field. Only validated when an update or delete
                is requested. Defaults to None.
            **writer_kwargs: Additional keyword arguments forwarded to
                ``index.writer()``.
        """
        self._index = index
        self._batch_size = batch_size
        self._limitmb = limitmb
        self._commit_every = commit_every
        self._multisegment = multisegment
        self._callback = callback
        self._commit_profiler = commit_profiler
        self._writer_kwargs = writer_kwargs
        self._writer: SegmentWriter | None = None
        self._doc_count = 0
        self._batch_count = 0
        self._schema_fields: set[str] | None = None
        self._unique_field = unique_field
        self._track_resolved = False
        # Unique ids written since the last commit (only when a unique field is known).
        self._pending_ids: set[Any] = set()
        # Documents passed to add_document() and not yet written as a batch.
        self._buffer: list[dict[str, Any]] = []

    def _get_schema_fields(self) -> set[str]:
        """Return the set of field names in the index schema.

        Returns:
            A set of field name strings from the index schema.
        """
        if self._schema_fields is None:
            self._schema_fields = set(self._index.schema.names())
        return self._schema_fields

    def _filter_doc(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Filter a document to only include fields in the schema.

        Args:
            doc: The document dict to filter.

        Returns:
            A new dict containing only the keys present in the schema.
        """
        schema_fields = self._get_schema_fields()
        return {k: v for k, v in doc.items() if k in schema_fields}

    def _ensure_writer(self) -> None:
        """Open a writer if one is not already open.

        Lazily creates a ``SegmentWriter`` using the configured ``limitmb``,
        ``multisegment`` and additional writer keyword arguments.
        """
        if self._writer is None:
            self._writer = self._index.writer(
                limitmb=self._limitmb,
                multisegment=self._multisegment,
                **self._writer_kwargs,
            )

    def add_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Add one document, written with the next full batch.

        Documents are buffered and written ``batch_size`` at a time. The
        buffer is written before any other operation (so operations keep
        their order) and by :meth:`close`; :meth:`cancel` drops it.

        Args:
            doc: The document as a dict. Mutually exclusive with ``fields``.
            **fields: The document as keyword arguments, like the core
                ``IndexWriter.add_document``.

        Raises:
            TypeError: If both ``doc`` and keyword fields are given, or neither.
        """
        if doc is not None and fields:
            raise TypeError("pass the document as a dict or as keyword arguments, not both")
        if doc is None and not fields:
            raise TypeError("add_document() needs a document")
        self._buffer.append(dict(doc) if doc is not None else fields)
        if len(self._buffer) >= max(1, self._batch_size):
            self._flush_buffer()

    def update_document(self, doc: dict[str, Any] | None = None, **fields: Any) -> None:
        """Upsert one document (see :meth:`update_batch`).

        Args:
            doc: The document as a dict. Mutually exclusive with ``fields``.
            **fields: The document as keyword arguments.

        Raises:
            TypeError: If both ``doc`` and keyword fields are given, or neither.
            ValueError: If no valid unique field is available.
        """
        if doc is not None and fields:
            raise TypeError("pass the document as a dict or as keyword arguments, not both")
        if doc is None and not fields:
            raise TypeError("update_document() needs a document")
        self.update_batch([dict(doc) if doc is not None else fields])

    def delete_document(self, doc_id: str) -> None:
        """Delete one document by unique field value (see :meth:`delete_batch`).

        Args:
            doc_id: Value of the unique field.

        Raises:
            ValueError: If no valid unique field is available.
        """
        self.delete_batch([doc_id])

    def _flush_buffer(self) -> None:
        """Write the documents buffered by :meth:`add_document`."""
        buffered, self._buffer = self._buffer, []
        if buffered:
            self._add_docs(buffered)

    def add_batch(self, docs: list[dict[str, Any]]) -> int:
        """Add a batch of documents.

        Filters each document to only include fields present in the
        schema, then adds them to the index. If the number of documents
        exceeds ``batch_size``, the batch is automatically split into
        multiple sub-batches; each sub-batch is written and counted
        separately.

        Args:
            docs: List of document dicts to index.

        Returns:
            The number of documents successfully added.

        Raises:
            RuntimeError: If the internal writer is not open when attempting
                to add documents.
        """
        self._flush_buffer()
        return self._add_docs(docs)

    def _add_docs(self, docs: list[dict[str, Any]]) -> int:
        """Write ``docs`` in sub-batches (the body of :meth:`add_batch`).

        Args:
            docs: List of document dicts to index.

        Returns:
            The number of documents added.
        """
        if not docs:
            return 0

        count = 0
        batch_size = max(1, self._batch_size)
        track = self._tracking_field()

        for i in range(0, len(docs), batch_size):
            # Re-open each sub-batch: commit_every may have closed the writer.
            writer = self._open_writer()
            schema_fields = self._get_schema_fields()
            subbatch = docs[i : i + batch_size]
            for doc in subbatch:
                if track is not None and track in doc:
                    self._pending_ids.add(doc[track])
                if any(k not in schema_fields for k in doc):
                    filtered = {k: v for k, v in doc.items() if k in schema_fields}
                    writer.add_document(**filtered)
                else:
                    writer.add_document(**doc)
            count += len(subbatch)

            self._after_subbatch(len(subbatch))

        return count

    def _resolve_unique_field(self) -> str:
        """Return the validated unique field name.

        Returns:
            The unique field name.

        Raises:
            ValueError: If the field is missing, not unique, ambiguous or
                the schema has no unique field.
        """
        schema = self._index.schema
        if self._unique_field is not None:
            name = self._unique_field
            if name not in schema.names():
                raise ValueError(f"unique_field {name!r} is not in the schema")
            if not getattr(schema[name], "unique", False):
                raise ValueError(f"unique_field {name!r} is not declared unique=True")
            return name
        candidates = [n for n in schema.names() if getattr(schema[n], "unique", False)]
        if not candidates:
            raise ValueError("schema has no unique=True field; updates/deletes need one")
        if len(candidates) > 1:
            raise ValueError(f"several unique fields {candidates}; pass unique_field explicitly")
        self._unique_field = candidates[0]
        return candidates[0]

    def _after_subbatch(self, size: int) -> None:
        """Update counters and commit when ``commit_every`` is reached.

        Args:
            size: Number of operations in the finished sub-batch.
        """
        self._doc_count += size
        self._batch_count += 1
        if self._commit_every is not None and self._batch_count % self._commit_every == 0:
            if self._writer is not None and self._commit_profiler is not None:
                self._commit_profiler.profile(self._writer)
            elif self._writer is not None:
                self._writer.commit(merge=False, callback=self._callback)
            self._writer = None
            self._schema_fields = None
            self._pending_ids.clear()

    def _tracking_field(self) -> str | None:
        """Return the unique field if resolvable, else ``None`` (no error).

        Returns:
            The unique field name, or ``None`` when the schema has none.
        """
        if self._unique_field is None and self._track_resolved:
            return None
        try:
            field = self._resolve_unique_field()
        except ValueError:
            self._track_resolved = True
            return None
        return field

    def _flush_pending(self, merge: bool = False) -> None:
        """Commit the open writer so later updates can see its documents.

        Args:
            merge: Merge small segments. Internal flushes skip it for speed;
                :meth:`commit` merges so repeated syncs do not pile up segments.
        """
        if self._writer is not None:
            if self._commit_profiler is not None:
                self._commit_profiler.profile(self._writer)
            else:
                self._writer.commit(merge=merge, callback=self._callback)
            self._writer = None
            self._schema_fields = None
        self._pending_ids.clear()

    def _open_writer(self) -> SegmentWriter:
        """Open (if needed) and return the writer.

        Returns:
            The open writer.

        Raises:
            RuntimeError: If the writer could not be opened.
        """
        self._ensure_writer()
        if self._writer is None:
            raise RuntimeError("Writer is not open")
        return self._writer

    def update_batch(self, docs: list[dict[str, Any]]) -> int:
        """Upsert documents: replace any doc sharing the unique field value.

        Args:
            docs: Document dicts; each must contain the unique field.

        Returns:
            The number of documents written.

        Raises:
            ValueError: If no valid unique field is available.
        """
        self._flush_buffer()
        if not docs:
            return 0
        field = self._resolve_unique_field()
        count = 0
        batch_size = max(1, self._batch_size)
        for i in range(0, len(docs), batch_size):
            writer = self._open_writer()
            sub = docs[i : i + batch_size]
            for doc in sub:
                key = doc.get(field)
                if key is not None and key in self._pending_ids:
                    # update_document cannot replace docs still buffered in this writer.
                    self._flush_pending()
                    writer = self._open_writer()
                writer.update_document(**self._filter_doc(doc))
                if key is not None:
                    self._pending_ids.add(key)
            count += len(sub)
            self._after_subbatch(len(sub))
        return count

    def delete_batch(self, ids: Iterable[str]) -> int:
        """Delete documents by unique field value.

        Args:
            ids: Values of the unique field to delete.

        Returns:
            The number of delete operations issued.

        Raises:
            ValueError: If no valid unique field is available.
        """
        self._flush_buffer()
        id_list = list(ids)
        if not id_list:
            return 0
        field = self._resolve_unique_field()
        count = 0
        batch_size = max(1, self._batch_size)
        for i in range(0, len(id_list), batch_size):
            writer = self._open_writer()
            sub = id_list[i : i + batch_size]
            for doc_id in sub:
                if doc_id in self._pending_ids:
                    self._flush_pending()
                    writer = self._open_writer()
                writer.delete_by_term(field, doc_id)
            count += len(sub)
            self._after_subbatch(len(sub))
        return count

    def delete_by_term(self, field: str, value: Any) -> int:
        """Delete every document holding ``value`` as a term of ``field``.

        Documents written earlier through this writer are committed first so
        that they can be matched.

        Args:
            field: An indexed field of the schema.
            value: The term text (for a non-text field, its indexed value).

        Returns:
            The number of documents deleted.
        """
        from whoosh.query import Term

        return self.delete_by_query(Term(field, value))

    def delete_by_query(self, query: Query | str) -> int:
        """Delete every document matching ``query``.

        Documents written earlier through this writer are committed first so
        that they can be matched.

        Args:
            query: A ``whoosh.query.Query``, or a query string parsed against
                the schema (searched in every ``TEXT`` field, all terms
                required).

        Returns:
            The number of documents deleted.
        """
        from whoosh_modern.searching.parsing import parse_query

        self._flush_buffer()
        self._flush_pending()
        parsed = parse_query(query, self._index.schema)
        deleted = int(self._open_writer().delete_by_query(parsed))
        self._after_subbatch(0)
        return deleted

    def apply_changes(self, changes: Iterable[Change]) -> ChangeStats:
        """Apply a stream of add/update/delete operations.

        When a unique field is available, changes are collapsed per document
        id keeping only the final state (last op ``delete`` deletes; last op
        ``add``/``update`` upserts the last doc), ordered by first appearance.
        Without a unique field only pure-add streams are accepted.

        Args:
            changes: Change records.

        Returns:
            Counts of applied operations, by the final op of each id.

        Raises:
            ValueError: If a change is malformed (missing doc/doc_id or
                unknown op), a doc lacks the unique field, or an update or
                delete is requested without a unique field.
        """
        items = list(changes)
        for change in items:
            if change.op in ("add", "update"):
                if change.doc is None:
                    raise ValueError(f"{change.op} change requires doc")
            elif change.op == "delete":
                if change.doc_id is None:
                    raise ValueError("delete change requires doc_id")
            else:
                raise ValueError(f"unknown change op {change.op!r}")

        field = self._tracking_field()
        if field is None:
            if any(c.op != "add" for c in items):
                self._resolve_unique_field()  # raises the descriptive ValueError
            added = self.add_batch([c.doc for c in items if c.doc is not None])
            return ChangeStats(added=added)

        # dict keeps first-appearance order; reassigning a key keeps its slot.
        final: dict[Any, Change] = {}
        for change in items:
            if change.op == "delete":
                key = change.doc_id
            else:
                key = change.doc.get(field) if change.doc is not None else None
                if key is None:
                    raise ValueError(f"{change.op} change doc lacks unique field {field!r}")
            final[key] = change

        deletes = [str(c.doc_id) for c in final.values() if c.op == "delete"]
        upserts = [c.doc for c in final.values() if c.op != "delete" and c.doc is not None]
        self.delete_batch(deletes)
        self.update_batch(upserts)
        return ChangeStats(
            added=sum(1 for c in final.values() if c.op == "add"),
            updated=sum(1 for c in final.values() if c.op == "update"),
            deleted=len(deletes),
        )

    def add_batches(self, batches: Iterator[list[dict[str, Any]]]) -> int:
        """Add multiple batches of documents.

        Args:
            batches: Iterable of document lists to index.

        Returns:
            Total number of documents added across all batches.
        """
        total = 0
        for batch in batches:
            total += self.add_batch(batch)
        return total

    def commit(self) -> None:
        """Commit everything written so far and keep the writer usable.

        Buffered documents are written first. Unlike :meth:`close`, the
        counters are kept; the next operation opens a new core writer.
        """
        self._flush_buffer()
        self._flush_pending(merge=True)

    def close(self) -> int:
        """Close the writer and commit any pending documents.

        Returns:
            Total number of documents added across all batches since the
            last call to ``close`` (or since initialization if never closed).
        """
        self._flush_buffer()
        if self._writer is not None:
            if self._commit_profiler is not None:
                self._commit_profiler.profile(self._writer)
            else:
                # Merge small segments: each close() otherwise leaves one more.
                self._writer.commit(callback=self._callback)
            self._writer = None
        self._pending_ids.clear()
        total = self._doc_count
        self._doc_count = 0
        self._batch_count = 0
        return total

    def __enter__(self) -> BatchIndexWriter:
        """Enter context manager, returning this writer instance.

        Returns:
            The ``BatchIndexWriter`` instance.
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """Exit context manager, ensuring the writer is closed.

        Pending documents are committed even when the block raises; call
        :meth:`cancel` first to drop them.

        Args:
            exc_type: The exception type if an exception was raised in the
                ``with`` block, otherwise ``None``.
            exc_val: The exception instance if raised, otherwise ``None``.
            exc_tb: The traceback if an exception was raised, otherwise ``None``.
        """
        self.close()

    def cancel(self) -> None:
        """Abort the open writer and drop its uncommitted documents.

        Documents committed earlier (``commit_every``) are kept. Counters and
        pending state are reset. Safe to call more than once.
        """
        writer, self._writer = self._writer, None
        self._buffer = []
        self._schema_fields = None
        self._pending_ids.clear()
        self._doc_count = 0
        self._batch_count = 0
        if writer is not None:
            writer.cancel()

    @property
    def doc_count(self) -> int:
        """int: The number of documents written so far.

        Documents still buffered by :meth:`add_document` are not counted
        until their batch is written.
        """
        return self._doc_count

    @property
    def batch_count(self) -> int:
        """int: The total number of batches added so far."""
        return self._batch_count
