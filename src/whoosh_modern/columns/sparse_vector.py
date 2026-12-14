"""Sparse vector column for variable-length sparse embeddings (SPLADE, ...).

Stores one sparse vector per document in a single self-describing binary
column. Storage only: there is no sparse search or inverted index here.

Binary format, version 1 (all integers little-endian)::

    [records][offset table][footer: 32 bytes]

* **Record**: ``nnz:u32``, ``indices:u32[nnz]``, ``weights:(f32|f16)[nnz]``.
  Records are not aligned. Indices are strictly increasing and satisfy
  ``0 <= index < dimension``; weights are finite.
* **Offset table**: ``doccount + 1`` ``u64`` entries, relative to the start of
  the records region. The last entry is a sentinel equal to ``data_len``.
* **Footer**: magic ``b"WSPVCOL1"``, ``version:u16`` (1), ``dtype_code:u8``
  (1 = float32, 2 = float16), ``flags:u8`` (0), ``dimension:u32``,
  ``doccount:u64``, ``data_len:u64``.

Empty versus missing: a record with ``nnz == 0`` is an explicit empty vector
(``decode`` returns ``((), ())``); a record made of the single word
``nnz == 0xFFFFFFFF`` marks a missing value (``decode`` returns ``None``).
Documents without a value, gaps and ``None`` all become missing records.

The footer is read first, so the reader does not need an external document
count to locate the offset table; it only cross-checks the one it is given.

This module does not import numpy.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Generator, Mapping, Sequence
from typing import Any

from whoosh.columns import Column, ColumnReader, ColumnWriter

MAGIC = b"WSPVCOL1"
FORMAT_VERSION = 1
FOOTER_SIZE = 32
MISSING_NNZ = 0xFFFFFFFF
MISSING_RECORD = struct.pack("<I", MISSING_NNZ)
MAX_DIMENSION = 2**32 - 1

_FOOTER = struct.Struct("<8sHBBIQQ")
_DTYPES: dict[str, tuple[int, str, int]] = {
    "float32": (1, "f", 4),
    "float16": (2, "e", 2),
}
_CODE_TO_DTYPE = {code: name for name, (code, _, _) in _DTYPES.items()}

SparseValue = Mapping[int, float] | tuple[Sequence[int], Sequence[float]] | bytes | None


class SparseVectorError(ValueError):
    """Invalid sparse vector value or column configuration."""


class CorruptSparseColumnError(SparseVectorError):
    """The on-disk column is truncated, inconsistent or corrupt."""


def _decode_record(
    data: bytes,
    dimension: int,
    dtype: str,
    exc: type[SparseVectorError],
) -> tuple[tuple[int, ...], tuple[float, ...]] | None:
    """Validate and decode one record.

    Args:
        data: The complete record bytes.
        dimension: Vector dimension used to bound the indices.
        dtype: ``"float32"`` or ``"float16"``.
        exc: Exception class raised on a malformed record.

    Returns:
        ``None`` for a missing record, else ``(indices, weights)``.

    Raises:
        SparseVectorError: (or ``exc``) if the record is malformed.
    """
    _, fmt, itemsize = _DTYPES[dtype]
    if len(data) < 4:
        raise exc(f"record too short ({len(data)} bytes)")
    nnz = struct.unpack_from("<I", data, 0)[0]
    if nnz == MISSING_NNZ:
        if len(data) != 4:
            raise exc("missing record has trailing bytes")
        return None
    expected = 4 + nnz * (4 + itemsize)
    if len(data) != expected:
        raise exc(f"record size {len(data)} does not match nnz={nnz} (expected {expected})")
    if nnz == 0:
        return (), ()
    indices = struct.unpack_from(f"<{nnz}I", data, 4)
    weights = struct.unpack_from(f"<{nnz}{fmt}", data, 4 + 4 * nnz)
    if indices[-1] >= dimension:
        raise exc(f"index {indices[-1]} out of range for dimension {dimension}")
    for prev, cur in zip(indices, indices[1:], strict=False):
        if cur <= prev:
            raise exc("indices must be strictly increasing")
    for w in weights:
        if not math.isfinite(w):
            raise exc("weights must be finite")
    return indices, weights


def _encode(value: Any, dimension: int, dtype: str) -> bytes:
    """Validate a user value and encode it as a record."""
    if value is None:
        return MISSING_RECORD
    if isinstance(value, bytes):
        _decode_record(value, dimension, dtype, SparseVectorError)
        return value
    if isinstance(value, Mapping):
        for key in value:
            if isinstance(key, bool) or not isinstance(key, int):
                raise SparseVectorError(f"index must be an int, got {key!r}")
        items = sorted(value.items(), key=lambda kv: kv[0])
        indices = [k for k, _ in items]
        weights = [v for _, v in items]
    elif isinstance(value, tuple) and len(value) == 2:
        try:
            indices, weights = list(value[0]), list(value[1])
        except TypeError:
            raise SparseVectorError("indices and weights must be sequences") from None
    else:
        raise SparseVectorError(
            "value must be None, bytes, a mapping or an (indices, weights) tuple, "
            f"got {type(value).__name__}"
        )
    if len(indices) != len(weights):
        raise SparseVectorError(
            f"indices and weights differ in length ({len(indices)} != {len(weights)})"
        )
    prev = -1
    for idx in indices:
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise SparseVectorError(f"index must be an int, got {idx!r}")
        if idx < 0 or idx >= dimension:
            raise SparseVectorError(f"index {idx} out of range [0, {dimension})")
        if idx <= prev:
            raise SparseVectorError("indices must be strictly increasing (no duplicates)")
        prev = idx
    fmt = _DTYPES[dtype][1]
    clean: list[float] = []
    for w in weights:
        if isinstance(w, bool) or not isinstance(w, (int, float)):
            raise SparseVectorError(f"weight must be a real number, got {w!r}")
        try:
            f = float(w)
        except OverflowError:
            raise SparseVectorError(f"weight {w!r} is too large") from None
        if not math.isfinite(f):
            raise SparseVectorError("weights must be finite (no NaN or Inf)")
        clean.append(f)
    nnz = len(indices)
    try:
        return (
            struct.pack("<I", nnz)
            + struct.pack(f"<{nnz}I", *indices)
            + struct.pack(f"<{nnz}{fmt}", *clean)
        )
    except OverflowError as e:
        raise SparseVectorError(f"weight overflows {dtype}: {e}") from e


class SparseVectorColumn(Column):
    """Column storing one variable-length sparse vector per document.

    Accepted values: a mapping ``{index: weight}``, a tuple
    ``(indices, weights)``, ``None`` (missing) or an already encoded record
    (``bytes``, validated). ``default_value()`` is ``None``.

    Args:
        dimension: Vocabulary size; indices must be in ``[0, dimension)``.
        dtype: ``"float32"`` (default) or ``"float16"``.

    Raises:
        SparseVectorError: If ``dimension`` or ``dtype`` is invalid.
    """

    reversible = False

    def __init__(self, dimension: int, dtype: str = "float32") -> None:
        if isinstance(dimension, bool) or not isinstance(dimension, int):
            raise SparseVectorError(f"dimension must be an int, got {dimension!r}")
        if not 1 <= dimension <= MAX_DIMENSION:
            raise SparseVectorError(f"dimension must be in [1, {MAX_DIMENSION}], got {dimension}")
        if dtype not in _DTYPES:
            raise SparseVectorError(f"Unsupported dtype: {dtype!r}. Use float32 or float16.")
        self.dimension = dimension
        self.dtype = dtype

    def writer(self, dbfile: Any) -> SparseVectorWriter:
        """Return a writer appending to ``dbfile``."""
        return SparseVectorWriter(dbfile, self.dimension, self.dtype)

    def reader(self, dbfile: Any, basepos: int, length: int, doccount: int) -> SparseVectorReader:
        """Return a reader for the column stored at ``basepos`` in ``dbfile``."""
        return SparseVectorReader(dbfile, basepos, length, doccount, self.dimension, self.dtype)

    def default_value(self, reverse: bool = False) -> None:
        """Return the value of a document without a vector (``None``)."""
        return None


class SparseVectorWriter(ColumnWriter):
    """Writer for :class:`SparseVectorColumn`.

    Args:
        dbfile: Writable file-like object.
        dimension: Vector dimension.
        dtype: ``"float32"`` or ``"float16"``.
    """

    def __init__(self, dbfile: Any, dimension: int, dtype: str) -> None:
        self._dbfile = dbfile
        self._dimension = dimension
        self._dtype = dtype
        self._count = 0
        self._offsets: list[int] = [0]
        self._finished = False
        self._finished_doccount = -1

    def _append(self, record: bytes) -> None:
        self._dbfile.write(record)
        self._offsets.append(self._offsets[-1] + len(record))
        self._count += 1

    def _check_open(self) -> None:
        if self._finished:
            raise SparseVectorError("column writer is already finished")

    def fill(self, docnum: int) -> None:
        """Write missing records for every document before ``docnum``."""
        self._check_open()
        while self._count < docnum:
            self._append(MISSING_RECORD)

    def add(self, docnum: int, value: SparseValue) -> None:
        """Add the value of document ``docnum`` (must not go backwards)."""
        self._check_open()
        if docnum < self._count:
            raise SparseVectorError(f"docnum {docnum} already written (next is {self._count})")
        record = _encode(value, self._dimension, self._dtype)
        self.fill(docnum)
        self._append(record)

    def finish(self, docnum: int) -> None:
        """Pad to ``docnum`` documents and write offset table and footer.

        Idempotent for a repeated call with the same ``docnum``.
        """
        if self._finished:
            if docnum != self._finished_doccount:
                raise SparseVectorError("finish() called again with a different doccount")
            return
        if docnum < self._count:
            raise SparseVectorError(f"doccount {docnum} is smaller than documents written")
        self.fill(docnum)
        data_len = self._offsets[-1]
        self._dbfile.write(struct.pack(f"<{len(self._offsets)}Q", *self._offsets))
        code = _DTYPES[self._dtype][0]
        self._dbfile.write(
            _FOOTER.pack(MAGIC, FORMAT_VERSION, code, 0, self._dimension, self._count, data_len)
        )
        self._finished = True
        self._finished_doccount = docnum
        self._offsets = []


class SparseVectorReader(ColumnReader):
    """Reader for :class:`SparseVectorColumn`.

    ``__getitem__`` and iteration yield the raw record ``bytes`` (the form the
    segment merger feeds back to the writer); use :meth:`decode` for values.

    Args:
        dbfile: Readable file-like object with a ``get(pos, length)`` method.
        basepos: Offset of the column in the file.
        length: Length in bytes of the column.
        doccount: Number of documents expected by the segment.
        dimension: Dimension configured on the column.
        dtype: dtype configured on the column.

    Raises:
        CorruptSparseColumnError: If the footer or offset table is invalid.
    """

    def __init__(
        self,
        dbfile: Any,
        basepos: int,
        length: int,
        doccount: int,
        dimension: int,
        dtype: str,
    ) -> None:
        super().__init__(dbfile, basepos, length, doccount)
        self._dimension = dimension
        self._dtype = dtype
        if length < FOOTER_SIZE:
            raise CorruptSparseColumnError(f"column too short ({length} bytes)")
        raw = dbfile.get(basepos + length - FOOTER_SIZE, FOOTER_SIZE)
        if len(raw) != FOOTER_SIZE:
            raise CorruptSparseColumnError("truncated footer")
        magic, version, code, flags, dim, count, data_len = _FOOTER.unpack(raw)
        if magic != MAGIC:
            raise CorruptSparseColumnError("bad magic")
        if version != FORMAT_VERSION:
            raise CorruptSparseColumnError(f"unsupported version {version}")
        if _CODE_TO_DTYPE.get(code) != dtype:
            raise CorruptSparseColumnError(f"dtype code {code} does not match {dtype!r}")
        if flags != 0:
            raise CorruptSparseColumnError(f"unknown flags {flags:#x}")
        if dim != dimension:
            raise CorruptSparseColumnError(f"dimension {dim} does not match {dimension}")
        if count != doccount:
            raise CorruptSparseColumnError(f"doccount {count} does not match {doccount}")
        table_len = 8 * (count + 1)
        if data_len + table_len + FOOTER_SIZE != length:
            raise CorruptSparseColumnError("column length inconsistent with footer")
        self._data_len = data_len
        self._offsets = self._read_offsets(basepos + data_len, count)

    def _read_offsets(self, pos: int, count: int) -> tuple[int, ...]:
        raw = self._dbfile.get(pos, 8 * (count + 1))
        if len(raw) != 8 * (count + 1):
            raise CorruptSparseColumnError("truncated offset table")
        offsets = struct.unpack(f"<{count + 1}Q", raw)
        if offsets[0] != 0 or offsets[-1] != self._data_len:
            raise CorruptSparseColumnError("offset table does not span the records")
        for prev, cur in zip(offsets, offsets[1:], strict=False):
            if cur < prev + 4:
                raise CorruptSparseColumnError("offsets not increasing")
        return offsets

    def __getitem__(self, docnum: int) -> bytes:
        if docnum < 0:
            raise IndexError(docnum)
        if docnum >= self._doccount:
            return MISSING_RECORD
        start = self._offsets[docnum]
        size = self._offsets[docnum + 1] - start
        data = self._dbfile.get(self._basepos + start, size)
        if len(data) != size:
            raise CorruptSparseColumnError(f"truncated record {docnum}")
        return data

    def __iter__(self) -> Generator[bytes, None, None]:
        for i in range(self._doccount):
            yield self[i]

    def _header(self, docnum: int) -> int:
        head = self._dbfile.get(self._basepos + self._offsets[docnum], 4)
        if len(head) != 4:
            raise CorruptSparseColumnError(f"truncated record {docnum}")
        return int(struct.unpack("<I", head)[0])

    def has_value(self, docnum: int) -> bool:
        """Return True if ``docnum`` has a vector (empty counts as a value)."""
        if docnum < 0 or docnum >= self._doccount:
            return False
        return self._header(docnum) != MISSING_NNZ

    def nnz(self, docnum: int) -> int:
        """Return the number of active dimensions (0 for empty or missing)."""
        if docnum < 0 or docnum >= self._doccount:
            return 0
        n = self._header(docnum)
        return 0 if n == MISSING_NNZ else n

    def decode(
        self, docnum: int, validate: bool = True
    ) -> tuple[tuple[int, ...], tuple[float, ...]] | None:
        """Decode a document into ``(indices, weights)``.

        Args:
            docnum: Document number.
            validate: Check indices and weights; when False only the sizes
                are checked.

        Returns:
            ``None`` for a missing value, ``((), ())`` for an empty vector.

        Raises:
            CorruptSparseColumnError: If the record is corrupt.
        """
        data = self[docnum]
        if validate:
            return _decode_record(data, self._dimension, self._dtype, CorruptSparseColumnError)
        _, fmt, itemsize = _DTYPES[self._dtype]
        nnz = struct.unpack_from("<I", data, 0)[0]
        if nnz == MISSING_NNZ:
            if len(data) != 4:
                raise CorruptSparseColumnError(f"record {docnum} size mismatch")
            return None
        if len(data) != 4 + nnz * (4 + itemsize):
            raise CorruptSparseColumnError(f"record {docnum} size mismatch")
        return (
            struct.unpack_from(f"<{nnz}I", data, 4),
            struct.unpack_from(f"<{nnz}{fmt}", data, 4 + 4 * nnz),
        )

    def verify(self) -> None:
        """Validate every record.

        Raises:
            CorruptSparseColumnError: On the first invalid record.
        """
        for i in range(self._doccount):
            self.decode(i, validate=True)


__all__ = [
    "CorruptSparseColumnError",
    "SparseVectorColumn",
    "SparseVectorError",
    "SparseVectorReader",
    "SparseVectorWriter",
]
