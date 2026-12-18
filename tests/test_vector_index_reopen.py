"""Regression tests for #572: indexes with a VECTOR field must reopen.

whoosh-ng 7.0.x pickled ``numpy.float32`` (the ``VectorColumn`` scalar class)
into the index TOC, which the safe unpickler refused on ``open_dir``.
"""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pytest

from whoosh.fields import ID, Schema
from whoosh.index import create_in, open_dir
from whoosh.util import safe_pickle
from whoosh.util.safe_pickle import UnsafePickleError, register_safe_module, safe_loads
from whoosh_modern.columns.vector_column import VectorColumn
from whoosh_modern.fields import VECTOR
from whoosh_modern.searching.vector_searcher import VectorSearcher


@pytest.mark.parametrize("normalized", [False, True])
@pytest.mark.parametrize("dtype", ["float32", "float16"])
def test_vector_index_reopens_and_searches(tmp_path: Path, normalized: bool, dtype: str) -> None:
    schema = Schema(
        id=ID(stored=True),
        v=VECTOR(stored=True, dimension=4, normalized=normalized, dtype=dtype),
    )
    ix = create_in(str(tmp_path), schema)
    with ix.writer() as writer:
        writer.add_document(id="a", v=[1.0, 0.0, 0.0, 0.0])
        writer.add_document(id="b", v=[0.0, 1.0, 0.0, 0.0])

    reopened = open_dir(str(tmp_path))
    with reopened.reader() as reader:
        hits = VectorSearcher(reader, "v").search([1.0, 0.0, 0.0, 0.0], k=1)
    assert len(hits) == 1
    assert reopened.schema["v"].column_type.dtype == dtype


def test_vector_column_pickle_has_no_numpy_class() -> None:
    data = pickle.dumps(VectorColumn(dimension=4, dtype="float16"))
    assert b"numpy" not in data
    column = safe_loads(data)
    assert column._np_dtype is np.float16  # pyright: ignore[reportPrivateUsage]
    assert column.default_value().dtype == np.float16


def test_old_7_0_vector_column_pickle_still_loads() -> None:
    # 7.0.x indexes already contain numpy.float32 in their TOC.
    column = VectorColumn(dimension=4)
    state = dict(column.__dict__)
    data = pickle.dumps(state)
    assert b"float32" in data
    assert safe_loads(data)["_np_dtype"] is np.float32


def test_register_safe_module_trusts_an_allowlisted_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(safe_pickle, "_SAFE_PREFIXES", list(safe_pickle._SAFE_PREFIXES))  # pyright: ignore[reportPrivateUsage]
    data = pickle.dumps(np.float64)
    with pytest.raises(UnsafePickleError):
        safe_loads(data)
    register_safe_module("numpy")
    assert safe_loads(data) is np.float64


def test_unknown_dtype_in_pickle_is_refused() -> None:
    column = VectorColumn(dimension=4)
    state = column.__getstate__()
    state["dtype"] = "float64"
    restored = VectorColumn.__new__(VectorColumn)
    with pytest.raises(ValueError, match="float64"):
        restored.__setstate__(state)
