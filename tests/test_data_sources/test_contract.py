"""Contract tests run on every built-in source that builds without network."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.data_sources.capabilities import (
    Capability,
    capabilities_of,
    derive_capabilities,
)
from whoosh_modern.data_sources.contract import (
    ClosableDataSource,
    LookupDataSource,
    ValidatableDataSource,
    ValidationReport,
    aclose_source,
    close_source,
    find_by_id,
)
from whoosh_modern.data_sources.errors import (
    ConnectionFailed,
    ConnectorConfigError,
    ConnectorError,
    ConnectorNotFound,
    ConnectorUnavailable,
    SourceValidationError,
)
from whoosh_modern.exceptions import DataSourceError

ROWS = [{"id": 1, "title": "Hello"}, {"id": 2, "title": "World"}]


def _csv(tmp: Path) -> Any:
    from whoosh_modern.data_sources.fast_csv import FastCSVSource

    path = tmp / "a.csv"
    path.write_text("id,title\n1,Hello\n2,World\n", encoding="utf-8")
    return FastCSVSource(str(path), id_field="id", incremental_field="id")


def _json(tmp: Path) -> Any:
    from whoosh_modern.data_sources.json import JSONSource

    path = tmp / "a.json"
    path.write_text(json.dumps(ROWS), encoding="utf-8")
    return JSONSource(str(path), id_field="id")


def _sql(tmp: Path) -> Any:
    from whoosh_modern.data_sources.sql import SQLSource

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, title TEXT)")
    conn.executemany("INSERT INTO t VALUES (?, ?)", [(r["id"], r["title"]) for r in ROWS])
    conn.commit()
    return SQLSource(conn, "SELECT * FROM t", id_field="id", allow_free_query=True)


def _rest(tmp: Path) -> Any:
    from whoosh_modern.data_sources.rest import RESTSource

    return RESTSource("https://example.invalid/api")


def _graphql(tmp: Path) -> Any:
    from whoosh_modern.data_sources.graphql import GraphQLSource

    return GraphQLSource("https://example.invalid/graphql", "{ items { id } }")


def _pydantic(tmp: Path) -> Any:
    pydantic = pytest.importorskip("pydantic")
    from whoosh_modern.data_sources.pydantic import PydanticSource

    class Item(pydantic.BaseModel):
        id: int
        title: str

    return PydanticSource(models=[Item(**r) for r in ROWS], id_field="id")


def _pandas(tmp: Path) -> Any:
    pd = pytest.importorskip("pandas")
    from whoosh_modern.data_sources.pandas_ds import PandasSource

    return PandasSource(dataframe=pd.DataFrame(ROWS), id_field="id")


def _polars(tmp: Path) -> Any:
    pl = pytest.importorskip("polars")
    from whoosh_modern.data_sources.polars_ds import PolarsSource

    return PolarsSource(dataframe=pl.DataFrame(ROWS), id_field="id")


def _parquet(tmp: Path) -> Any:
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    from whoosh_modern.data_sources.parquet_ds import ParquetSource

    path = tmp / "a.parquet"
    pd.DataFrame(ROWS).to_parquet(path)
    return ParquetSource(str(path), id_field="id")


def _iterable(tmp: Path) -> Any:
    from whoosh_modern.data_sources.iterable import IterableSource

    return IterableSource(lambda: iter(ROWS), id_field="id")


def _async_iterable(tmp: Path) -> Any:
    from whoosh_modern.data_sources.iterable import AsyncIterableSource

    async def rows() -> Any:
        for r in ROWS:
            yield r

    return AsyncIterableSource(rows, id_field="id")


def _sqlalchemy(tmp: Path) -> Any:
    sa = pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource

    return SQLAlchemySource(
        sa.create_engine("sqlite://"), "SELECT 1 AS id", id_field="id", allow_free_query=True
    )


def _sqlalchemy_async(tmp: Path) -> Any:
    pytest.importorskip("sqlalchemy.ext.asyncio")
    pytest.importorskip("aiosqlite")
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

    return AsyncSQLAlchemySource(
        "sqlite+aiosqlite://", "SELECT 1 AS id", id_field="id", allow_free_query=True
    )


BUILDERS = {
    "csv": _csv,
    "json": _json,
    "sql": _sql,
    "rest": _rest,
    "graphql": _graphql,
    "pydantic": _pydantic,
    "pandas": _pandas,
    "polars": _polars,
    "parquet": _parquet,
    "iterable": _iterable,
    "async_iterable": _async_iterable,
    "sqlalchemy": _sqlalchemy,
    "sqlalchemy_async": _sqlalchemy_async,
}


@pytest.fixture(params=sorted(BUILDERS))
def source(request: pytest.FixtureRequest, tmp_path: Path) -> Any:
    src = BUILDERS[request.param](tmp_path)
    yield src
    close_source(src)


_METHODS = {
    Capability.SCHEMA: ("discover_schema", "adiscover_schema"),
    Capability.SCAN: ("iter_documents", "aiter_documents"),
    Capability.GET_BY_ID: ("get",),
    Capability.COUNT: ("document_count",),
    Capability.VALIDATE: ("validate",),
    Capability.CHANGE_EVENTS: ("iter_change_events",),
}


def test_capabilities_consistent_with_methods(source: Any) -> None:
    caps = capabilities_of(source)
    assert caps <= derive_capabilities(source)
    for cap, names in _METHODS.items():
        has = any(callable(getattr(source, n, None)) for n in names)
        assert (cap in caps) == has, cap
    assert (Capability.ASYNC in caps) == callable(getattr(source, "aiter_documents", None))
    # Every source can at least enumerate its documents and its schema.
    assert {Capability.SCHEMA, Capability.SCAN} <= caps


def test_validate_report_shape(source: Any) -> None:
    if Capability.VALIDATE not in capabilities_of(source):
        assert not isinstance(source, ValidatableDataSource)
        pytest.skip("no validate()")
    assert isinstance(source, ValidatableDataSource)
    report = source.validate()
    assert isinstance(report, ValidationReport)
    assert report.source == source.name
    assert report.ok, report.to_dict()
    data = report.to_dict()
    assert data["ok"] is True
    assert report.checks
    assert all({"name", "level", "message", "field"} == set(c) for c in data["checks"])
    json.dumps(data)
    report.raise_if_invalid()


def test_get_when_declared(source: Any) -> None:
    if Capability.GET_BY_ID not in capabilities_of(source):
        assert not isinstance(source, LookupDataSource)
        pytest.skip("no get()")
    assert isinstance(source, LookupDataSource)
    doc = source.get(2)
    assert doc is not None
    assert str(doc["id"]) == "2"
    assert source.get("2") is not None
    assert source.get(999) is None


def test_close_is_safe_twice(source: Any) -> None:
    close_source(source)
    close_source(source)
    asyncio.run(aclose_source(source))
    asyncio.run(aclose_source(source))


def test_close_capability_matches(source: Any) -> None:
    has_close = callable(getattr(source, "close", None)) or callable(
        getattr(source, "aclose", None)
    )
    assert (Capability.CLOSE in capabilities_of(source)) == has_close
    if callable(getattr(source, "close", None)):
        assert isinstance(source, ClosableDataSource)


# -- capabilities ----------------------------------------------------------


def test_explicit_capabilities_win() -> None:
    class Custom:
        def iter_documents(self) -> Any:
            return iter(())

        def capabilities(self) -> list[str]:
            return ["scan", Capability.COUNT]

    assert capabilities_of(Custom()) == {Capability.SCAN, Capability.COUNT}
    assert derive_capabilities(Custom()) == {Capability.SCAN}


def test_explicit_unknown_capability_raises() -> None:
    class Bad:
        def capabilities(self) -> list[str]:
            return ["teleport"]

    with pytest.raises(ValueError, match="teleport"):
        capabilities_of(Bad())


def test_capabilities_of_plain_object() -> None:
    assert capabilities_of(object()) == frozenset()


def test_json_does_not_claim_incremental(tmp_path: Path) -> None:
    assert Capability.INCREMENTAL not in capabilities_of(_json(tmp_path))
    assert Capability.INCREMENTAL in capabilities_of(_csv(tmp_path))


def test_iterable_incremental_needs_changes_factory() -> None:
    from whoosh_modern.data_sources.iterable import IterableSource

    plain = IterableSource(lambda: iter(ROWS))
    assert Capability.INCREMENTAL not in capabilities_of(plain)
    with_changes = IterableSource(lambda: iter(ROWS), changes_factory=lambda since: iter(ROWS))
    assert Capability.INCREMENTAL in capabilities_of(with_changes)


# -- get / find_by_id ------------------------------------------------------


def test_find_by_id_needs_id_field() -> None:
    with pytest.raises(DataSourceError, match="id_field"):
        find_by_id(iter(ROWS), None, 1)


def test_get_without_id_field(tmp_path: Path) -> None:
    from whoosh_modern.data_sources.iterable import IterableSource
    from whoosh_modern.data_sources.json import JSONSource

    with pytest.raises(DataSourceError, match="id_field"):
        IterableSource(lambda: iter(ROWS)).get(1)
    path = tmp_path / "a.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(DataSourceError, match="id_field"):
        JSONSource(str(path)).get(1)


def test_sql_get_requires_id_field_and_hides_soft_deleted() -> None:
    from whoosh_modern.data_sources.sql import SQLSource

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, title TEXT, deleted INTEGER)")
    conn.execute("INSERT INTO t VALUES (1, 'a', 0), (2, 'b', 1)")
    with pytest.raises(DataSourceError, match="id_field"):
        SQLSource(conn, "SELECT * FROM t", allow_free_query=True).get(1)
    source = SQLSource(
        conn, "SELECT * FROM t", id_field="id", deleted_column="deleted", allow_free_query=True
    )
    assert source.get(1) == {"id": 1, "title": "a", "deleted": 0}
    assert source.get(2) is None


def test_iterable_get_closes_the_factory_iterator() -> None:
    from whoosh_modern.data_sources.iterable import IterableSource

    closed: list[bool] = []

    def rows() -> Any:
        try:
            yield from ROWS
        finally:
            closed.append(True)

    assert IterableSource(rows, id_field="id").get(1) == ROWS[0]
    assert closed == [True]


# -- close -----------------------------------------------------------------


def test_close_source_without_method_is_noop() -> None:
    close_source(object())
    asyncio.run(aclose_source(object()))


def test_sql_close_keeps_a_caller_connection_open() -> None:
    src = _sql(Path("."))
    list(src.iter_documents())  # creates the pool
    src.close()
    src.connection.cursor().execute("SELECT 1")  # still usable: the caller owns it
    src.close()


def test_sql_close_closes_an_owned_connection() -> None:
    src = _sql(Path("."))
    src.owns_connection = True
    list(src.iter_documents())
    src.close()
    with pytest.raises(sqlite3.ProgrammingError):
        src.connection.cursor()
    src.close()


def test_sql_source_from_config_string_owns_its_connection(tmp_path: Path) -> None:
    from whoosh_modern.data_sources.config import DataSourceConfig

    db = tmp_path / "t.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER, title TEXT)")
    conn.execute("INSERT INTO t VALUES (1, 'a')")
    conn.commit()
    conn.close()
    src = DataSourceConfig(
        type="sql", connection=str(db), query="SELECT * FROM t", options={"allow_free_query": True}
    ).create()
    assert src.owns_connection
    src.close()
    with pytest.raises(sqlite3.ProgrammingError):
        src.connection.cursor()


def test_aclose_source_awaits_aclose() -> None:
    calls: list[str] = []

    class A:
        async def aclose(self) -> None:
            calls.append("aclose")

        def close(self) -> None:
            calls.append("close")

    asyncio.run(aclose_source(A()))
    assert calls == ["aclose"]


# -- validate on broken sources -------------------------------------------


def names(report: ValidationReport) -> set[str]:
    return {c.name for c in report.errors}


def test_csv_validate_failures(tmp_path: Path) -> None:
    from whoosh_modern.data_sources.fast_csv import FastCSVSource

    assert names(FastCSVSource(str(tmp_path / "missing.csv")).validate()) == {"path_exists"}
    good = _csv(tmp_path)
    bad = FastCSVSource(good.path, id_field="nope", incremental_field="nada")
    assert names(bad.validate()) == {"id_field_present", "incremental_field_present"}
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert names(FastCSVSource(str(empty)).validate()) == {"header"}
    latin = tmp_path / "latin.csv"
    latin.write_bytes("id,t\n1,\xe9\n".encode("latin-1"))
    assert names(FastCSVSource(str(latin), encoding="utf-8").validate()) == {"readable"}
    assert names(FastCSVSource(good.path, encoding="not-a-codec").validate()) == {"readable"}
    with pytest.raises(SourceValidationError) as exc:
        bad.validate().raise_if_invalid()
    assert exc.value.code == "source_validation_failed"
    assert exc.value.report is not None


def test_json_validate_failures(tmp_path: Path) -> None:
    from whoosh_modern.data_sources import json as json_mod
    from whoosh_modern.data_sources.json import JSONSource

    assert names(JSONSource(str(tmp_path / "x.json")).validate()) == {"path_exists"}
    broken = tmp_path / "broken.json"
    broken.write_text("{nope", encoding="utf-8")
    assert names(JSONSource(str(broken)).validate()) == {"syntax"}
    empty = tmp_path / "empty.json"
    empty.write_text("[]", encoding="utf-8")
    report = JSONSource(str(empty)).validate()
    assert report.ok
    assert [c.name for c in report.warnings] == ["has_documents"]
    good = _json(tmp_path)
    assert names(JSONSource(good.path, id_field="zzz").validate()) == {"id_field_present"}
    jsonl = tmp_path / "a.jsonl"
    jsonl.write_text('{"id": 1}\n{"id": 2}\n', encoding="utf-8")
    assert JSONSource(str(jsonl), id_field="id").validate().ok
    assert names(JSONSource(str(jsonl), id_field="zzz").validate()) == {"id_field_present"}
    # Large files are only peeked at.
    old = json_mod._VALIDATE_MAX_BYTES
    json_mod._VALIDATE_MAX_BYTES = 1
    try:
        assert JSONSource(good.path).validate().ok
        assert names(JSONSource(str(broken.with_name("b2.json"))).validate()) == {"path_exists"}
        bad = tmp_path / "bad.json"
        bad.write_text("hello", encoding="utf-8")
        assert names(JSONSource(str(bad)).validate()) == {"syntax"}
    finally:
        json_mod._VALIDATE_MAX_BYTES = old


def test_sql_validate_failures() -> None:
    from whoosh_modern.data_sources.sql import SQLSource

    src = _sql(Path("."))
    empty = SQLSource(src.connection, "SELECT 1", allow_free_query=True)
    empty.query = "   "
    assert names(empty.validate()) == {"query_set"}
    assert names(SQLSource(None, "SELECT 1", allow_free_query=True).validate()) == {"connection"}
    unsafe = SQLSource(src.connection, "SELECT 1", allow_free_query=True)
    unsafe.query = "DELETE FROM t"
    assert names(unsafe.validate()) == {"query_select"}
    assert names(
        SQLSource(src.connection, "SELECT * FROM nope", allow_free_query=True).validate()
    ) == {"query_runs"}
    bad = SQLSource(
        src.connection, "SELECT * FROM t", id_field="zz", deleted_column="id", allow_free_query=True
    )
    assert names(bad.validate()) == {"id_field_present"}
    # validate() reads no row.
    assert (
        SQLSource(src.connection, "SELECT * FROM t", id_field="id", allow_free_query=True)
        .validate()
        .ok
    )


def test_rest_validate_failures() -> None:
    from whoosh_modern.data_sources.rest import RESTSource

    report = RESTSource(
        "ftp://x", method="FETCH", pagination="weird", page_size=0, timeout=0
    ).validate()
    assert names(report) == {"url", "method", "pagination", "page_size", "timeout"}
    assert names(RESTSource("").validate()) == {"url"}


def test_rest_validate_check_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    from whoosh_modern.data_sources.rest import RESTSource

    src = RESTSource("https://example.invalid/api")
    monkeypatch.setattr(src, "health_check", lambda: False)
    assert names(src.validate(check_connection=True)) == {"reachable"}
    assert src.validate().ok  # no network by default
    monkeypatch.setattr(src, "health_check", lambda: True)
    assert src.validate(check_connection=True).ok


# -- errors ----------------------------------------------------------------


def test_error_codes_and_bases() -> None:
    codes = {
        ConnectorError: "connector_error",
        ConnectorNotFound: "connector_not_found",
        ConnectorConfigError: "connector_config_invalid",
        ConnectorUnavailable: "connector_unavailable",
        ConnectionFailed: "connection_failed",
        SourceValidationError: "source_validation_failed",
    }
    for cls, code in codes.items():
        assert cls.code == code
        assert issubclass(cls, DataSourceError)
    for cls in (ConnectorNotFound, ConnectorConfigError, ConnectorUnavailable):
        assert issubclass(cls, ValueError)
    err = ConnectorUnavailable("x", source="s", extra="models")
    assert (err.extra, err.source) == ("models", "s")
    nf = ConnectorNotFound("x", connector_id="foo", available=("a",))
    assert (nf.connector_id, nf.available) == ("foo", ("a",))
