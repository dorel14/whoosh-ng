"""Tests for whoosh_modern.introspection."""

from __future__ import annotations

import pytest

from whoosh.fields import BOOLEAN, DATETIME, ID, KEYWORD, NUMERIC, STORED, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.introspection import (
    MAX_PAGE,
    FieldInfo,
    browse,
    describe_schema,
    index_stats,
)


@pytest.fixture
def ix():
    schema = Schema(
        id=ID(stored=True, unique=True),
        title=TEXT(stored=True),
        tags=KEYWORD(stored=True, sortable=True),
        year=NUMERIC(int, stored=True),
        when=DATETIME,
        flag=BOOLEAN,
        raw=STORED,
    )
    schema.add("tag_*", ID(stored=True), glob=True)
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        writer.add_document(id="0", title="red apple red", tags="fruit", year=2001, raw={"a": 1})
        writer.add_document(id="1", title="green apple", tags="fruit", year=2002)
        writer.add_document(id="2", title="blue sky", tags="weather", year=2003, tag_x="x")
    return index


def test_describe_schema_reports_each_field(ix) -> None:
    infos = {info.name: info for info in describe_schema(ix.schema)}
    assert infos["title"] == FieldInfo(
        name="title",
        type="TEXT",
        kind="text",
        indexed=True,
        stored=True,
        unique=False,
        sortable=False,
        scorable=True,
        analyzer="CompositeAnalyzer",
    )
    assert infos["id"].unique
    assert infos["id"].kind == "text"
    assert infos["tags"].sortable
    assert infos["year"].kind == "numeric"
    assert infos["when"].kind == "numeric"
    assert infos["flag"].kind == "boolean"
    assert infos["raw"].kind == "stored"
    assert not infos["raw"].indexed
    assert infos["tag_*"].dynamic


def test_describe_schema_detects_vector_and_sparse_fields() -> None:
    pytest.importorskip("numpy")
    from whoosh_modern.fields.vector import VECTOR
    from whoosh_modern.sparse.field import SPARSE

    infos = {i.name: i for i in describe_schema(Schema(v=VECTOR(dimension=4), s=SPARSE()))}
    assert (infos["v"].kind, infos["v"].dimension) == ("vector", 4)
    assert infos["s"].kind == "sparse"


def test_index_stats_counts_terms_of_text_fields(ix) -> None:
    stats = index_stats(ix, top_terms=2)
    assert (stats.doc_count, stats.deleted_count) == (3, 0)
    assert stats.segment_count == 1
    by_name = {f.name: f for f in stats.fields}
    assert "year" not in by_name  # numeric terms are not counted
    title = by_name["title"]
    assert title.distinct_terms == 5  # red apple green blue sky
    assert title.total_terms == 7
    assert title.average_length == pytest.approx(7 / 3)
    assert title.top_terms == [("red", 2.0), ("apple", 2.0)]


def test_index_stats_without_top_terms_and_with_deletions(ix) -> None:
    with ix.writer() as writer:
        writer.delete_by_term("id", "2")
    stats = index_stats(ix)
    assert (stats.doc_count, stats.deleted_count) == (2, 1)
    assert all(f.top_terms == [] for f in stats.fields)


def test_index_stats_on_empty_index() -> None:
    index = RamStorage().create_index(Schema(title=TEXT))
    stats = index_stats(index, top_terms=3)
    assert stats.doc_count == 0
    assert stats.fields[0].average_length is None


def test_browse_pages_skip_deleted_documents(ix) -> None:
    with ix.writer() as writer:
        writer.delete_by_term("id", "0")
    page = browse(ix, offset=0, limit=1)
    assert page.total == 2
    assert [fields["id"] for _docnum, fields in page.documents] == ["1"]
    assert [f["id"] for _d, f in browse(ix, offset=1, limit=5).documents] == ["2"]
    assert browse(ix, offset=5).documents == []


@pytest.mark.parametrize(("offset", "limit"), [(-1, 10), (0, 0), (0, MAX_PAGE + 1)])
def test_browse_rejects_bad_ranges(ix, offset: int, limit: int) -> None:
    with pytest.raises(ValueError, match="offset|limit"):
        browse(ix, offset=offset, limit=limit)
