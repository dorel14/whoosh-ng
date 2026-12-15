---
title: "SparseVectorColumn"
sidebar_position: 205
---

# SparseVectorColumn

`whoosh_modern.columns.SparseVectorColumn` stores one variable-length sparse
vector per document (for example SPLADE embeddings over a 30,522-term
vocabulary). It is **storage only**: there is no sparse search or sparse
inverted index. It does not import numpy.

A dense `float32` vector over 30,522 dimensions costs 122,088 bytes per
document; a typical sparse vector with 50 active dimensions costs 412 bytes
plus 8 bytes of offset.

## Usage

```python
from whoosh import fields
from whoosh_modern.columns import SparseVectorColumn


class SparseField(fields.STORED):
    def __init__(self):
        super().__init__()
        self.column_type = SparseVectorColumn(dimension=30522, dtype="float16")

    def to_column_value(self, value):
        return value  # dict, (indices, weights) tuple, None or bytes
```

Accepted values: a mapping `{index: weight}`, a tuple `(indices, weights)`,
`None` (missing) or an already encoded record (`bytes`, validated).
`default_value()` is `None`. Indices must be integers, strictly increasing
(unique) and in `[0, dimension)`; weights must be finite and fit the dtype.
Supported dtypes are `float32` and `float16`. Violations raise
`SparseVectorError` (a `ValueError`).

## Reading

The index reader returns a `SparseVectorReader`:

- `reader[docnum]`: raw record bytes (what segment merging feeds back to the
  writer).
- `decode(docnum, validate=True)`: `(indices, weights)`, `((), ())` for an
  empty vector, `None` for a missing value.
- `has_value(docnum)`, `nnz(docnum)`, `verify()`.

A truncated or corrupt column raises `CorruptSparseColumnError` (a subclass of
`SparseVectorError`); the reader never returns garbage silently.

## Binary format (version 1)

All integers are little-endian.

```text
[records][offset table][footer: 32 bytes]
```

- Record: `nnz:u32`, `indices:u32[nnz]`, `weights:(f32|f16)[nnz]`. Records are
  not aligned.
- Offset table: `doccount + 1` `u64` entries relative to the records region;
  the last one is a sentinel equal to `data_len`.
- Footer: magic `WSPVCOL1`, `version:u16` (1), `dtype_code:u8` (1 = float32,
  2 = float16), `flags:u8` (0), `dimension:u32`, `doccount:u64`,
  `data_len:u64`.

Example (float32, indices `[184, 921]`, weights `[0.83, 1.27]`):

```text
02000000  b8000000 99030000  e17a543f 5c8fa23f
```

### Empty versus missing

`nnz = 0` is an explicit empty vector. `nnz = 0xFFFFFFFF` (a record of four
bytes) marks a missing value: documents without a value, gaps and `None`.

### Writer lifecycle

The codec calls `finish(doccount)` once when the segment closes. `finish` pads
missing documents, writes the offset table and the footer, and is idempotent
for the same `doccount`.
