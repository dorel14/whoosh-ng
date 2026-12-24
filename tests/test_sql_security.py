"""Security tests for the SQL data sources: identifiers, secrets, config connection."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.config.engine import ConfigEngine
from whoosh_modern.config.models import DataSourceConfigModel
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.graphql import GraphQLSource
from whoosh_modern.data_sources.rest import RESTSource
from whoosh_modern.data_sources.secrets import MASK, RedactedDict, redact, redact_url
from whoosh_modern.data_sources.sql import (
    SQLSource,
    _validate_identifier,  # pyright: ignore[reportPrivateUsage]
    open_connection,
    quote_identifier,
)
from whoosh_modern.exceptions import DataSourceError

BAD = [
    "id)--",
    "a;b",
    "x/**/y",
    "a b",
    '"a"',
    "'a'",
    "",
    "1abc",
    "a-b",
    "a.b",
    "a\n",
    "a\x00b",
    "id) OR 1=1 --",
    "ｉd",  # fullwidth i
    "é",
    "a\u200bb",
    "a.b.c",
    ".a",
    "a.",
]
GOOD = ["id", "_x", "created_at", "A1", "select", "col_2"]


@pytest.mark.parametrize("bad", BAD)
def test_identifier_rejected(bad: str) -> None:
    with pytest.raises(DataSourceError):
        _validate_identifier(bad)


@pytest.mark.parametrize("good", GOOD)
def test_identifier_accepted(good: str) -> None:
    _validate_identifier(good)


def test_non_string_identifier_rejected() -> None:
    with pytest.raises(DataSourceError):
        _validate_identifier(None)  # type: ignore[arg-type]


def test_schema_table_only_when_allowed() -> None:
    _validate_identifier("public.articles", allow_schema=True)
    with pytest.raises(DataSourceError):
        _validate_identifier("public.articles")
    with pytest.raises(DataSourceError):
        _validate_identifier("a.b.c", allow_schema=True)
    with pytest.raises(DataSourceError):
        _validate_identifier("public.art;", allow_schema=True)


def test_quote_identifier() -> None:
    assert quote_identifier("id") == '"id"'
    assert quote_identifier("main.t") == '"main"."t"'
    assert quote_identifier("id", "mysql") == "`id`"
    with pytest.raises(DataSourceError):
        quote_identifier('a"; DROP TABLE t; --')


def test_quote_identifier_uses_dialect() -> None:
    sa = pytest.importorskip("sqlalchemy")
    dialect = sa.create_engine("sqlite://").dialect
    assert quote_identifier("id", dialect) == "id"
    assert quote_identifier("select", dialect) == '"select"'


@pytest.mark.parametrize("field", ["incremental_field", "id_field", "deleted_column"])
@pytest.mark.parametrize("bad", ["id)--", "a;b", "x/**/y", "a b"])
def test_sqlsource_constructor_fails_fast(field: str, bad: str) -> None:
    kwargs: dict[str, Any] = {"id_field": "id", field: bad}
    with pytest.raises(DataSourceError):
        SQLSource(sqlite3.connect(":memory:"), "SELECT 1", **kwargs, allow_free_query=True)


def test_sqlalchemy_source_constructor_fails_fast() -> None:
    sa = pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

    engine = sa.create_engine("sqlite://")
    for kwargs in ({"incremental_field": "id)--"}, {"id_field": "a;b"}):
        with pytest.raises(DataSourceError):
            SQLAlchemySource(engine, "SELECT 1", **kwargs, allow_free_query=True)
    with pytest.raises(DataSourceError):
        SQLAlchemySource(
            engine, "SELECT 1", id_field="id", deleted_column="x y", allow_free_query=True
        )


def test_async_source_constructor_fails_fast() -> None:
    pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    with pytest.raises(DataSourceError):
        AsyncSQLAlchemySource(
            "sqlite+aiosqlite://", "SELECT 1", incremental_field="x/**/y", allow_free_query=True
        )
    with pytest.raises(DataSourceError):
        AsyncSQLAlchemySource(
            "sqlite+aiosqlite://", "SELECT 1", id_field="a b", allow_free_query=True
        )


def test_generated_sql_is_quoted_and_works_on_sqlite() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute('CREATE TABLE t (id INTEGER, "select" INTEGER)')
    conn.executemany("INSERT INTO t VALUES (?, ?)", [(1, 10), (2, 20)])
    source = SQLSource(
        conn, 'SELECT id, "select" FROM t', incremental_field="select", allow_free_query=True
    )
    assert [d["id"] for d in source.iter_changes(15)] == [2]


# ---------------------------------------------------------------- secrets

PASSWORD = "hunter2-very-secret"


def test_redact_url_and_mapping() -> None:
    assert redact_url(f"postgresql://bob:{PASSWORD}@db:5432/app") == (
        f"postgresql://bob:{MASK}@db:5432/app"
    )
    assert PASSWORD not in redact_url(f"https://h/api?api_key={PASSWORD}&q=1")
    assert "q=1" in redact_url(f"https://h/api?api_key={PASSWORD}&q=1")
    assert redact_url("https://h/api") == "https://h/api"
    assert PASSWORD not in redact_url(f"host=x password={PASSWORD} user=y")
    masked = redact(
        {
            "user": "bob",
            "Password": PASSWORD,
            "headers": {"Authorization": f"Bearer {PASSWORD}"},
            "x-api-key": PASSWORD,
            "items": [{"token": PASSWORD}],
            "n": 3,
        }
    )
    assert PASSWORD not in repr(masked)
    assert masked["user"] == "bob"
    assert masked["n"] == 3
    assert redact(5) == 5


def test_redacted_dict_behaves_like_dict() -> None:
    d = RedactedDict({"type": "bearer", "token": PASSWORD})
    assert d == {"type": "bearer", "token": PASSWORD}
    assert d["token"] == PASSWORD
    assert PASSWORD not in repr(d)
    assert PASSWORD not in str(d)


def test_rest_and_graphql_do_not_leak() -> None:
    url = f"https://user:{PASSWORD}@api.example.com/v1?token={PASSWORD}"
    for source in (
        RESTSource(url=url, auth={"type": "bearer", "token": PASSWORD}),
        GraphQLSource(url=url, query="{x}", auth={"type": "bearer", "token": PASSWORD}),
    ):
        text = " ".join([repr(source), str(source.auth), source.name, str(source.metadata())])
        assert PASSWORD not in text
    # The real value is still used for the request.
    rest = RESTSource(url="https://h/x", auth={"type": "bearer", "token": PASSWORD})
    assert rest._get_headers()["Authorization"] == f"Bearer {PASSWORD}"  # pyright: ignore[reportPrivateUsage]


def test_rest_log_does_not_leak(caplog: pytest.LogCaptureFixture, monkeypatch: Any) -> None:
    import whoosh_modern.data_sources.rest as rest_mod

    monkeypatch.setattr(rest_mod, "MAX_PAGES", 0)
    source = RESTSource(url=f"https://u:{PASSWORD}@h/x", pagination="page")
    with caplog.at_level(logging.WARNING):
        list(source.iter_documents())
    assert "max_pages" in caplog.text
    assert PASSWORD not in caplog.text


def test_sql_source_name_metadata_repr() -> None:
    query = f"SELECT * FROM t WHERE password={PASSWORD}"
    source = SQLSource(sqlite3.connect(":memory:"), query, allow_free_query=True)
    assert PASSWORD not in " ".join([source.name, repr(source), str(source.metadata())])


def test_data_source_config_repr() -> None:
    config = DataSourceConfig(
        type="rest",
        url=f"https://u:{PASSWORD}@h/x",
        headers={"Authorization": f"Bearer {PASSWORD}"},
        auth={"type": "basic", "password": PASSWORD},
        connection=f"postgresql://bob:{PASSWORD}@db/app",
        query="SELECT 1",
    )
    text = repr(config) + str(config)
    assert PASSWORD not in text
    assert "bob" in text
    assert "DataSourceConfig(" in text
    assert PASSWORD not in repr(DataSourceConfig(type="graphql", auth="raw-" + PASSWORD))
    assert "<sqlite3.Connection>" not in repr(DataSourceConfig(type="sql"))
    assert "Connection" in repr(
        DataSourceConfig(type="sql", connection=sqlite3.connect(":memory:"))
    )


def test_data_source_config_model_repr() -> None:
    model = DataSourceConfigModel(
        type="sql",
        connection=f"postgresql://bob:{PASSWORD}@db/app",
        url=f"https://h/x?api_key={PASSWORD}",
        headers={"Authorization": f"Bearer {PASSWORD}"},
    )
    assert PASSWORD not in repr(model)
    assert PASSWORD not in str(model)
    assert model.connection is not None
    assert PASSWORD in model.connection  # the real value is untouched


# ------------------------------------------------- connection from a config


def _make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE articles (id TEXT, title TEXT, body TEXT)")
    conn.executemany(
        "INSERT INTO articles VALUES (?, ?, ?)",
        [("1", "cats", "the cat sleeps"), ("2", "dogs", "the dog barks")],
    )
    conn.commit()
    conn.close()


def test_open_connection_variants(tmp_path: Path) -> None:
    db = tmp_path / "a.db"
    _make_db(db)
    sentinel = object()
    assert open_connection(sentinel) is sentinel
    for target in (f"sqlite:///{db.as_posix()}", str(db), db.as_posix()):
        conn = open_connection(target)
        assert conn.execute("SELECT count(*) FROM articles").fetchone() == (2,)
        conn.close()
    assert open_connection("sqlite://").execute("SELECT 1").fetchone() == (1,)
    assert open_connection(":memory:").execute("SELECT 1").fetchone() == (1,)
    with pytest.raises(DataSourceError):
        open_connection("  ")


def test_open_connection_url_uses_sqlalchemy(tmp_path: Path) -> None:
    pytest.importorskip("sqlalchemy")
    db = tmp_path / "b.sqlite3.data"
    _make_db(db)
    conn = open_connection(f"sqlite+pysqlite:///{db.as_posix()}")
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM articles")
    assert cur.fetchone()[0] == 2
    conn.close()


def test_open_connection_without_sqlalchemy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "sqlalchemy", None)
    with pytest.raises(DataSourceError, match="SQLAlchemy"):
        open_connection("postgresql://u:p@h/db")


def test_data_source_config_create_opens_string(tmp_path: Path) -> None:
    db = tmp_path / "a.db"
    _make_db(db)
    source = DataSourceConfig(
        type="sql",
        connection=f"sqlite:///{db.as_posix()}",
        query="SELECT * FROM articles",
        options={"allow_free_query": True},
    ).create()
    assert [d["id"] for d in source.iter_documents()] == ["1", "2"]


def test_search_application_from_dict_config_with_sqlite(tmp_path: Path) -> None:
    db = tmp_path / "a.db"
    _make_db(db)
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    engine = ConfigEngine()
    engine.merge(
        {
            "data_source": {
                "type": "sql",
                "connection": f"sqlite:///{db.as_posix()}",
                "query": "SELECT id, title, body FROM articles",
                "options": {"allow_free_query": True},
                "id_field": "id",
            },
            "storage": {"type": "file", "path": str(index_dir)},
            "fields": {
                "id": {"type": "id", "stored": True},
                "body": {"type": "text", "stored": True},
            },
        }
    )
    app = engine.build().build()
    hits = app.search("cat")
    assert len(hits) == 1


def test_open_connection_resolves_env_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "s.db"
    _make_db(db)
    monkeypatch.chdir(tmp_path)  # inline values are percent-encoded: use a bare file name
    monkeypatch.setenv("WHOOSH_TEST_DB_PATH", "s.db")
    conn = open_connection("sqlite:///${env:WHOOSH_TEST_DB_PATH}")
    assert conn.execute("SELECT count(*) FROM articles").fetchone() == (2,)
    conn.close()


def test_sqlite_path_from_env_is_not_percent_encoded(tmp_path, monkeypatch):
    from whoosh_modern.data_sources.sql import open_connection

    db = tmp_path / "sub dir" / "app.db"
    db.parent.mkdir()
    monkeypatch.setenv("WHOOSH_TEST_DB", str(db))
    conn = open_connection("sqlite:${env:WHOOSH_TEST_DB}")
    conn.execute("CREATE TABLE t (x INTEGER)")
    conn.close()
    assert db.exists()
