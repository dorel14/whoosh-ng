"""Tests for schema drift detection, the stored fingerprint and evolve_schema."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import ID, KEYWORD, NUMERIC, TEXT
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.exceptions import SchemaDriftError, SchemaMismatchError
from whoosh_modern.schema_contract import FieldSpec
from whoosh_modern.schema_discovery import schema_fingerprint
from whoosh_modern.views import SearchView

ROWS = [(1, "Blue", "2024-01-01"), (2, "Red", "2024-01-02")]


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE albums (id INTEGER, title TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO albums VALUES (?, ?, ?)", ROWS)
    conn.commit()
    return conn


def _view(conn: sqlite3.Connection, **kwargs: Any) -> SearchView:
    source = SQLSource(
        connection=conn,
        query="SELECT * FROM albums ORDER BY id",
        id_field="id",
        incremental_field="updated_at",
        allow_free_query=True,
    )
    kwargs.setdefault("fields", {"id": ID(stored=True, unique=True)})
    return SearchView("albums", source, incremental_field="updated_at", **kwargs)


def _add_genre(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE albums ADD COLUMN genre TEXT")
    conn.execute("INSERT INTO albums VALUES (3, 'Green', '2024-02-01', 'rock')")
    conn.commit()


def _ids(view: SearchView) -> list[str]:
    assert view._index is not None
    with view._index.searcher() as searcher:
        return sorted(doc["id"] for doc in searcher.all_stored_fields())


def test_unknown_on_drift_raises() -> None:
    with pytest.raises(ValueError, match="on_drift"):
        _view(_db(), on_drift="error")


def test_schema_drift_before_build_raises() -> None:
    with pytest.raises(RuntimeError):
        _view(_db()).schema_drift()


def test_no_drift(tmp_path: Path) -> None:
    view = _view(_db())
    view.build(str(tmp_path))
    assert not view.schema_drift()


def test_added_column_is_drift(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn)
    view.build(str(tmp_path))
    _add_genre(conn)
    diff = view.schema_drift()
    assert diff.added == ("genre",)
    assert "genre" in diff.summary()


def test_refresh_raise_refuses_and_writes_nothing(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn, on_drift="raise")
    view.build(str(tmp_path))
    _add_genre(conn)
    with pytest.raises(SchemaDriftError, match="genre") as info:
        view.refresh()
    assert isinstance(info.value, SchemaMismatchError)
    assert info.value.diff.added == ("genre",)
    assert _ids(view) == ["1", "2"]


def test_refresh_warn_logs_and_writes(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    conn = _db()
    view = _view(conn)
    view.build(str(tmp_path))
    _add_genre(conn)
    with caplog.at_level(logging.WARNING, logger="whoosh_modern.views.search"):
        assert view.refresh() >= 1
    assert "drifted" in caplog.text
    assert _ids(view) == ["1", "2", "3"]


def test_refresh_ignore_skips_check(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    conn = _db()
    view = _view(conn, on_drift="ignore")
    view.build(str(tmp_path))
    _add_genre(conn)
    with caplog.at_level(logging.WARNING, logger="whoosh_modern.views.search"):
        view.refresh()
    assert "drifted" not in caplog.text
    assert _ids(view) == ["1", "2", "3"]


def test_changed_type_override_is_not_drift(tmp_path: Path) -> None:
    view = _view(_db(), fields={"id": ID(stored=True), "title": KEYWORD(stored=True)})
    view.build(str(tmp_path))
    assert not view.schema_drift()


def test_contract_mode_reports_missing_required_field(tmp_path: Path) -> None:
    conn = _db()
    view = _view(
        conn,
        schema_mode="contract",
        fields={"id": ID(stored=True), "title": TEXT(stored=True)},
        on_drift="raise",
    )
    view.build(str(tmp_path))
    assert not view.schema_drift()
    conn.execute("CREATE TABLE albums2 AS SELECT id, updated_at FROM albums")
    view.source.query = "SELECT * FROM albums2"  # type: ignore[attr-defined]
    assert view.schema_drift().removed == ("title",)
    with pytest.raises(SchemaDriftError):
        view.refresh()


def test_contract_mode_extra_source_column_is_not_drift(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn, schema_mode="contract", fields={"id": ID(stored=True)})
    view.build(str(tmp_path))
    _add_genre(conn)
    assert not view.schema_drift()


def test_empty_source_reports_no_drift(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn)
    view.build(str(tmp_path))
    view.source.discover_schema = lambda: type(view._index.schema)()  # type: ignore[method-assign, union-attr]
    assert not view.schema_drift()


def test_metadata_stores_fingerprint(tmp_path: Path) -> None:
    view = _view(_db())
    index = view.build(str(tmp_path))
    data = json.loads((tmp_path / "schema_metadata.json").read_text())
    assert data["schema_fingerprint"] == schema_fingerprint(index.schema)


def test_evolve_schema_records_fields_and_fingerprint(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn)
    view.build(str(tmp_path))
    _add_genre(conn)
    view.evolve_schema({"genre": "keyword", "title": TEXT(stored=True)})
    assert view._index is not None
    assert isinstance(view._index.schema["genre"], KEYWORD)
    assert "genre" in view.fields
    assert not view.schema_drift()
    data = json.loads((tmp_path / "schema_metadata.json").read_text())
    assert data["schema_fingerprint"] == schema_fingerprint(view._index.schema)
    view.refresh()
    with view._index.searcher() as searcher:
        assert [hit["id"] for hit in searcher.documents(genre="rock")] == ["3"]


def test_evolve_schema_skips_fields_only_in_index(tmp_path: Path) -> None:
    view = _view(
        _db(),
        fields={
            "id": ID(stored=True),
            "title": FieldSpec(TEXT(stored=True), keep_raw="title_raw"),
        },
    )
    view.build(str(tmp_path))
    before = dict(view.fields)
    view.evolve_schema({"title_raw": TEXT})
    assert view.fields == before


def test_evolve_schema_in_contract_mode_adds_optional_field(tmp_path: Path) -> None:
    view = _view(_db(), schema_mode="contract", fields={"id": ID(stored=True)})
    view.build(str(tmp_path))
    view.evolve_schema({"rating": NUMERIC(int, stored=True)})
    spec = view.fields["rating"]
    assert isinstance(spec, FieldSpec)
    assert spec.required is False
    assert not view.schema_drift()


def test_fields_argument_is_not_mutated(tmp_path: Path) -> None:
    fields = {"id": ID(stored=True)}
    view = _view(_db(), fields=fields)
    view.build(str(tmp_path))
    view.evolve_schema({"genre": KEYWORD})
    assert fields == {"id": fields["id"]}


def test_arefresh_with_sync_source_applies_policy(tmp_path: Path) -> None:
    conn = _db()
    view = _view(conn, on_drift="raise")
    view.build(str(tmp_path))
    _add_genre(conn)
    with pytest.raises(SchemaDriftError):
        asyncio.run(view.arefresh())


def test_arefresh_async_source_applies_policy(tmp_path: Path) -> None:
    pytest.importorskip("aiosqlite")
    pytest.importorskip("greenlet")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    path = tmp_path / "db.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE albums (id INTEGER, title TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO albums VALUES (?, ?, ?)", ROWS)
    conn.commit()
    source = AsyncSQLAlchemySource(
        f"sqlite+aiosqlite:///{path.as_posix()}",
        "SELECT * FROM albums ORDER BY id",
        incremental_field="updated_at",
        id_field="id",
        allow_free_query=True,
    )
    view = SearchView(
        "albums",
        source,
        incremental_field="updated_at",
        fields={"id": ID(stored=True, unique=True)},
        on_drift="raise",
    )
    asyncio.run(view.abuild(str(tmp_path / "index")))
    _add_genre(conn)
    conn.close()
    with pytest.raises(SchemaDriftError):
        asyncio.run(view.arefresh())
