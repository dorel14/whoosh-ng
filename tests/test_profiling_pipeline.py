"""Pipeline profilers: unified, indexing path and simulated pipeline."""

from __future__ import annotations

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.index import FileIndex
from whoosh_modern.profiling import (
    IndexingPathProfiler,
    IndexingPipelineProfiler,
    UnifiedPipelineProfiler,
)


def _schema() -> fields.Schema:
    return fields.Schema(
        title=fields.TEXT(stored=True, spelling=True),
        tag=fields.ID(stored=True),
        n=fields.NUMERIC(stored=True, sortable=True),
        body=fields.TEXT(vector=True),
    )


def _docs(count: int = 4) -> list[dict[str, object]]:
    return [
        {
            "title": f"alpha beta gamma {i}",
            "tag": f"t{i}",
            "n": i,
            "body": "one two two three",
        }
        for i in range(count)
    ]


def _ix() -> FileIndex:
    return RamStorage().create_index(_schema())


def test_unified_profiler_matches_real_index_and_counts() -> None:
    ix = _ix()
    writer = ix.writer()
    original = writer.add_document
    with UnifiedPipelineProfiler(writer) as prof:
        assert writer.add_document is not original
        for doc in _docs():
            prof.profile_document(doc)
    assert writer.add_document == original
    assert writer.docnum == 4
    writer.commit()

    with ix.searcher() as s:
        assert s.doc_count() == 4
        assert s.document(tag="t2")["title"] == "alpha beta gamma 2"

    d = prof.to_dict()
    assert d["doc_count"] == 4
    # title: alpha, beta, gamma (the 1-char number is dropped by minsize)
    assert d["field_counts"]["title"] == 12
    assert d["field_counts"]["tag"] == 4
    assert d["field_counts"]["body"] == 12  # three distinct terms per doc
    assert set(d["categories"]) == {"field_index", "pool_add", "perdoc", "other"}
    assert d["categories"]["other"] > 0  # spelling + vector + column
    assert sum(d["percentages"].values()) <= 100.0 + 1e-6
    assert d["per_document_avg_ms"] == pytest.approx(d["total_time"] / 4 * 1000)

    rep = prof.report()
    assert "Documents profiled: 4" in rep
    assert "Per-field breakdown:" in rep
    for name in ("title", "tag", "n", "body"):
        assert name in rep


def test_unified_profiler_empty_and_idempotent_patch() -> None:
    writer = _ix().writer()
    prof = UnifiedPipelineProfiler(writer)
    assert prof.report() == "No documents profiled."
    d = prof.to_dict()
    assert d["doc_count"] == 0
    assert d["per_document_avg_ms"] == 0
    prof._patch()
    patched = writer.add_document
    prof._patch()  # second call is a no-op
    assert writer.add_document is patched
    prof._unpatch()
    prof._unpatch()
    writer.cancel()


def test_unified_profiler_skips_none_and_private_fields_and_stored_override() -> None:
    ix = _ix()
    writer = ix.writer()
    with UnifiedPipelineProfiler(writer) as prof:
        writer.add_document(title="hello", tag=None, _boost=2.0, _stored_title="custom")
    writer.commit()
    assert prof.to_dict()["field_counts"] == {"title": 1}
    with ix.searcher() as s:
        assert s.documents()  # one doc
        assert next(iter(s.documents()))["title"] == "custom"


def test_unified_profiler_cancels_doc_on_value_error() -> None:
    writer = _ix().writer()
    with UnifiedPipelineProfiler(writer) as prof, pytest.raises(ValueError, match="."):
        writer.add_document(title="x", n="not-a-number")
    assert prof.to_dict()["doc_count"] == 0
    writer.cancel()


def test_unified_profiler_rejects_unknown_field() -> None:
    writer = _ix().writer()
    with UnifiedPipelineProfiler(writer), pytest.raises(Exception, match="nope"):
        writer.add_document(nope="x")
    writer.cancel()


def test_indexing_path_profiler_counts() -> None:
    ix = _ix()
    writer = ix.writer()
    with IndexingPathProfiler(writer) as prof:
        for doc in _docs(3):
            prof.profile_document(doc)
    writer.commit()
    with ix.searcher() as s:
        assert s.doc_count() == 3

    d = prof.to_dict()
    assert d["doc_count"] == 3
    # term_count is cumulative per doc: sum of running counts across docs
    assert d["term_count"] > 0
    assert set(d["breakdown"]) >= {"field_index", "pool_add", "perdoc_field", "column"}
    for entry in d["breakdown"].values():
        assert entry["time"] >= 0
    rep = prof.report()
    assert "Documents profiled: 3" in rep
    assert "PostingPool.add()" in rep
    assert "Column values" in rep
    assert "title" in rep
    assert "body" in rep
    assert "Other (schema/boost/validation)" in rep


def test_indexing_path_profiler_empty_and_errors() -> None:
    writer = _ix().writer()
    prof = IndexingPathProfiler(writer)
    assert prof.report() == "No documents profiled."
    assert prof.to_dict()["per_document_avg_ms"] == 0
    prof._patch()
    prof._patch()
    prof._unpatch()
    with prof:
        with pytest.raises(ValueError, match="."):
            writer.add_document(n="bad")
        writer.add_document(title="ok", tag=None)
    assert prof.to_dict()["doc_count"] == 1
    writer.cancel()


def test_indexing_pipeline_profiler_stages() -> None:
    schema = fields.Schema(
        title=fields.TEXT,
        kw=fields.KEYWORD,
        tag=fields.ID,
        n=fields.NUMERIC,
        flag=fields.BOOLEAN,
    )
    prof = IndexingPipelineProfiler(schema)
    assert prof.report() == "No documents profiled."
    assert prof.to_dict()["per_document_avg_ms"] == 0

    doc = {
        "title": "Hello World",
        "kw": ["a", "b"],
        "tag": 5,
        "n": 3,
        "flag": 1,
        "unknown": "ignored",
    }
    analyzed = prof._analyze_document(doc)
    assert analyzed["title"] == ["hello", "world"]
    assert "tag" not in analyzed  # int value is not analyzed
    assert len(analyzed["kw"]) == 2
    values = prof._process_schema(doc, analyzed)
    assert "unknown" not in values
    assert values["tag"] == 5
    converted = prof._convert_fields(values)
    assert converted["tag"] == "5"
    assert converted["n"] == 3.0
    assert converted["flag"] is True
    assert converted["title"] == "hello world"
    assert isinstance(converted["kw"], str)

    for _ in range(3):
        prof.profile_document(doc)
    d = prof.to_dict()
    assert d["doc_count"] == 3
    parts = (
        d["analyzer_time"]
        + d["schema_time"]
        + d["field_conversion_time"]
        + d["posting_creation_time"]
    )
    assert d["total_time"] == pytest.approx(parts)
    assert d["per_document_avg_ms"] == pytest.approx(d["total_time"] / 3 * 1000)
    rep = prof.report()
    assert "Documents profiled: 3" in rep
    assert "p50:" in rep
    assert "p99:" in rep
    assert "max:" in rep


@pytest.mark.parametrize("cls", [UnifiedPipelineProfiler, IndexingPathProfiler])
def test_profiled_documents_survive_commit(cls: type) -> None:
    ix = _ix()
    writer = ix.writer()
    with cls(writer) as prof:
        prof.profile_document({"title": "kept", "tag": "a", "n": 1, "body": "b"})
    writer.commit()
    with ix.searcher() as s:
        assert s.doc_count() == 1


def test_indexing_pipeline_profiler_datetime_field() -> None:
    import datetime

    prof = IndexingPipelineProfiler(fields.Schema(when=fields.DATETIME))
    prof.profile_document({"when": datetime.datetime(2020, 1, 1)})
    assert prof.to_dict()["doc_count"] == 1


def test_pipeline_profiler_numeric_given_as_string() -> None:
    prof = IndexingPipelineProfiler(fields.Schema(n=fields.NUMERIC, t=fields.TEXT))
    prof.profile_document({"n": "3", "t": "a b"})
    analyzed = prof._analyze_document({"n": "3", "t": "a b"})
    assert "n" not in analyzed
    assert prof._convert_fields({"n": "3"}) == {"n": 3.0}
