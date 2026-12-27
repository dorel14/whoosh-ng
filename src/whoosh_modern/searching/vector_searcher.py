"""Native Whoosh vector searcher using VECTOR columns.

Reads dense vectors directly from Whoosh segment columns and performs
exact cosine similarity search using a single NumPy matrix product.

Author: dorel14
Version: 1.4.0
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple

import numpy as np

from whoosh.reading import IndexReader

logger = logging.getLogger(__name__)


def _segment_snapshot(reader: IndexReader) -> tuple[Any, ...] | None:
    """Describe what a reader's docnums point to.

    Args:
        reader: The index reader to describe.

    Returns:
        For each segment in reader order, its ID, size and deleted docnums.
        ``None`` if a sub-reader is not backed by a segment, in which case
        two readers cannot be compared.
    """
    if reader.doc_count_all() == 0:
        return ()
    snapshot: list[tuple[str, int, frozenset[int]]] = []
    for leaf, _ in reader.leaf_readers():
        get_segment = getattr(leaf, "segment", None)
        segment = get_segment() if get_segment is not None else None
        if segment is None:
            return None
        snapshot.append(
            (segment.segment_id(), leaf.doc_count_all(), frozenset(segment.deleted_docs()))
        )
    return tuple(snapshot)


class _Block(NamedTuple):
    """The vectors of one segment."""

    matrix: np.ndarray  # float32, one row per document holding a vector
    docnums: np.ndarray  # int64, docnum of each row inside the segment


def _load_block(reader: IndexReader, fieldname: str, column: Any, skip_deleted: bool) -> _Block:
    """Read the vectors of one segment reader.

    Args:
        reader: A segment (leaf) reader.
        fieldname: Name of the VECTOR field.
        column: The field's VectorColumn configuration.
        skip_deleted: Leave deleted documents out. A cached block keeps them,
            because deletions change while the segment stays.

    Returns:
        The vectors of the segment.
    """
    vectors: list[np.ndarray] = []
    docnums: list[int] = []
    try:
        creader = reader.column_reader(fieldname, column, translate=False)
    except NotImplementedError:
        pass
    else:
        default_bytes = column._default
        np_dtype = np.float32 if column.dtype == "float32" else np.float16
        for docnum in range(reader.doc_count_all()):
            if skip_deleted and reader.is_deleted(docnum):
                continue
            raw = creader[docnum]
            if raw and raw != default_bytes:
                docnums.append(docnum)
                vectors.append(np.frombuffer(raw, dtype=np_dtype))

    if vectors:
        matrix = np.array(vectors, dtype=np.float32)
    else:
        matrix = np.empty((0, column.dimension), dtype=np.float32)
    return _Block(matrix, np.asarray(docnums, dtype=np.int64))


class VectorCache:
    """Keep the vectors of an index's segments between searchers.

    Segments never change once written, so a :class:`VectorSearcher` built with
    a cache only reads the segments added since the previous one. Segments that
    left the index are released. Keep one cache per index; it may be shared
    between threads.
    """

    def __init__(self) -> None:
        """Create an empty cache."""
        self._blocks: dict[tuple[str, str, int, int, str], _Block] = {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        """Number of cached segment matrices."""
        return len(self._blocks)

    def clear(self) -> None:
        """Release every cached matrix."""
        with self._lock:
            self._blocks.clear()

    def get_block(self, reader: IndexReader, segment: Any, fieldname: str, column: Any) -> _Block:
        """Return the block of a segment, reading it if it is not cached."""
        key = (
            fieldname,
            segment.segment_id(),
            reader.doc_count_all(),
            column.dimension,
            column.dtype,
        )
        with self._lock:
            block = self._blocks.get(key)
        if block is None:
            # Read outside the lock: two threads may read the same segment once
            block = _load_block(reader, fieldname, column, skip_deleted=False)
            with self._lock:
                block = self._blocks.setdefault(key, block)
        return block

    def release(self, fieldname: str, segment_ids: set[str]) -> None:
        """Drop the field's matrices of segments that are not in ``segment_ids``."""
        with self._lock:
            for key in [k for k in self._blocks if k[0] == fieldname and k[1] not in segment_ids]:
                del self._blocks[key]


class VectorSearcher:
    """Search dense vectors stored in a Whoosh VECTOR column.

    Reads vectors from segment columns into one in-memory NumPy matrix per
    segment for exact cosine similarity. The matrices are read on each
    :meth:`__init__` call, unless a :class:`VectorCache` already holds them.
    They are copies, so the searcher stays usable after the reader is closed,
    and can serve any other reader showing the same documents (see
    :meth:`compatible_with`).

    Top-k selection uses ``np.argpartition`` for O(N) complexity
    instead of a full sort.

    Attributes:
        _reader: The Whoosh index reader.
        _fieldname: Name of the VECTOR field.
        _column: The VectorColumn configuration.
        _parts: Per segment, the matrix, the docnum of each row and the rows
            that are not deleted (``None`` if all are).
    """

    def __init__(
        self, reader: IndexReader, fieldname: str, *, cache: VectorCache | None = None
    ) -> None:
        """Initialize the vector searcher from an index reader.

        Args:
            reader: An open Whoosh :class:`~whoosh.reading.IndexReader`.
            fieldname: Name of the VECTOR field to search.
            cache: Optional :class:`VectorCache` of this index, to read only
                the segments it does not hold yet.
        """
        self._reader = reader
        self._fieldname = fieldname
        self._fieldobj = reader.schema[fieldname]  # type: ignore[reportAttributeAccessIssue]
        self._column = self._fieldobj.column_type
        self._n_docs = reader.doc_count_all()
        self._snapshot = _segment_snapshot(reader)
        self._parts = self._load_parts(cache)

    @property
    def reader(self) -> IndexReader:
        """The reader the vector matrix was built from."""
        return self._reader

    @property
    def fieldname(self) -> str:
        """The VECTOR field searched."""
        return self._fieldname

    def compatible_with(self, reader: IndexReader) -> bool:
        """Tell whether the matrix is valid for another reader.

        True when ``reader`` is the one the matrix was built from, or shows the
        same segments with the same deletions and the same vector column: its
        docnums then designate the same documents. Any commit that adds,
        updates, deletes or merges documents makes it False.

        Args:
            reader: An open Whoosh index reader.

        Returns:
            Whether :meth:`search` results apply to ``reader``.
        """
        if reader is self._reader:
            return True
        if self._snapshot is None or self._fieldname not in reader.schema:
            return False
        column = reader.schema[self._fieldname].column_type  # type: ignore[reportAttributeAccessIssue]
        if (column.dimension, column.dtype) != (self._column.dimension, self._column.dtype):
            return False
        return _segment_snapshot(reader) == self._snapshot

    def _load_parts(
        self, cache: VectorCache | None
    ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray | None]]:
        """Gather each segment's matrix, global docnums and live rows."""
        parts: list[tuple[np.ndarray, np.ndarray, np.ndarray | None]] = []
        segment_ids: set[str] = set()
        for leaf, offset in self._reader.leaf_readers():
            get_segment = getattr(leaf, "segment", None)
            segment = get_segment() if get_segment is not None else None
            live = None
            if cache is None or segment is None:
                block = _load_block(leaf, self._fieldname, self._column, skip_deleted=True)
            else:
                segment_ids.add(segment.segment_id())
                block = cache.get_block(leaf, segment, self._fieldname, self._column)
                deleted = np.fromiter(segment.deleted_docs(), dtype=np.int64)
                if len(deleted):
                    live = ~np.isin(block.docnums, deleted)
            if len(block.docnums):
                parts.append((block.matrix, block.docnums + offset, live))
        if cache is not None:
            cache.release(self._fieldname, segment_ids)
        return parts

    def search(
        self,
        query_vector: Sequence[float],
        k: int = 10,
        *,
        allowed: Iterable[int] | None = None,
        excluded: Iterable[int] | None = None,
    ) -> list[tuple[int, float]]:
        """Search for the k most similar vectors to the query vector.

        Computes exact cosine similarity using one matrix--vector product per
        segment. Assumes vectors were L2-normalized at index time
        (``normalized=True`` on the VECTOR field).

        ``allowed`` and ``excluded`` are applied before the top-k selection:
        the result holds the ``k`` nearest documents among those accepted.

        Args:
            query_vector: Query vector (sequence or packed float32 bytes).
            k: Maximum number of results to return.
            allowed: Only return these docnums. ``None`` allows every
                document; an empty collection allows none.
            excluded: Never return these docnums.

        Returns:
            List of ``(docnum, score)`` tuples sorted by descending score.
        """
        if not self._parts:
            return []

        if isinstance(query_vector, bytes | bytearray):
            query = np.frombuffer(query_vector, dtype=np.float32)
        else:
            query = np.asarray(query_vector, dtype=np.float32)
        query_norm = float(np.linalg.norm(query))
        if query_norm == 0:
            logger.warning("Query vector has zero norm, returning empty results")
            return []
        query = query / query_norm

        accepted: np.ndarray | None = None
        if allowed is not None or excluded is not None:
            accepted = self._accepted_docs(allowed, excluded)

        # Best candidates of each segment, then the best among them
        found_scores: list[np.ndarray] = []
        found_docnums: list[np.ndarray] = []
        for matrix, docnums, live in self._parts:
            scores = matrix @ query
            keep = live
            if accepted is not None:
                keep = accepted[docnums] if keep is None else keep & accepted[docnums]
            if keep is not None:
                scores, docnums = scores[keep], docnums[keep]
            if 0 < k < len(scores):
                top = np.argpartition(scores, -k)[-k:]
                scores, docnums = scores[top], docnums[top]
            found_scores.append(scores)
            found_docnums.append(docnums)

        scores = np.concatenate(found_scores)
        docnums = np.concatenate(found_docnums)
        order = np.argsort(scores)[::-1]
        if k > 0:
            order = order[:k]

        results: list[tuple[int, float]] = []
        for idx in order:
            score = float(scores[idx])
            if score <= -np.inf or np.isnan(score):
                continue
            results.append((int(docnums[idx]), score))
        return results

    def _accepted_docs(
        self, allowed: Iterable[int] | None, excluded: Iterable[int] | None
    ) -> np.ndarray:
        """Return, per docnum, whether it is allowed and not excluded."""
        n_docs = self._n_docs

        def flags(docnums: Iterable[int]) -> np.ndarray:
            numbers = np.fromiter(docnums, dtype=np.int64)
            flagged = np.zeros(n_docs, dtype=bool)
            flagged[numbers[(numbers >= 0) & (numbers < n_docs)]] = True
            return flagged

        accepted = np.ones(n_docs, dtype=bool) if allowed is None else flags(allowed)
        if excluded is not None:
            accepted &= ~flags(excluded)
        return accepted


__all__ = ["VectorCache", "VectorSearcher"]
