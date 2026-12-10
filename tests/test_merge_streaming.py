"""Segment merges that stream postings must write the same index as the pool path.

``SegmentWriter.add_segment`` merges the already-sorted postings of existing
segments with the sorting pool's output at flush time. Each test builds the
same index twice, once with streaming and once through ``add_reader`` (the
pool), and compares everything a reader exposes.
"""

from __future__ import annotations

import random

import pytest

from whoosh import fields, index
from whoosh.writing.segment_writer import SegmentWriter


def _schema():
    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        body=fields.TEXT(stored=True, phrase=True, vector=True),
        tags=fields.KEYWORD(stored=True, commas=True),
        a_b=fields.KEYWORD,  # field names sorting differently as str and bytes
        ab=fields.KEYWORD,
        num=fields.NUMERIC(stored=True, sortable=True),
    )


def _doc(rng: random.Random, i: int) -> dict:
    words = [f"w{rng.randint(0, 60)}" for _ in range(rng.randint(2, 15))]
    return {
        "id": f"d{i}",
        "body": " ".join(words),
        "tags": ",".join(rng.sample(["red", "green", "blue", "x"], 2)),
        "a_b": rng.choice(["p", "q"]),
        "ab": rng.choice(["p", "r"]),
        "num": rng.randint(0, 1000),
    }


def _snapshot(ix) -> dict:
    with ix.reader() as r:
        postings = list(r.iter_postings())
        stored = list(r.all_stored_fields())
        lengths = [r.doc_field_length(d, "body") for d in r.all_doc_ids()]
        vectors = [list(r.vector_as("weight", d, "body")) for d in r.all_doc_ids()]
        nums = list(r.column_reader("num"))
        return {
            "segments": len(ix._segments()),
            "doc_count": r.doc_count(),
            "postings": postings,
            "stored": stored,
            "lengths": lengths,
            "vectors": vectors,
            "nums": nums,
        }


def _build(tmp_path, name: str, stream: bool, final_commit) -> dict:
    rng = random.Random(42)
    (tmp_path / name).mkdir()
    ix = index.create_in(str(tmp_path / name), _schema())
    old = SegmentWriter.stream_merges
    try:
        SegmentWriter.stream_merges = stream
        n = 0
        for _ in range(5):
            w = ix.writer()
            for _ in range(40):
                w.add_document(**_doc(rng, n))
                n += 1
            w.commit(merge=False)
        w = ix.writer()
        for i in range(0, n, 7):
            w.delete_by_term("id", f"d{i}")
        w.commit(merge=False)
        w = ix.writer()
        for _ in range(15):  # documents in the pool merged with streamed ones
            w.add_document(**_doc(rng, n))
            n += 1
        final_commit(w)
    finally:
        SegmentWriter.stream_merges = old
    return _snapshot(ix)


@pytest.mark.parametrize(
    "final_commit",
    [
        lambda w: w.commit(optimize=True),
        lambda w: w.commit(),  # MERGE_SMALL
        lambda w: w.commit(mergetype=__import__("whoosh.writing").writing.OPTIMIZE),
    ],
    ids=["optimize", "merge_small", "mergetype"],
)
def test_streamed_merge_matches_pool_merge(tmp_path, final_commit) -> None:
    streamed = _build(tmp_path, "s", True, final_commit)
    pooled = _build(tmp_path, "p", False, final_commit)
    assert streamed == pooled
    assert streamed["postings"]


def test_index_optimize_streams(tmp_path) -> None:
    rng = random.Random(1)
    ix = index.create_in(str(tmp_path), _schema())
    for start in (0, 30, 60):
        with ix.writer() as w:
            w.merge = False
            for i in range(start, start + 30):
                w.add_document(**_doc(rng, i))
    calls = []
    orig = SegmentWriter.add_segment

    def spy(self, segment):
        calls.append(segment)
        return orig(self, segment)

    SegmentWriter.add_segment = spy
    try:
        ix.optimize()
    finally:
        SegmentWriter.add_segment = orig
    assert len(calls) == 3
    assert len(ix._segments()) == 1
    with ix.searcher() as s:
        assert s.doc_count() == 90
        assert sorted(int(f["id"][1:]) for f in s.all_stored_fields()) == list(range(90))
