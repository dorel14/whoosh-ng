"""Tests for native SQL discovery (tables, columns, keys) on SQLite."""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from whoosh_modern.data_sources.errors import ConnectorConfigError
from whoosh_modern.data_sources.sql_introspection import (
    adescribe_table,
    alist_tables,
    describe_table,
    list_schemas,
    list_tables,
)


@pytest.fixture
def engine():
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE articles (id INTEGER PRIMARY KEY, slug VARCHAR(40) NOT NULL UNIQUE, "
                "title TEXT, score REAL NOT NULL DEFAULT 1.5, code TEXT)"
            )
        )
        conn.execute(sa.text("CREATE UNIQUE INDEX ux_code ON articles (code)"))
        conn.execute(sa.text("CREATE TABLE tags (a INTEGER, b INTEGER, PRIMARY KEY (a, b))"))
        conn.execute(sa.text("CREATE TABLE loose (x TEXT)"))
        conn.execute(sa.text("CREATE VIEW v AS SELECT * FROM loose"))
    yield eng
    eng.dispose()


def test_list_tables_excludes_views(engine) -> None:
    assert list_tables(engine) == ("articles", "loose", "tags")
    assert "main" in list_schemas(engine)


def test_describe_columns_types_nullability(engine) -> None:
    info = describe_table(engine, "articles")
    cols = {c.name: c for c in info.columns}
    assert info.column_names == ("id", "slug", "title", "score", "code")
    assert cols["id"].primary_key
    assert not cols["slug"].primary_key
    assert cols["slug"].nullable is False
    assert cols["slug"].type.startswith("VARCHAR")
    assert cols["title"].nullable is True
    assert cols["score"].default is not None
    assert info.primary_key == ("id",)


def test_unique_keys_and_single_column_keys(engine) -> None:
    info = describe_table(engine, "articles")
    uniques = {k.columns for k in info.unique_keys}
    assert ("slug",) in uniques
    assert ("code",) in uniques
    # code is nullable, so it cannot identify rows
    assert info.single_column_keys() == ("id", "slug")
    assert describe_table(engine, "tags").primary_key == ("a", "b")
    assert describe_table(engine, "loose").single_column_keys() == ()


def test_describe_accepts_connection_and_to_dict(engine) -> None:
    with engine.connect() as conn:
        data = describe_table(conn, "tags").to_dict()
    assert data["primary_key"] == ["a", "b"]
    assert data["columns"][0]["name"] == "a"


def test_missing_table_is_a_config_error(engine) -> None:
    with pytest.raises(ConnectorConfigError):
        describe_table(engine, "nope")


def test_async_engine_rejected_by_sync_functions() -> None:
    pytest.importorskip("aiosqlite")
    pytest.importorskip("greenlet")
    from sqlalchemy.ext.asyncio import create_async_engine

    with pytest.raises(ConnectorConfigError):
        list_tables(create_async_engine("sqlite+aiosqlite://"))


@pytest.mark.asyncio
async def test_async_variants(tmp_path) -> None:
    pytest.importorskip("aiosqlite")
    pytest.importorskip("greenlet")
    from sqlalchemy.ext.asyncio import create_async_engine

    path = tmp_path / "a.db"
    sync = sa.create_engine(f"sqlite:///{path}")
    with sync.begin() as conn:
        conn.execute(sa.text("CREATE TABLE t (id INTEGER PRIMARY KEY, n TEXT)"))
    sync.dispose()
    eng = create_async_engine(f"sqlite+aiosqlite:///{path}")
    try:
        assert await alist_tables(eng) == ("t",)
        assert (await adescribe_table(eng, "t")).primary_key == ("id",)
    finally:
        await eng.dispose()
