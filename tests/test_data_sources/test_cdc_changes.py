"""Tests for CDC change events: soft deletes in SQL sources and SearchView.refresh."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest

from whoosh.fields import ID, NUMERIC, TEXT
from whoosh.query import Term
from whoosh_modern.data_sources.changes import Change, ChangeEventDataSource, split_soft_deleted
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.views.search import SearchView

ROWS = [
    (1, "alpha report", "2024-01-01", 0),
    (2, "beta report", "2024-01-02", 0),
    (3, "gamma report", "2024-01-03", 1),
]


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE docs (id TEXT, title TEXT, updated_at TEXT, deleted INTEGER)")
    conn.executemany(
        "INSERT INTO docs VALUES (?, ?, ?, ?)", [(str(i), t, u, d) for i, t, u, d in ROWS]
    )
    conn.commit()
    return conn


def _source(conn: sqlite3.Connection, **kwargs: Any) -> SQLSource:
    return SQLSource(
        connection=conn,
        query="SELECT * FROM docs",
        incremental_field="updated_at",
        id_field="id",
        **kwargs,
        allow_free_query=True,
    )


class TestChange:
    def test_factories(self) -> None:
        up = Change.upsert({"id": 1}, doc_id=1)
        assert (up.kind, up.doc_id, up.document) == ("upsert", 1, {"id": 1})
        down = Change.delete(2)
        assert (down.kind, down.doc_id, down.document) == ("delete", 2, None)

    @pytest.mark.parametrize(
        ("kind", "doc_id", "document"),
        [("update", 1, {}), ("upsert", 1, None), ("delete", None, None)],
    )
    def test_invalid_events_rejected(self, kind: Any, doc_id: Any, document: Any) -> None:
        with pytest.raises(ValueError, match="Change"):
            Change(kind, doc_id, document)

    def test_split_soft_deleted(self) -> None:
        assert split_soft_deleted({"id": 1, "del": None}, "del", "id") == Change.upsert(
            {"id": 1, "del": None}, 1
        )
        row = {"id": 1, "del": "2024-05-01"}
        assert split_soft_deleted(row, "del", "id") == Change.delete(1, row)

    def test_split_soft_deleted_needs_id(self) -> None:
        with pytest.raises(ValueError, match="id_field"):
            split_soft_deleted({"del": 1}, "del", None)
        with pytest.raises(ValueError, match="id_field"):
            split_soft_deleted({"id": None, "del": 1}, "del", "id")


class TestSQLSourceSoftDelete:
    def test_requires_id_field(self) -> None:
        with pytest.raises(DataSourceError, match="id_field"):
            SQLSource(
                connection=_db(),
                query="SELECT * FROM docs",
                deleted_column="deleted",
                allow_free_query=True,
            )

    def test_rejects_bad_identifier(self) -> None:
        with pytest.raises(DataSourceError):
            _source(_db(), deleted_column="deleted; DROP TABLE docs")

    def test_full_scan_skips_deleted_rows(self) -> None:
        source = _source(_db(), deleted_column="deleted")
        assert [d["id"] for d in source.iter_documents()] == ["1", "2"]
        batches = list(source.stream_batches(batch_size=2))
        assert [[d["id"] for d in b] for b in batches] == [["1", "2"]]

    def test_without_deleted_column_nothing_is_filtered(self) -> None:
        source = _source(_db())
        assert [d["id"] for d in source.iter_documents()] == ["1", "2", "3"]
        events = list(source.iter_change_events("2024-01-01"))
        assert [(e.kind, e.doc_id) for e in events] == [("upsert", "2"), ("upsert", "3")]

    def test_iter_changes_skips_deleted_rows(self) -> None:
        source = _source(_db(), deleted_column="deleted")
        assert [d["id"] for d in source.iter_changes("2024-01-01")] == ["2"]

    def test_iter_change_events_reports_deletes(self) -> None:
        source = _source(_db(), deleted_column="deleted")
        events = list(source.iter_change_events("2024-01-01"))
        assert [(e.kind, e.doc_id) for e in events] == [("upsert", "2"), ("delete", "3")]
        assert events[0].document is not None
        assert events[0].document["title"] == "beta report"
        assert isinstance(source, ChangeEventDataSource)


def _ids(view: SearchView) -> list[str]:
    with view._index.searcher() as searcher:  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
        return sorted(f["id"] for f in searcher.all_stored_fields())


class TestSearchViewRefresh:
    def _view(self, source: Any, tmp_path: Any) -> SearchView:
        view = SearchView(
            name="docs",
            source=source,
            fields={"id": ID(stored=True, unique=True)},
            incremental_field="updated_at",
        )
        view.build(str(tmp_path))
        return view

    def test_refresh_applies_soft_deletes(self, tmp_path: Any) -> None:
        conn = _db()
        view = self._view(_source(conn, deleted_column="deleted"), tmp_path)
        assert _ids(view) == ["1", "2"]

        conn.execute("UPDATE docs SET deleted = 1, updated_at = '9999-01-01' WHERE id = '2'")
        conn.execute("UPDATE docs SET title = 'alpha v2', updated_at = '9999-01-01' WHERE id = '1'")
        conn.commit()
        view._last_sync_value = "2025-01-01"  # pyright: ignore[reportPrivateUsage]

        assert view.refresh() == 2
        assert _ids(view) == ["1"]
        # the watermark is the highest incremental value seen, not the wall clock
        assert view._last_sync_value == "9999-01-01"  # pyright: ignore[reportPrivateUsage]
        assert view.refresh() == 0
        with view._index.searcher() as searcher:  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
            assert [h["id"] for h in searcher.search(Term("title", "v2"))] == ["1"]
            assert len(searcher.search(Term("title", "beta"))) == 0

    def test_refresh_deletes_numeric_ids(self, tmp_path: Any) -> None:
        class Events:
            id_field = "num"

            def discover_schema(self) -> Any:
                from whoosh.fields import Schema

                return Schema(num=NUMERIC(stored=True, unique=True), title=TEXT(stored=True))

            def iter_documents(self) -> Iterator[dict[str, Any]]:
                yield {"num": 1, "title": "one"}
                yield {"num": 2, "title": "two"}

            def iter_change_events(self, since: Any) -> Iterator[Change]:
                yield Change.delete(1)

        view = SearchView(name="n", source=Events(), incremental_field="num")
        view.build(str(tmp_path))
        assert view.refresh() == 1
        with view._index.searcher() as searcher:  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
            assert [f["num"] for f in searcher.all_stored_fields()] == [2]

    def test_delete_without_id_field_raises(self, tmp_path: Any) -> None:
        class NoId:
            def discover_schema(self) -> Any:
                from whoosh.fields import Schema

                return Schema(title=TEXT(stored=True))

            def iter_documents(self) -> Iterator[dict[str, Any]]:
                yield {"title": "x"}

            def iter_change_events(self, since: Any) -> Iterator[Change]:
                yield Change.delete(1)

        view = SearchView(name="n", source=NoId(), incremental_field="title")
        view.build(str(tmp_path))
        with pytest.raises(ValueError, match="id_field"):
            view.refresh()


class TestSQLAlchemySourceSoftDelete:
    def _source(self) -> Any:
        sqlalchemy = pytest.importorskip("sqlalchemy")
        from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

        # StaticPool shares the in-memory database with to_thread workers.
        engine = sqlalchemy.create_engine(
            "sqlite://",
            poolclass=sqlalchemy.pool.StaticPool,
            connect_args={"check_same_thread": False},
        )
        with engine.begin() as conn:
            conn.execute(
                sqlalchemy.text(
                    "CREATE TABLE docs (id TEXT, title TEXT, updated_at TEXT, deleted INTEGER)"
                )
            )
            for i, title, updated, deleted in ROWS:
                conn.execute(
                    sqlalchemy.text("INSERT INTO docs VALUES (:i, :t, :u, :d)"),
                    {"i": str(i), "t": title, "u": updated, "d": deleted},
                )
        return SQLAlchemySource(
            engine=engine,
            query="SELECT * FROM docs",
            incremental_field="updated_at",
            id_field="id",
            deleted_column="deleted",
            allow_free_query=True,
        )

    def test_requires_id_field(self) -> None:
        pytest.importorskip("sqlalchemy")
        from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

        with pytest.raises(DataSourceError, match="id_field"):
            SQLAlchemySource(
                engine=None, query="SELECT 1", deleted_column="deleted", allow_free_query=True
            )

    def test_scans_skip_deleted_rows(self) -> None:
        source = self._source()
        assert [d["id"] for d in source.iter_documents()] == ["1", "2"]
        assert [[d["id"] for d in b] for b in source.stream_batches(10)] == [["1", "2"]]
        assert [d["id"] for d in source.iter_changes("2024-01-01")] == ["2"]

    def test_change_events(self) -> None:
        events = list(self._source().iter_change_events("2024-01-01"))
        assert [(e.kind, e.doc_id) for e in events] == [("upsert", "2"), ("delete", "3")]

    def test_async_paths_skip_deleted_rows(self) -> None:
        import asyncio

        source = self._source()

        async def collect() -> tuple[list[Any], list[Any]]:
            docs = [d["id"] async for d in source.aiter_documents()]
            batches = [[d["id"] for d in b] async for b in source.astream_batches(10)]
            return docs, batches

        assert asyncio.run(collect()) == (["1", "2"], [["1", "2"]])
