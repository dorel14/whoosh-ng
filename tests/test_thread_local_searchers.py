"""ThreadLocalSearchers: one reusable searcher per thread."""

from __future__ import annotations

import random
import threading

import pytest

from whoosh import fields, index
from whoosh.query import Or, Term
from whoosh.searching.thread_local import ThreadLocalSearchers

WORDS = [f"w{i}" for i in range(40)]


def _index(tmp_path):
    ix = index.create_in(str(tmp_path), fields.Schema(body=fields.TEXT))
    rng = random.Random(5)
    for _ in range(4):  # several segments, many posting blocks
        with ix.writer() as w:
            w.merge = False
            for _ in range(2000):
                w.add_document(body=" ".join(rng.choices(WORDS, k=30)))
    return ix


def test_reuses_per_thread_and_refreshes(tmp_path) -> None:
    ix = _index(tmp_path)
    ts = ThreadLocalSearchers(ix)
    first = ts.get()
    assert ts.get() is first
    other: list = []
    t = threading.Thread(target=lambda: other.append(ts.get()))
    t.start()
    t.join()
    assert other[0] is not first
    with ix.writer() as w:
        w.add_document(body="w1")
    fresh = ts.get()
    assert fresh is not first
    assert fresh.doc_count() == 8001
    assert first.is_closed
    ts.close()
    assert fresh.is_closed
    with pytest.raises(RuntimeError):
        ts.get()


def test_reopen_keeps_searcher_kwargs(tmp_path) -> None:
    from whoosh import scoring

    ix = _index(tmp_path)
    weighting = scoring.TF_IDF()
    ts = ThreadLocalSearchers(ix, weighting=weighting, closereader=True)
    with ix.writer() as w:
        w.add_document(body="w1")
    with ix.writer() as w:
        w.add_document(body="w2")
    first = ts.get()
    with ix.writer() as w:
        w.add_document(body="w3")
    fresh = ts.get()
    assert fresh is not first
    assert fresh.weighting is weighting
    assert fresh._closereader is True
    ts.close()


def test_finished_threads_searchers_are_closed(tmp_path) -> None:
    ix = _index(tmp_path)
    ts = ThreadLocalSearchers(ix)
    seen: list = []
    t = threading.Thread(target=lambda: seen.append(ts.get()))
    t.start()
    t.join()
    ts.get()  # a new thread-less entry triggers the sweep only on open
    t2 = threading.Thread(target=ts.get)
    t2.start()
    t2.join()
    assert seen[0].is_closed
    ts.close()


def test_concurrent_searches_match_sequential(tmp_path) -> None:
    ix = _index(tmp_path)
    queries = [Or([Term("body", WORDS[i]), Term("body", WORDS[(i * 7) % 40])]) for i in range(40)]
    with ix.searcher() as s:
        expected = [[h.docnum for h in s.search(q, limit=20)] for q in queries]
    ts = ThreadLocalSearchers(ix)
    failures: list[str] = []

    def worker(start: int) -> None:
        for _ in range(5):
            for i in range(start, len(queries), 8):
                try:
                    got = [h.docnum for h in ts.get().search(queries[i], limit=20)]
                    if got != expected[i]:
                        failures.append(f"wrong {i}")
                except Exception as exc:  # noqa: BLE001 - collect, assert below
                    failures.append(type(exc).__name__)

    threads = [threading.Thread(target=worker, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ts.close()
    assert failures == []
