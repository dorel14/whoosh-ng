"""Check the per-segment vector cache (#675).

Author: dorel14
Version: 1.0.0
"""

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from whoosh import fields, query
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh_modern.fields import VECTOR
from whoosh_modern.searching import vector_searcher as module
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.searching.vector_searcher import VectorCache, VectorSearcher

QUERY = [1.0, 0.2]


def _vector(number: int) -> list[float]:
    return [float(np.cos(number / 10)), float(np.sin(number / 10))]


def _commit(ix: Any, add: tuple[int, ...] = (), delete: tuple[int, ...] = ()) -> None:
    """Commit without merging: one new segment if documents are added."""
    w = ix.writer()
    for number in delete:
        w.delete_by_term("id", str(number))
    for number in add:
        w.add_document(id=str(number), tag="odd" if number % 2 else "even", e=_vector(number))
    w.commit(merge=False)


@pytest.fixture(params=["ram", "file"])
def ix(request: pytest.FixtureRequest, tmp_path: Path) -> Any:
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True),
        tag=fields.KEYWORD,
        e=VECTOR(dimension=2, normalized=True),
    )
    if request.param == "ram":
        index = RamStorage().create_index(schema)
    else:
        index = FileStorage(str(tmp_path)).create_index(schema)
    _commit(index, add=(1, 2, 3))
    _commit(index, add=(4, 5))
    return index


@pytest.fixture
def loaded(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the size of each segment read."""
    sizes: list[int] = []
    load: Callable = module._load_block

    def spy(reader: Any, *args: Any, **kwargs: Any) -> Any:
        sizes.append(reader.doc_count_all())
        return load(reader, *args, **kwargs)

    monkeypatch.setattr(module, "_load_block", spy)
    return sizes


def _assert_same_as_fresh(ix: Any, cache: VectorCache) -> None:
    """A cached searcher gives the hits of one built without a cache."""
    with ix.searcher() as s:
        cached = VectorSearcher(s.reader(), "e", cache=cache)
        fresh = VectorSearcher(s.reader(), "e")
        odd = [1, 3]
        for k in (1, 3, 10):
            for options in ({}, {"allowed": odd}, {"excluded": odd}, {"allowed": []}):
                got = cached.search(QUERY, k=k, **options)
                expected = fresh.search(QUERY, k=k, **options)
                assert [d for d, _ in got] == [d for d, _ in expected]
                assert [x for _, x in got] == pytest.approx([x for _, x in expected])


def test_only_new_segments_are_read(ix: Any, loaded: list[int]) -> None:
    cache = VectorCache()

    def build() -> list[int]:
        loaded.clear()
        with ix.searcher() as s:
            VectorSearcher(s.reader(), "e", cache=cache)
        return list(loaded)

    assert build() == [3, 2]
    assert build() == []
    _commit(ix, add=(6,))
    assert build() == [1]
    _commit(ix, delete=(2,))
    assert build() == []
    _commit(ix, add=(4,), delete=(4,))
    assert build() == [1]
    _assert_same_as_fresh(ix, cache)


def test_merged_segments_are_released(ix: Any) -> None:
    cache = VectorCache()
    _assert_same_as_fresh(ix, cache)
    assert len(cache) == 2
    ix.optimize()
    _assert_same_as_fresh(ix, cache)
    assert len(cache) == 1
    cache.clear()
    assert len(cache) == 0


def test_older_searcher_keeps_its_own_view(ix: Any) -> None:
    cache = VectorCache()
    with ix.searcher() as old:
        before = VectorSearcher(old.reader(), "e", cache=cache)
    _commit(ix, add=(6,), delete=(1,))
    _assert_same_as_fresh(ix, cache)
    assert sorted(d for d, _ in before.search(QUERY, k=10)) == [0, 1, 2, 3, 4]


def test_hybrid_searcher_with_cache(ix: Any) -> None:
    cache = VectorCache()
    _commit(ix, delete=(3,))
    with ix.searcher() as s:
        cached = HybridSearcher(s, vector_column="e", vector_cache=cache)
        fresh = HybridSearcher(s, vector_column="e")
        odd = query.Term("tag", "odd")
        for options in ({}, {"filter": odd}, {"mask": odd}):
            got = cached.search("nothing", query_vector=QUERY, **options)
            expected = fresh.search("nothing", query_vector=QUERY, **options)
            assert [r.doc_id for r in got] == [r.doc_id for r in expected]
            assert got
        with pytest.raises(ValueError, match="vector_cache"):
            HybridSearcher(s, vector_cache=cache)
        with pytest.raises(ValueError, match="vector_cache"):
            HybridSearcher(
                s,
                vector_column="e",
                vector_cache=cache,
                vector_searcher=VectorSearcher(s.reader(), "e"),
            )


def test_cache_shared_between_threads(ix: Any) -> None:
    cache = VectorCache()
    errors: list[Exception] = []

    def work() -> None:
        try:
            for _ in range(30):
                with ix.searcher() as s:
                    found = VectorSearcher(s.reader(), "e", cache=cache).search(QUERY, k=100)
                    assert len(found) == s.doc_count()
        except Exception as error:  # reported to the test thread
            errors.append(error)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for number in range(6, 16):
        _commit(ix, add=(number,))
    for thread in threads:
        thread.join()
    assert errors == []
    _assert_same_as_fresh(ix, cache)
