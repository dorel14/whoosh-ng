"""Learned sparse retrieval (SPLADE-style) for Whoosh-NG.

Index sparse vectors in a :class:`SPARSE` field and search them with
:class:`SparseQuery` (dot product over the inverted index). Encode text
with :class:`LibEmbeddingSparseEncoder` or any :class:`SparseEncoder`.
"""

from __future__ import annotations

from whoosh_modern.sparse.encoders import LibEmbeddingSparseEncoder, SparseEncoder
from whoosh_modern.sparse.field import (
    SPARSE,
    EncodedSparse,
    SparseDotProduct,
    SparseModelMismatchError,
    SparseQuery,
    SparseWeights,
    to_sparse_dict,
)

__all__ = [
    "SPARSE",
    "EncodedSparse",
    "LibEmbeddingSparseEncoder",
    "SparseDotProduct",
    "SparseEncoder",
    "SparseModelMismatchError",
    "SparseQuery",
    "SparseWeights",
    "to_sparse_dict",
]
