"""Tests that StructFile.read_pickle enforces the restricted unpickler."""

from __future__ import annotations

import os
import pickle
from io import BytesIO

import pytest

from whoosh import fields, index
from whoosh.filedb.structfile import StructFile


class _Evil:
    def __reduce__(self):
        return (os.system, ("echo pwned",))


def _roundtrip_file(*objs):
    sf = StructFile(BytesIO())
    for o in objs:
        sf.write_pickle(o)
    sf.seek(0)
    return sf


def test_roundtrip_basic_types():
    sf = _roundtrip_file({"a": 1, "b": (2, 3)}, (1, "x", None), [1, 2, 3])
    assert sf.read_pickle() == {"a": 1, "b": (2, 3)}
    assert sf.read_pickle() == (1, "x", None)
    assert sf.read_pickle() == [1, 2, 3]


def test_consumes_exactly_one_pickle():
    sf = StructFile(BytesIO())
    sf.write_pickle([1, 2])
    sf.write_byte(7)
    sf.seek(0)
    assert sf.read_pickle() == [1, 2]
    assert sf.read_byte() == 7


def test_malicious_pickle_rejected(monkeypatch):
    monkeypatch.delenv("WHOOSH_NG_UNSAFE_PICKLE", raising=False)
    sf = _roundtrip_file(_Evil())
    called = []
    monkeypatch.setattr(os, "system", lambda *a, **k: called.append(a))
    with pytest.raises(pickle.UnpicklingError):
        sf.read_pickle()
    assert not called


def test_index_end_to_end(tmp_path):
    schema = fields.Schema(
        title=fields.TEXT(stored=True),
        key=fields.ID(stored=True),
        num=fields.NUMERIC(sortable=True, stored=True),
    )
    ix = index.create_in(str(tmp_path), schema)
    nums = [5, 3, 9, 1, 7]
    w = ix.writer()
    for i, n in enumerate(nums[:3]):
        w.add_document(title=f"hello world {i}", key=str(i), num=n)
    w.commit()
    w = ix.writer()
    for i, n in enumerate(nums[3:], start=3):
        w.add_document(title=f"hello world {i}", key=str(i), num=n)
    w.commit(optimize=True)

    ix2 = index.open_dir(str(tmp_path))
    with ix2.searcher() as s:
        from whoosh.qparser import QueryParser

        q = QueryParser("title", schema).parse("hello")
        res = s.search(q, limit=None)
        assert len(res) == 5
        assert {r["key"] for r in res} == {"0", "1", "2", "3", "4"}
        col = s.reader().column_reader("num")
        assert sorted(col[d] for d in range(s.doc_count_all())) == sorted(nums)
        res = s.search(q, limit=None, sortedby="num")
        assert [r["num"] for r in res] == sorted(nums)
