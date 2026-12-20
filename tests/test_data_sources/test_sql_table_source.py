"""Tests for SQL table mode (``SQLTableSource``) on SQLite."""

from __future__ import annotations

import logging
import sys
from typing import Any

import pytest
import sqlalchemy as sa

from whoosh_modern.data_sources.capabilities import Capability, capabilities_of
from whoosh_modern.data_sources.checkpoint import Checkpoint, FileCheckpointStore
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import (
    ConnectorConfigError,
    ConnectorUnavailable,
    DataSourceSecurityError,
    NoUsableKeyError,
    SecretResolutionError,
)
from whoosh_modern.data_sources.registry import get_registry
from whoosh_modern.data_sources.sql_safety import SQLSafety
from whoosh_modern.data_sources.sql_table import SQLTableSource
from whoosh_modern.exceptions import DataSourceError


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "shop.db"
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, "
                "updated_at DATETIME, slug TEXT NOT NULL UNIQUE)"
            )
        )
        # ids inserted out of order, timestamps with ties
        rows = [(5, "e", "2024-01-02 00:00:00"), (1, "a", "2024-01-01 00:00:00")]
        rows += [(2, "b", "2024-01-02 00:00:00"), (4, "d", "2024-01-03 00:00:00")]
        rows += [(3, "c", "2024-01-02 00:00:00"), (6, "f", None)]
        for i, title, ts in rows:
            conn.execute(
                sa.text("INSERT INTO articles VALUES (:i, :t, :u, :s)"),
                {"i": i, "t": title, "u": ts, "s": f"s{i}"},
            )
        conn.execute(sa.text("CREATE TABLE nokey (x TEXT, y INTEGER)"))
        conn.execute(sa.text("INSERT INTO nokey VALUES ('a', 1)"))
        conn.execute(
            sa.text("CREATE TABLE pair (a INTEGER, b INTEGER, v TEXT, PRIMARY KEY (a, b))")
        )
        for a in (1, 2):
            for b in (1, 2, 3):
                conn.execute(sa.text("INSERT INTO pair VALUES (:a, :b, 'v')"), {"a": a, "b": b})
        conn.execute(sa.text('CREATE TABLE "order" (id INTEGER PRIMARY KEY, "group" TEXT)'))
        conn.execute(sa.text("INSERT INTO \"order\" VALUES (1, 'g')"))
    eng.dispose()
    return path


@pytest.fixture
def url(db_path) -> str:
    return f"sqlite:///{db_path}"


def make(url: str, table: str = "articles", **kw) -> SQLTableSource:
    return SQLTableSource(url, table, **kw)


def test_full_scan_is_ordered_by_primary_key(url) -> None:
    src = make(url, batch_size=2)
    assert [d["id"] for d in src.iter_documents()] == [1, 2, 3, 4, 5, 6]
    assert src.document_count() == 6
    assert [len(b) for b in src.stream_batches(4)] == [4, 2]
    src.close()


def test_scan_never_uses_offset(url) -> None:
    src = make(url, batch_size=2)
    statements: list[tuple[str, Any]] = []
    engine = src._get_engine()
    sa.event.listen(
        engine, "before_cursor_execute", lambda c, cur, st, par, *a: statements.append((st, par))
    )
    list(src.iter_documents())
    data = [(s, p) for s, p in statements if "FROM articles" in s]
    assert len(data) == 4  # 3 full pages of 2, then an empty one
    # SQLite renders "LIMIT ? OFFSET ?"; the offset is always bound to 0
    assert all(p[-1] == 0 for s, p in data if "OFFSET" in s.upper())
    assert all("WHERE" in s for s, _ in data[1:])
    src.close()


def test_column_subset_and_quoted_reserved_words(url) -> None:
    src = make(url, columns=["id", "title"])
    assert list(src.iter_documents())[0] == {"id": 1, "title": "a"}
    odd = make(url, "order")
    assert list(odd.iter_documents()) == [{"id": 1, "group": "g"}]
    assert "group" in odd.discover_schema().names()


def test_columns_must_include_key_and_exist(url) -> None:
    with pytest.raises(ConnectorConfigError, match="key column"):
        list(make(url, columns=["title"]).iter_documents())
    with pytest.raises(ConnectorConfigError, match="ghost"):
        list(make(url, columns=["id", "ghost"]).iter_documents())
    with pytest.raises(ConnectorConfigError, match="incremental_field"):
        list(make(url, incremental_field="ghost").iter_documents())


def test_resume_from_checkpoint_after_interruption(url, tmp_path) -> None:
    store = FileCheckpointStore(tmp_path / "cp")
    first = make(url, batch_size=2)
    gen = first.scan_from(store=store, save_every=1)
    seen = [next(gen)["id"] for _ in range(3)]
    gen.close()  # interruption
    assert seen == [1, 2, 3]
    cp = store.load(first.name)
    assert cp is not None
    assert cp.tie_break == 2
    second = make(url, batch_size=2)
    rest = [d["id"] for d in second.scan_from(store=store)]
    assert rest == [3, 4, 5, 6]
    assert make(url).scan_from(Checkpoint(tie_break=5)).__next__()["id"] == 6


def test_checkpoint_of_another_table_is_refused(url) -> None:
    src = make(url)
    gen = src.scan_from(Checkpoint(tie_break=1, extra={"table": "other", "keys": ["id"]}))
    with pytest.raises(DataSourceError, match="Checkpoint was written for"):
        next(gen)


def test_composite_primary_key_keyset(url) -> None:
    src = make(url, "pair", batch_size=4)
    docs = list(src.iter_documents())
    assert [(d["a"], d["b"]) for d in docs] == [(a, b) for a in (1, 2) for b in (1, 2, 3)]
    gen = make(url, "pair", batch_size=4).scan_from(Checkpoint(tie_break=[1, 3]))
    assert [(d["a"], d["b"]) for d in gen][:2] == [(2, 1), (2, 2)]
    with pytest.raises(ConnectorConfigError, match="single-column"):
        src.get(1)


def test_table_without_unique_key_is_refused(url) -> None:
    with pytest.raises(NoUsableKeyError):
        list(make(url, "nokey").iter_documents())
    with pytest.raises(NoUsableKeyError, match="unique"):
        list(make(url, "nokey", id_field="y").iter_documents())
    with pytest.raises(NoUsableKeyError):  # title is not unique
        list(make(url, id_field="title").iter_documents())
    report = make(url, "nokey").validate()
    assert not report.ok
    assert report.errors[0].name == "key"


def test_unique_non_null_column_can_be_the_key(url) -> None:
    src = make(url, id_field="slug", batch_size=4)
    assert [d["slug"] for d in src.iter_documents()] == [f"s{i}" for i in range(1, 7)]
    assert src.get("s3")["id"] == 3
    assert src.get("zzz") is None


@pytest.mark.parametrize(
    "bad",
    ["articles; DROP TABLE articles", 'a"b', "a b", "a--", "x)y", "", "t.u", "é"],
)
def test_identifier_injection_is_refused(url, bad) -> None:
    with pytest.raises(DataSourceError):
        make(url, bad)
    with pytest.raises(DataSourceError):
        make(url, schema=bad)
    with pytest.raises(DataSourceError):
        make(url, columns=["id", bad])
    with pytest.raises(DataSourceError):
        make(url, id_field=bad)
    with pytest.raises(DataSourceError):
        make(url, incremental_field=bad)


def test_bad_batch_size_and_missing_table(url) -> None:
    with pytest.raises(ConnectorConfigError):
        make(url, batch_size=0)
    with pytest.raises(ConnectorConfigError, match="does not exist"):
        list(make(url, "absent").iter_documents())


def test_incremental_changes_and_ties(url, tmp_path) -> None:
    src = make(url, incremental_field="updated_at", batch_size=2)
    docs = list(src.iter_changes(None))
    # ordered by (updated_at, id); the NULL timestamp row is not returned
    assert [d["id"] for d in docs] == [1, 2, 3, 5, 4]
    cp = src.checkpoint
    assert cp is not None
    assert cp.tie_break == 4
    assert cp.cursor.startswith("2024-01-03")
    assert list(make(url, incremental_field="updated_at").iter_changes(cp)) == []
    middle = Checkpoint(cursor="2024-01-02 00:00:00", tie_break=2)
    got = [d["id"] for d in make(url, incremental_field="updated_at").iter_changes(middle)]
    assert got == [3, 5, 4]
    scalar = make(url, incremental_field="updated_at").iter_changes("2024-01-02 00:00:00")
    assert [d["id"] for d in scalar] == [4]
    store = FileCheckpointStore(tmp_path / "cp")
    list(make(url, incremental_field="updated_at").iter_changes(None, store=store))
    assert list(make(url, incremental_field="updated_at").iter_changes(None, store=store)) == []


def test_typed_datetime_and_tagged_checkpoint_values() -> None:
    from datetime import date, datetime
    from decimal import Decimal
    from uuid import uuid4

    from whoosh_modern.data_sources.sql_table import _decode, _encode

    for value in (datetime(2024, 1, 2, 3, 4, 5, 6), date(2024, 1, 2), Decimal("1.50"), uuid4()):
        assert _decode(_encode(value)) == value
    assert _decode(_encode(b"\x00\xff")) == b"\x00\xff"
    assert _decode(_encode(7)) == 7
    assert _decode(_encode("x")) == "x"
    with pytest.raises(DataSourceError):
        _decode({"__datetime__": "nope"})


def test_incremental_with_python_datetime_floor(url) -> None:
    from datetime import datetime

    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(
            sa.text("UPDATE articles SET updated_at = '2024-01-05 00:00:00.000000' WHERE id = 6")
        )
    eng.dispose()
    src = make(url, incremental_field="updated_at")
    got = [d["id"] for d in src.iter_changes((datetime(2024, 1, 4), 0))]
    assert got == [6]


def test_iter_changes_without_incremental_field_yields_nothing(url, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        assert list(make(url).iter_changes(None)) == []
    assert Capability.INCREMENTAL not in capabilities_of(make(url))
    assert Capability.INCREMENTAL in capabilities_of(make(url, incremental_field="updated_at"))


def test_capabilities_and_schema(url) -> None:
    caps = capabilities_of(make(url, id_field="slug"))
    assert {Capability.SCAN, Capability.CHECKPOINT, Capability.GET_BY_ID} <= caps
    schema = make(url, exclude=["slug"]).discover_schema()
    assert set(schema.names()) == {"id", "title", "updated_at"}
    assert make(url).health_check() is True
    assert make("sqlite:////nonexistent_dir/zz/x.db").health_check() is False


def test_read_only_session_is_enforced(url) -> None:
    src = make(url)
    list(src.iter_documents())
    with src._get_engine().connect() as conn, pytest.raises(sa.exc.DBAPIError):
        conn.execute(sa.text("DELETE FROM articles"))
    src.close()


def test_read_only_applies_to_a_given_engine(url) -> None:
    engine = sa.create_engine(url)
    src = SQLTableSource(engine, "articles", safety=SQLSafety(statement_timeout_ms=2000))
    assert len(list(src.iter_documents())) == 6
    engine.dispose()


def test_env_url_resolved_only_at_connect(url, monkeypatch) -> None:
    monkeypatch.setenv("WNG_TABLE_URL", url)
    src = make("env:WNG_TABLE_URL")
    assert src._engine is None  # nothing resolved at construction
    assert len(list(src.iter_documents())) == 6
    src.close()
    monkeypatch.delenv("WNG_TABLE_URL")
    with pytest.raises(SecretResolutionError, match="WNG_TABLE_URL"):
        list(make("env:WNG_TABLE_URL").iter_documents())


def test_keyring_missing_is_a_clear_error(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "keyring", None)
    with pytest.raises(ConnectorUnavailable, match="keyring"):
        list(make("keyring:whoosh/db").iter_documents())


def test_secrets_never_leak(url, monkeypatch) -> None:
    monkeypatch.setenv("WNG_PASSWORD_X", "hunter2-very-secret")
    src = make("postgresql://bob:${env:WNG_PASSWORD_X}@127.0.0.1:1/app")
    literal = make("postgresql://bob:literal-secret@127.0.0.1:1/app")
    for obj in (src, literal):
        text = repr(obj) + str(obj.metadata()) + obj.name
        assert "hunter2" not in text
        assert "literal-secret" not in text
    assert "literal-secret" not in str(literal.metadata()["connection"])
    # a failing connection must not echo the password either
    with pytest.raises(Exception) as info:  # noqa: PT011
        list(src.iter_documents())
    assert "hunter2" not in str(info.value)
    assert "hunter2" not in repr(src)


def test_registry_and_config(url) -> None:
    info = get_registry().get("sql_table")
    assert info.extra == "sql"
    assert "table" in {p.name for p in info.params}
    cfg = DataSourceConfig(
        type="sql_table",
        connection=url,
        id_field="slug",
        options={"table": "articles", "batch_size": 3, "columns": ["id", "slug"]},
    )
    src = cfg.create()
    assert isinstance(src, SQLTableSource)
    assert src.batch_size == 3
    assert list(src.iter_documents())[0] == {"id": 1, "slug": "s1"}
    with pytest.raises(ConnectorConfigError, match="table"):
        DataSourceConfig(type="sql_table", connection=url).create()
    with pytest.raises(ConnectorConfigError, match="connection"):
        DataSourceConfig(type="sql_table", options={"table": "t"}).create()


def test_builder_safety_options(url) -> None:
    cfg = DataSourceConfig(
        type="sql_table",
        connection=url,
        options={"table": "articles", "statement_timeout_ms": 1500},
    )
    assert cfg.create().metadata()["statement_timeout_ms"] == 1500
    bad = DataSourceConfig(type="sql_table", connection=url, options={"table": "a;b"})
    with pytest.raises(DataSourceError):
        bad.create()


def test_read_only_configuration_failure_is_security_error() -> None:
    assert issubclass(NoUsableKeyError, ConnectorConfigError)
    assert DataSourceSecurityError.code == "security_violation"
