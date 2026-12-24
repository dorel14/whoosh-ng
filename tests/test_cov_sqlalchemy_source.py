"""Coverage tests for the synchronous SQLAlchemySource."""

import asyncio
from unittest.mock import MagicMock

import pytest

pytest.importorskip("sqlalchemy")
from sqlalchemy import Integer, String, create_engine, text
from sqlalchemy.types import TypeDecorator

from whoosh.fields import TEXT, Schema
from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'a.db'}")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, "
                "updated INTEGER, deleted INTEGER DEFAULT 0)"
            )
        )
        for i in range(1, 6):
            conn.execute(
                text("INSERT INTO articles VALUES (:i, :t, :u, :d)"),
                {"i": i, "t": f"t{i}", "u": i * 10, "d": 1 if i == 5 else 0},
            )
    yield eng
    eng.dispose()


def _src(engine, **kw):
    return SQLAlchemySource(
        engine=engine, query="SELECT * FROM articles", **kw, allow_free_query=True
    )


def test_name_and_metadata(engine):
    s = _src(engine)
    assert s.name.startswith("sqlalchemy:")
    meta = s.metadata()
    assert meta["dialect"] == "sqlite"
    assert meta["type"] == "sqlalchemy"


def test_health_check_failure():
    bad = MagicMock()
    bad.connect.side_effect = RuntimeError("down")
    assert (
        SQLAlchemySource(engine=bad, query="SELECT 1", allow_free_query=True).health_check()
        is False
    )


def test_deleted_column_requires_id_field(engine):
    with pytest.raises(DataSourceError):
        _src(engine, deleted_column="deleted")


def test_discover_schema_prebuilt(engine):
    schema = Schema(x=TEXT)
    assert (
        SQLAlchemySource(engine, "SELECT 1", schema=schema, allow_free_query=True).discover_schema()
        is schema
    )


def test_discover_schema_requires_query_and_engine(engine):
    with pytest.raises(DataSourceError):
        SQLAlchemySource(engine, "", allow_free_query=True).discover_schema()
    with pytest.raises(DataSourceError):
        SQLAlchemySource(None, "SELECT 1", allow_free_query=True).discover_schema()


def test_discover_schema_result_set(engine):
    schema = _src(engine).discover_schema()
    assert set(schema.names()) >= {"id", "title", "updated", "deleted"}


def test_discover_schema_fallback_inspector(engine, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(SchemaDiscovery, "from_result_set", boom)
    schema = _src(engine).discover_schema()
    assert "title" in schema.names()


def test_discover_schema_fallback_text_when_inspector_fails(engine, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(SchemaDiscovery, "from_result_set", boom)
    s = _src(engine)
    monkeypatch.setattr(s, "_build_type_map", boom)
    schema = s.discover_schema()
    assert set(schema.names()) >= {"id", "title"}


def test_discover_schema_no_columns_result(engine, monkeypatch):
    s = SQLAlchemySource(engine, "SELECT * FROM articles WHERE 0", allow_free_query=True)
    assert "id" in s.discover_schema().names()


def test_discover_schema_with_cursor_description(engine, monkeypatch):
    # Force a typed cursor description to exercise the type-matching branch.
    seen = {}

    def fake(cols, **kw):
        seen["cols"] = cols
        return Schema(id=TEXT)

    monkeypatch.setattr(SchemaDiscovery, "from_result_set", fake)
    _src(engine).discover_schema()
    assert [c for c, _ in seen["cols"]][:2] == ["id", "title"]


def test_get_table_name(engine):
    assert _src(engine)._get_table_name() == "ARTICLES"
    assert (
        SQLAlchemySource(engine, "VALUES (1)", allow_free_query=True)._get_table_name() == "unknown"
    )


def test_build_type_map(engine):
    from sqlalchemy import inspect

    s = SQLAlchemySource(engine, "SELECT * FROM articles", allow_free_query=True)
    # _get_table_name upper-cases; sqlite inspector is case-insensitive.
    tm = s._build_type_map(inspect(engine), engine.dialect, ["id", "title", "nope"])
    assert set(tm) == {"id", "title", "nope"}
    bad = MagicMock()
    bad.get_columns.side_effect = RuntimeError("x")
    tm = s._build_type_map(bad, engine.dialect, ["id"])
    assert isinstance(tm["id"], TEXT)


def test_map_sqlalchemy_type(engine):
    s = _src(engine)
    assert s._map_sqlalchemy_type(Integer(), engine.dialect) is not None
    assert s._map_sqlalchemy_type(String(), engine.dialect) is not None

    class NoPy(TypeDecorator):
        impl = String
        cache_ok = True

        @property
        def python_type(self):
            raise NotImplementedError

    assert s._map_sqlalchemy_type(NoPy(), engine.dialect) is not None


def test_iter_documents_skips_deleted(engine):
    s = _src(engine, id_field="id", deleted_column="deleted")
    assert [d["id"] for d in s.iter_documents()] == [1, 2, 3, 4]
    assert len(list(_src(engine).iter_documents())) == 5


def test_missing_engine_errors(engine):
    s = SQLAlchemySource(None, "SELECT 1", allow_free_query=True)
    with pytest.raises(DataSourceError):
        list(s.iter_documents())
    with pytest.raises(DataSourceError):
        list(s.stream_batches())
    with pytest.raises(DataSourceError):
        s.document_count()
    s2 = SQLAlchemySource(None, "SELECT 1", incremental_field="x", allow_free_query=True)
    with pytest.raises(DataSourceError):
        list(s2.iter_changes(0))


def test_stream_batches(engine):
    s = _src(engine, id_field="id", deleted_column="deleted")
    batches = list(s.stream_batches(2))
    assert [len(b) for b in batches] == [2, 2]


def test_stream_batches_all_deleted_batch_skipped(engine):
    s = SQLAlchemySource(
        engine,
        "SELECT * FROM articles WHERE deleted = 1",
        id_field="id",
        deleted_column="deleted",
        allow_free_query=True,
    )
    assert list(s.stream_batches(10)) == []


def test_iter_changes_no_incremental(engine):
    assert list(_src(engine).iter_changes(0)) == []


def test_iter_changes_where_variants(engine):
    s = SQLAlchemySource(
        engine, "SELECT * FROM articles", incremental_field="updated", allow_free_query=True
    )
    assert [d["id"] for d in s.iter_changes(30)] == [4, 5]
    s2 = SQLAlchemySource(
        engine,
        "SELECT * FROM articles WHERE id > 0",
        incremental_field="updated",
        allow_free_query=True,
    )
    assert [d["id"] for d in s2.iter_changes(30)] == [4, 5]


def test_iter_changes_order_by_query(engine):
    # Regression: the filter was appended after ORDER BY, giving invalid SQL.
    s = SQLAlchemySource(
        engine,
        "SELECT * FROM articles ORDER BY id DESC",
        incremental_field="updated",
        allow_free_query=True,
    )
    assert [d["id"] for d in s.iter_changes(30)] == [5, 4]


def test_iter_changes_skips_deleted_and_events(engine):
    s = SQLAlchemySource(
        engine,
        "SELECT * FROM articles",
        incremental_field="updated",
        id_field="id",
        deleted_column="deleted",
        allow_free_query=True,
    )
    assert [d["id"] for d in s.iter_changes(0)] == [1, 2, 3, 4]
    events = list(s.iter_change_events(30))
    assert len(events) == 2
    assert [e.kind for e in events] != []


def test_iter_change_events_without_deleted(engine):
    s = SQLAlchemySource(
        engine,
        "SELECT * FROM articles",
        incremental_field="updated",
        id_field="id",
        allow_free_query=True,
    )
    assert len(list(s.iter_change_events(30))) == 2
    s2 = SQLAlchemySource(
        engine, "SELECT * FROM articles", incremental_field="updated", allow_free_query=True
    )
    assert len(list(s2.iter_change_events(30))) == 2


def test_invalid_incremental_field(engine):
    with pytest.raises(DataSourceError):
        SQLAlchemySource(
            engine, "SELECT * FROM articles", incremental_field="a b", allow_free_query=True
        )


def test_document_count(engine):
    assert _src(engine).document_count() == 5


def test_async_wrappers(engine):
    s = _src(engine)

    async def run():
        schema = await s.adiscover_schema()
        docs = [d async for d in s.aiter_documents()]
        batches = [b async for b in s.astream_batches(2)]
        return schema, docs, batches

    schema, docs, batches = asyncio.run(run())
    assert "id" in schema.names()
    assert len(docs) == 5
    assert [len(b) for b in batches] == [2, 2, 1]


def test_health_check_ok(engine):
    assert _src(engine).health_check() is True


def test_discover_schema_non_select_yields_empty_schema(engine):
    s = SQLAlchemySource(engine, "SELECT 1", allow_free_query=True)
    s.query = "CREATE TABLE z (x INTEGER)"
    assert s.discover_schema().names() == []


def _fake_engine(columns, cursor):
    result = MagicMock()
    result.keys.return_value = columns
    type(result).cursor = property(lambda self: cursor())
    conn = MagicMock()
    conn.execution_options.return_value.execute.return_value = result
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    return engine


def test_discover_schema_empty_columns():
    s = SQLAlchemySource(_fake_engine([], lambda: None), "SELECT 1", allow_free_query=True)
    assert s.discover_schema().names() == []


def test_discover_schema_cursor_description_unavailable():
    def boom():
        raise RuntimeError("no cursor")

    s = SQLAlchemySource(_fake_engine(["a", "b"], boom), "SELECT 1", allow_free_query=True)
    assert set(s.discover_schema().names()) == {"a", "b"}


def test_discover_schema_with_string_type_codes():
    cur = MagicMock()
    cur.description = [("a", "INTEGER"), ("b", "TEXT")]
    s = SQLAlchemySource(_fake_engine(["a", "b"], lambda: cur), "SELECT 1", allow_free_query=True)
    assert set(s.discover_schema().names()) == {"a", "b"}


def test_string_engine_url_is_resolved_and_created(tmp_path, monkeypatch):
    from whoosh_modern.data_sources.sql_safety import SQLSafety

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WHOOSH_TEST_DB_FILE", "u.db")
    src = SQLAlchemySource(
        "sqlite:///${env:WHOOSH_TEST_DB_FILE}",
        "SELECT 1 AS a",
        allow_free_query=True,
        safety=SQLSafety(),
    )
    assert src._engine.dialect.name == "sqlite"
