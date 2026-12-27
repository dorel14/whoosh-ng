"""Check that a VectorSearcher serves other readers of an unchanged index (#673).

Author: dorel14
Version: 1.0.0
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from whoosh import fields, query
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh_modern.fields import VECTOR
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.searching.vector_searcher import VectorSearcher

QUERY = [1.0, 0.2]


def _schema(dimension: int = 2) -> fields.Schema:
    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        tag=fields.KEYWORD,
        e=VECTOR(dimension=dimension, normalized=True),
    )


def _add(ix: Any, *ids: str) -> None:
    """Add one segment holding the given documents."""
    w = ix.writer()
    for doc_id in ids:
        angle = int(doc_id) / 10
        vector = [float(np.cos(angle)), float(np.sin(angle))]
        w.add_document(id=doc_id, tag="odd" if int(doc_id) % 2 else "even", e=vector)
    w.commit(merge=False)


@pytest.fixture(params=["ram", "file"])
def make_index(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[[], Any]:
    """Return a factory of two-segment indexes."""
    count = 0

    def factory() -> Any:
        nonlocal count
        count += 1
        if request.param == "ram":
            ix = RamStorage().create_index(_schema())
        else:
            path = tmp_path / str(count)
            path.mkdir()
            ix = FileStorage(str(path)).create_index(_schema())
        _add(ix, "1", "2", "3")
        _add(ix, "4", "5")
        return ix

    return factory


def _ids(searcher: Any, vector_searcher: Any, **options: Any) -> list[tuple[str, float]]:
    hybrid = HybridSearcher(searcher, vector_column="e", vector_searcher=vector_searcher)
    hits = hybrid.search("nothing", query_vector=QUERY, limit=10, **options)
    return [(hit.doc_id, hit.score) for hit in hits]


@pytest.mark.parametrize(
    "options", [{}, {"filter": query.Term("tag", "odd")}, {"mask": query.Term("tag", "odd")}]
)
def test_reused_on_a_new_searcher(make_index: Callable[[], Any], options: dict) -> None:
    ix = make_index()
    with ix.searcher() as first:
        assert len(first.reader().leaf_readers()) == 2
        shared = VectorSearcher(first.reader(), "e")
    # The first searcher is closed: the matrix must not need its reader
    with ix.searcher() as second:
        assert shared.compatible_with(second.reader())
        fresh = VectorSearcher(second.reader(), "e")
        found = _ids(second, shared, **options)
        assert found
        assert found == _ids(second, fresh, **options)


@pytest.mark.parametrize(
    "change",
    [
        lambda ix: _add(ix, "6"),
        lambda ix: _delete(ix, "2"),
        lambda ix: _update(ix, "2"),
        lambda ix: ix.optimize(),
    ],
    ids=["add", "delete", "update", "merge"],
)
def test_refused_after_a_commit(make_index: Callable[[], Any], change: Callable) -> None:
    ix = make_index()
    with ix.searcher() as first:
        shared = VectorSearcher(first.reader(), "e")
    change(ix)
    with ix.searcher() as second:
        assert not shared.compatible_with(second.reader())
        with pytest.raises(ValueError, match="does not match"):
            HybridSearcher(second, vector_column="e", vector_searcher=shared)


def _delete(ix: Any, doc_id: str) -> None:
    w = ix.writer()
    w.delete_by_term("id", doc_id)
    w.commit(merge=False)


def _update(ix: Any, doc_id: str) -> None:
    w = ix.writer()
    w.delete_by_term("id", doc_id)
    w.add_document(id=doc_id, e=[0.0, 1.0])
    w.commit(merge=False)


def test_refused_on_another_index_of_the_same_generation(
    make_index: Callable[[], Any],
) -> None:
    first_ix, other_ix = make_index(), make_index()
    with first_ix.searcher() as first, other_ix.searcher() as other:
        assert first.reader().generation() == other.reader().generation()
        assert not VectorSearcher(first.reader(), "e").compatible_with(other.reader())


def test_refused_for_another_dimension() -> None:
    small = RamStorage().create_index(_schema())
    large = RamStorage().create_index(_schema(dimension=3))
    with small.searcher() as first, large.searcher() as second:
        assert not VectorSearcher(first.reader(), "e").compatible_with(second.reader())


def test_empty_index_is_reused() -> None:
    ix = RamStorage().create_index(_schema())
    with ix.searcher() as first:
        shared = VectorSearcher(first.reader(), "e")
    with ix.searcher() as second:
        assert shared.compatible_with(second.reader())
        assert _ids(second, shared) == []
    _add(ix, "1")
    with ix.searcher() as third:
        assert not shared.compatible_with(third.reader())
