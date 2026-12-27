"""Native Whoosh vector searcher using VECTOR columns.

Reads dense vectors directly from Whoosh segment columns and performs
exact cosine similarity search using a single NumPy matrix product.

Author: dorel14
Version: 1.3.0
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from typing import Any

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


class VectorSearcher:
    """Search dense vectors stored in a Whoosh VECTOR column.

    Reads vectors from a segment column and builds an in-memory NumPy
    matrix for exact cosine similarity. The matrix is rebuilt on each
    :meth:`__init__` call to reflect the current index state. It is a copy, so
    it stays usable after the reader is closed, and can serve any other reader
    showing the same documents (see :meth:`compatible_with`).

    Top-k selection uses ``np.argpartition`` for O(N) complexity
    instead of a full sort.

    Attributes:
        _reader: The Whoosh index reader.
        _fieldname: Name of the VECTOR field.
        _column: The VectorColumn configuration.
        _matrix: Cached contiguous float32 matrix of all non-default vectors.
        _row_to_docnum: Maps matrix row index -> docnum for result mapping.
    """

    def __init__(self, reader: IndexReader, fieldname: str) -> None:
        """Initialize the vector searcher from an index reader.

        Args:
            reader: An open Whoosh :class:`~whoosh.reading.IndexReader`.
            fieldname: Name of the VECTOR field to search.
        """
        self._reader = reader
        self._fieldname = fieldname
        self._fieldobj = reader.schema[fieldname]  # type: ignore[reportAttributeAccessIssue]
        self._column = self._fieldobj.column_type
        self._matrix: np.ndarray | None = None
        self._row_to_docnum: list[int] = []
        self._n_docs = reader.doc_count_all()
        self._snapshot = _segment_snapshot(reader)
        self._build_matrix()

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

    def _build_matrix(self) -> None:
        """Build the in-memory matrix from the column reader."""
        try:
            creader = self._reader.column_reader(self._fieldname, self._column, translate=False)
        except NotImplementedError:
            self._matrix = np.array([], dtype=np.float32).reshape(0, self._column.dimension)
            self._row_to_docnum = []
            return
        n_docs = self._n_docs
        default_bytes = self._column._default
        np_dtype = np.float32 if self._column.dtype == "float32" else np.float16

        vectors: list[np.ndarray] = []
        row_to_docnum: list[int] = []

        for docnum in range(n_docs):
            if self._reader.is_deleted(docnum):
                continue
            raw = creader[docnum]
            if raw and raw != default_bytes:
                vec = np.frombuffer(raw, dtype=np_dtype)
                row_to_docnum.append(docnum)
                vectors.append(vec)

        if vectors:
            self._matrix = np.array(vectors, dtype=np.float32)
            self._row_to_docnum = row_to_docnum
        else:
            self._matrix = np.array([], dtype=np.float32).reshape(0, self._column.dimension)
            self._row_to_docnum = []

    def search(
        self,
        query_vector: Sequence[float],
        k: int = 10,
        *,
        allowed: Iterable[int] | None = None,
        excluded: Iterable[int] | None = None,
    ) -> list[tuple[int, float]]:
        """Search for the k most similar vectors to the query vector.

        Computes exact cosine similarity using a single matrix--vector
        product. Assumes vectors were L2-normalized at index time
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
        if self._matrix is None or len(self._matrix) == 0:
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

        scores = self._matrix @ query

        rows: np.ndarray | None = None
        if allowed is not None or excluded is not None:
            rows = self._accepted_rows(allowed, excluded)
            if len(rows) == 0:
                return []
            scores = scores[rows]

        if k >= len(scores):
            top_indices = np.argsort(scores)[::-1]
        else:
            top_indices = np.argpartition(scores, -k)[-k:]
            top_indices = top_indices[np.argsort(scores[top_indices])[::-1]]

        results: list[tuple[int, float]] = []
        for idx in top_indices:
            score = float(scores[idx])
            if score <= -np.inf or np.isnan(score):
                continue
            row = idx if rows is None else rows[idx]
            results.append((self._row_to_docnum[row], score))
        return results

    def _accepted_rows(
        self, allowed: Iterable[int] | None, excluded: Iterable[int] | None
    ) -> np.ndarray:
        """Return the matrix rows whose docnum is allowed and not excluded."""
        n_docs = self._n_docs

        def flags(docnums: Iterable[int]) -> np.ndarray:
            numbers = np.fromiter(docnums, dtype=np.int64)
            flagged = np.zeros(n_docs, dtype=bool)
            flagged[numbers[(numbers >= 0) & (numbers < n_docs)]] = True
            return flagged

        accepted = np.ones(n_docs, dtype=bool) if allowed is None else flags(allowed)
        if excluded is not None:
            accepted &= ~flags(excluded)
        return np.flatnonzero(accepted[np.asarray(self._row_to_docnum, dtype=np.int64)])


__all__ = ["VectorSearcher"]
