"""Coverage tests for whoosh.externalsort."""

import os
import random

import pytest

from whoosh import externalsort
from whoosh.externalsort import SortingPool, sort


def _data(n=200, seed=1):
    rnd = random.Random(seed)
    return [rnd.randint(0, 50) for _ in range(n)]


def test_in_memory_path():
    pool = SortingPool(maxsize=1000)
    for x in [3, 1, 2]:
        pool.add(x)
    assert pool.items() == [1, 2, 3]


def test_spill_to_disk_and_merge(tmp_path):
    data = _data()
    out = list(sort(data, maxsize=10, tempdir=str(tmp_path)))
    assert out == sorted(data)
    assert os.listdir(tmp_path) == []  # runs removed after merge


def test_reduce_runs_with_small_maxfiles(tmp_path):
    data = _data(300, 2)
    out = list(sort(data, maxsize=7, tempdir=str(tmp_path), maxfiles=3))
    assert out == sorted(data)
    assert os.listdir(tmp_path) == []


def test_pool_reusable(tmp_path):
    pool = SortingPool(maxsize=2, tempdir=str(tmp_path), prefix="p", suffix=".x")
    for x in [5, 4, 3, 2, 1]:
        pool.add(x)
    assert list(pool.items()) == [1, 2, 3, 4, 5]
    assert pool.runs == []
    for x in [9, 8, 7, 6]:
        pool.add(x)
    assert list(pool.items()) == [6, 7, 8, 9]


def test_cleanup_removes_runs(tmp_path):
    pool = SortingPool(maxsize=1, tempdir=str(tmp_path))
    for x in [3, 2, 1]:
        pool.add(x)
    pool.save()
    assert len(os.listdir(tmp_path)) >= 2
    os.remove(pool.runs[0])  # cleanup tolerates already-missing files
    pool.cleanup()
    assert os.listdir(tmp_path) == []


def test_save_empty_is_noop():
    pool = SortingPool()
    pool.save()
    assert pool.runs == []


def test_argument_validation():
    with pytest.raises(ValueError, match="maxsize"):
        SortingPool(maxsize=0)
    pool = SortingPool(maxsize=1)
    with pytest.raises(ValueError, match="maxfiles"):
        pool.items(maxfiles=1)
    with pytest.raises(ValueError, match="k=1"):
        pool.reduce_to(1, 1)
    with pytest.raises(ValueError, match="target"):
        pool.reduce_to(0, 2)


def test_imerge():
    assert list(externalsort.imerge([[1, 4], [2, 3], []])) == [1, 2, 3, 4]
