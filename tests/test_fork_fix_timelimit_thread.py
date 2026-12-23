"""Regression test: TimeLimitCollector must not arm SIGALRM in a worker thread."""

import signal
import threading

from whoosh import collectors, fields, query
from whoosh.filedb.filestore import RamStorage


def test_timelimit_collector_in_worker_thread(monkeypatch):
    def fake_signal(signum, handler):
        if threading.current_thread() is not threading.main_thread():
            raise ValueError("signal only works in main thread")

    monkeypatch.setattr(signal, "SIGALRM", 14, raising=False)
    monkeypatch.setattr(signal, "signal", fake_signal)

    ix = RamStorage().create_index(fields.Schema(t=fields.TEXT))
    with ix.writer() as w:
        w.add_document(t="a b")
    errors = []

    def run():
        try:
            with ix.searcher() as s:
                c = collectors.TimeLimitCollector(s.collector(limit=5), timelimit=10)
                s.search_with_collector(query.Term("t", "a"), c)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    t = threading.Thread(target=run)
    t.start()
    t.join()
    assert errors == []
