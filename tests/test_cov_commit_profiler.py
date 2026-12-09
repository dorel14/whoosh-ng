"""CommitProfilerV2 / TermStatistics / profile_commit against real writers."""

import pytest

from whoosh import fields, index
from whoosh_modern.profiling.commit import CommitProfilerV2, profile_commit
from whoosh_modern.profiling.commit.profiler import TermStatistics


def test_term_statistics_buckets_and_percentiles():
    ts = TermStatistics()
    assert ts.avg_postings_per_term == 0.0
    assert ts.avg_blocks_per_term == 0.0
    assert ts.percentile(0.5) == 0
    for postings, blocks in [(1, 1), (3, 1), (8, 1), (10, 1), (30, 1), (60, 1), (100, 1), (500, 4)]:
        ts.record_term(postings, blocks)
    d = ts.to_dict()
    assert d["terms"] == 8
    assert d["postings"] == 712
    assert d["blocks"] == 11
    assert d["size_buckets"] == {
        "1": 1,
        "2-4": 1,
        "5-8": 1,
        "9-16": 1,
        "17-32": 1,
        "33-64": 1,
        "65-128": 1,
        "129+": 1,
    }
    assert d["size_bucket_blocks"]["129+"] == 4
    assert d["avg_postings_per_term"] == 89.0
    assert d["max_postings_per_term"] == 500
    assert d["p50_postings_per_term"] == 30
    assert "129+ postings" in ts.report()


def test_callback_stage_mapping_and_report_order():
    p = CommitProfilerV2()
    p.callback("merge")
    p.callback("segment", started=True)
    p.callback("segment", started=False)  # ignored
    p.callback("toc", started=True)
    p.callback("finish")  # ignored
    p.callback("custom_stage")
    p.stop_active()
    names = list(p.to_dict()["steps"])
    assert names == ["segment_merge", "flush", "toc_update", "custom_stage"]
    rep = p.report()
    # preferred order first, unknown steps last
    assert (
        rep.index("segment_merge")
        < rep.index("flush")
        < rep.index("toc_update")
        < rep.index("custom_stage")
    )


def test_step_context_managers_and_totals():
    p = CommitProfilerV2()
    with p.flush():
        pass
    with p.segment_write():
        pass
    with p.segment_merge():
        pass
    with p.metadata():
        pass
    with p.step("x"):
        pass
    assert list(p.to_dict()["steps"]) == [
        "flush",
        "segment_write",
        "segment_merge",
        "metadata",
        "x",
    ]
    assert p.total_time >= 0
    assert p.bytes_per_second == 0.0
    p.record_segment(2048)
    p.record_segment(1024)
    assert (p.segment_count, p.bytes_written) == (2, 3072)
    assert "Segments: 2" in p.report()
    assert p.to_dict()["bytes_written"] == 3072


def _writer(tmp_path, n=20):
    schema = fields.Schema(body=fields.TEXT, tag=fields.ID(stored=True))
    ix = index.create_in(str(tmp_path), schema)
    w = ix.writer()
    for i in range(n):
        w.add_document(body=f"common alpha word{i % 5}", tag=str(i))
    return ix, w


def test_profile_commit_with_term_stats_matches_index_content(tmp_path):
    ix, w = _writer(tmp_path)
    prof = profile_commit(w, collect_term_stats=True)
    # commit really happened
    with ix.searcher() as s:
        assert s.doc_count() == 20
    d = prof.to_dict()
    assert {"write_postings", "write_terms"} <= set(d["steps"])
    # every term got a finish_postings call
    assert d["finish_postings_count"] == d["term_stats"]["terms"] > 0
    # "common" and "alpha" appear in all 20 docs; postings are summed over terms
    ts = d["term_stats"]
    assert ts["max_postings_per_term"] == 20
    assert d["add_posting_count"] == ts["postings"]
    assert "TERM STATISTICS" in prof.report()


def test_profile_commit_without_term_stats_and_unpatches(tmp_path):
    ix, w = _writer(tmp_path, n=5)
    orig_flush = w._flush_segment.__func__ if hasattr(w._flush_segment, "__func__") else None
    prof = profile_commit(w)
    assert prof.term_stats is None
    assert "term_stats" not in prof.to_dict()
    assert prof.add_posting_count == 0  # not instrumented without term stats
    assert orig_flush is None or w._flush_segment.__func__ is orig_flush
    with ix.searcher() as s:
        assert s.doc_count() == 5


def test_profiler_profile_method(tmp_path):
    ix, w = _writer(tmp_path, n=3)
    prof = CommitProfilerV2()
    prof.profile(w)
    assert "write_postings" in prof.to_dict()["steps"]
    with ix.searcher() as s:
        assert s.doc_count() == 3
