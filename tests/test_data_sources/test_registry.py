"""Tests for the connector registry, entry-point discovery and create() delegation."""

from __future__ import annotations

import importlib
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.config.engines.data_source import DataSourceEngine
from whoosh_modern.config.models import DataSourceConfigModel, WhooshNGConfig
from whoosh_modern.data_sources.capabilities import Capability, capabilities_of
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import (
    ConnectorConfigError,
    ConnectorNotFound,
    ConnectorUnavailable,
)
from whoosh_modern.data_sources.registry import (
    ENTRY_POINT_GROUP,
    ConnectorInfo,
    ConnectorRegistry,
    ParamSpec,
    connector_param_values,
    get_registry,
)

from .test_contract import BUILDERS

BUILTIN_IDS = {
    "async_iterable",
    "csv",
    "graphql",
    "iterable",
    "json",
    "pandas",
    "parquet",
    "peewee",
    "polars",
    "pydantic",
    "rest",
    "sql",
    "sqlalchemy",
    "sqlalchemy_async",
    "sql_table",
    "tortoise",
    "tsv",
}


class FakeEntryPoint:
    def __init__(self, name: str, target: Any = None, error: Exception | None = None) -> None:
        self.name = name
        self._target = target
        self._error = error

    def load(self) -> Any:
        if self._error is not None:
            raise self._error
        return self._target


def patch_entry_points(monkeypatch: pytest.MonkeyPatch, eps: list[FakeEntryPoint]) -> list[Any]:
    calls: list[Any] = []

    def fake(**kwargs: Any) -> list[FakeEntryPoint]:
        calls.append(kwargs)
        return eps if kwargs.get("group") == ENTRY_POINT_GROUP else []

    monkeypatch.setattr("importlib.metadata.entry_points", fake)
    return calls


def acme_info(cid: str = "acme") -> ConnectorInfo:
    return ConnectorInfo(
        id=cid,
        display_name="Acme",
        factory=lambda cfg: ("acme-source", dict(connector_param_values(cfg, ACME_PARAMS))),
        params=ACME_PARAMS,
        capabilities=frozenset({Capability.SCAN}),
        extra="acme",
    )


ACME_PARAMS = (ParamSpec("token", required=True), ParamSpec("region"))


# -- listing and metadata --------------------------------------------------


def test_builtin_listing() -> None:
    registry = ConnectorRegistry(entry_points=False)
    assert set(registry.ids()) == BUILTIN_IDS
    infos = registry.connectors()
    assert [i.id for i in infos] == sorted(BUILTIN_IDS)
    for info in infos:
        assert info.builtin
        assert info.display_name
        assert info.description
        assert info.class_path.startswith("whoosh_modern.data_sources.")
        assert Capability.SCAN in info.capabilities
        assert info.params
        json.dumps(info.to_dict())
    assert {i.id for i in registry.connectors(category="database")} == {
        "sql",
        "sqlalchemy",
        "sqlalchemy_async",
        "sql_table",
    }


def test_required_params_and_hints() -> None:
    registry = ConnectorRegistry(entry_points=False)
    assert registry.get("sql").required_params == ("connection", "query")
    assert registry.get("csv").required_params == ("path",)
    assert registry.get("SQL") is registry.get(" sql ")
    assert registry.get("sqlalchemy").install_hint() == "pip install 'whoosh-ng[models]'"
    assert registry.get("pandas").install_hint() == "pip install pandas"
    assert registry.get("csv").install_hint() == ""
    assert "csv" in registry
    assert "nope" not in registry


@pytest.mark.parametrize("cid", sorted(BUILDERS))
def test_declared_capabilities_cover_the_source(cid: str, tmp_path: Path) -> None:
    info = ConnectorRegistry(entry_points=False).get(cid)
    actual = capabilities_of(BUILDERS[cid](tmp_path))
    assert actual <= info.capabilities
    if cid not in ("iterable",):  # incremental depends on changes_factory
        assert actual == info.capabilities


# -- laziness --------------------------------------------------------------


def test_registry_import_pulls_no_optional_dependency() -> None:
    code = (
        "import sys\n"
        "import whoosh_modern.data_sources.registry as r\n"
        "import whoosh_modern.data_sources.config\n"
        "r.ConnectorRegistry(entry_points=False).connectors()\n"
        "bad = [m for m in ('pandas', 'polars', 'pyarrow', 'sqlalchemy', 'peewee',\n"
        "                   'tortoise', 'pydantic', 'numpy', 'aiosqlite') if m in sys.modules]\n"
        "print(bad)\n"
    )
    src = Path(__file__).resolve().parents[2] / "src"
    out = subprocess.run(
        [sys.executable, "-c", code],
        env={"PYTHONPATH": str(src), "SYSTEMROOT": "C:/Windows", "PATH": ""},
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "[]", out.stdout + out.stderr


# -- create() --------------------------------------------------------------


def test_unknown_type_error() -> None:
    with pytest.raises(ConnectorNotFound, match="Unsupported DataSource type") as exc:
        DataSourceConfig(type="nope").create()
    assert exc.value.code == "connector_not_found"
    assert exc.value.connector_id == "nope"
    assert set(exc.value.available) >= BUILTIN_IDS
    assert isinstance(exc.value, ValueError)


def test_missing_param_error_has_code_and_field() -> None:
    with pytest.raises(ConnectorConfigError, match="requires a 'path'") as exc:
        DataSourceConfig(type="csv").create()
    assert exc.value.code == "connector_config_invalid"
    assert exc.value.field == "path"


def test_type_is_case_insensitive(tmp_path: Path) -> None:
    path = tmp_path / "a.csv"
    path.write_text("id\n1\n", encoding="utf-8")
    assert DataSourceConfig(type="CSV", path=str(path)).create().path == str(path)


def _config_for(cid: str, tmp_path: Path) -> DataSourceConfig:
    src = BUILDERS[cid](tmp_path)
    kw: dict[str, Any] = {"type": cid}
    if cid in ("csv", "json", "parquet"):
        kw["path"] = src.path
    elif cid == "sql":
        kw.update(connection=src.connection, query=src.query)
    elif cid == "rest":
        kw["url"] = src.url
    elif cid == "graphql":
        kw.update(url=src.url, query=src.query)
    elif cid == "pydantic":
        kw["models"] = src._models
    elif cid in ("pandas", "polars"):
        kw["dataframe"] = src._dataframe
    elif cid in ("iterable", "async_iterable"):
        kw["factory"] = src.factory
    elif cid == "sqlalchemy":
        kw.update(connection=src._engine, query="SELECT 1 AS id")
    elif cid == "sqlalchemy_async":
        kw.update(connection="sqlite+aiosqlite://", query="SELECT 1 AS id")
    if cid in ("sql", "sqlalchemy", "sqlalchemy_async"):
        kw["options"] = {"allow_free_query": True}
    return DataSourceConfig(**kw)


EXPECTED_CLASS = {
    "csv": "FastCSVSource",
    "json": "JSONSource",
    "sql": "SQLSource",
    "rest": "RESTSource",
    "graphql": "GraphQLSource",
    "pydantic": "PydanticSource",
    "pandas": "PandasSource",
    "polars": "PolarsSource",
    "parquet": "ParquetSource",
    "iterable": "IterableSource",
    "async_iterable": "AsyncIterableSource",
    "sqlalchemy": "SQLAlchemySource",
    "sqlalchemy_async": "AsyncSQLAlchemySource",
}


@pytest.mark.parametrize("cid", sorted(BUILDERS))
def test_create_builds_every_existing_type(cid: str, tmp_path: Path) -> None:
    source = _config_for(cid, tmp_path).create()
    assert type(source).__name__ == EXPECTED_CLASS[cid]


def test_create_passes_options_through(tmp_path: Path) -> None:
    path = tmp_path / "a.csv"
    path.write_text("a;b\n1;2\n", encoding="utf-8")
    source = DataSourceConfig(
        type="csv", path=str(path), delimiter=";", id_field="a", incremental_field="b"
    ).create()
    assert (source.delimiter, source.id_field, source.incremental_field) == (";", "a", "b")


def block_import(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    """Make importing one module fail, as if its dependency were not installed."""
    real = importlib.import_module

    def fake(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == module:
            raise ImportError(f"No module named {module!r}")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", fake)


def test_missing_extra_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    block_import(monkeypatch, "whoosh_modern.data_sources.sqlalchemy_ds")
    with pytest.raises(ConnectorUnavailable) as exc:
        DataSourceConfig(type="sqlalchemy", connection="sqlite://").create()
    assert exc.value.extra == "models"
    assert exc.value.code == "connector_unavailable"
    assert "whoosh-ng[models]" in str(exc.value)
    assert "requires sqlalchemy to be installed" in str(exc.value)


def test_missing_package_without_extra_names_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    block_import(monkeypatch, "whoosh_modern.data_sources.pandas_ds")
    with pytest.raises(ConnectorUnavailable, match="pip install pandas") as exc:
        DataSourceConfig(type="pandas", dataframe=object()).create()
    assert exc.value.extra is None


# -- register --------------------------------------------------------------


def test_register_and_replace() -> None:
    registry = ConnectorRegistry(entry_points=False)
    registry.register(acme_info())
    assert registry.get("ACME").display_name == "Acme"
    with pytest.raises(ConnectorConfigError, match="already registered"):
        registry.register(acme_info())
    registry.register(acme_info(), replace=True)
    with pytest.raises(ConnectorConfigError, match="empty"):
        registry.register(acme_info(" "))


def test_connector_param_values() -> None:
    cfg = DataSourceConfig(type="acme", options={"token": "t", "region": "eu"})
    assert connector_param_values(cfg, ACME_PARAMS) == {"token": "t", "region": "eu"}
    with pytest.raises(ConnectorConfigError, match="'token'"):
        connector_param_values(DataSourceConfig(type="acme"), ACME_PARAMS)
    # falls back to config attributes when no option is given
    assert connector_param_values(
        DataSourceConfig(type="x", url="u"), (ParamSpec("url", True),)
    ) == {"url": "u"}


# -- third-party entry points ---------------------------------------------


def test_entry_point_connector_is_listed_and_created(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = patch_entry_points(monkeypatch, [FakeEntryPoint("acme", acme_info())])
    registry = ConnectorRegistry()
    assert calls == []  # nothing read at construction
    assert registry.get("acme").builtin is False
    assert "acme" in registry.ids()
    assert registry.get("acme").extra == "acme"
    cfg = DataSourceConfig(type="acme", options={"token": "t"})
    assert registry.create(cfg) == ("acme-source", {"token": "t"})
    assert calls == [{"group": "whoosh_ng.connectors"}]  # read once, new group only


def test_builtin_lookup_does_not_read_entry_points(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = patch_entry_points(monkeypatch, [])
    registry = ConnectorRegistry()
    registry.get("csv")
    assert calls == []


def test_entry_point_callable_and_iterable(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_entry_points(
        monkeypatch,
        [
            FakeEntryPoint("one", lambda: acme_info("one")),
            FakeEntryPoint("many", lambda: [acme_info("two"), acme_info("three")]),
            FakeEntryPoint("tuple", (acme_info("four"),)),
        ],
    )
    ids = ConnectorRegistry().ids()
    assert {"one", "two", "three", "four"} <= set(ids)


def test_entry_point_errors_are_logged_not_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    patch_entry_points(
        monkeypatch,
        [
            FakeEntryPoint("broken", error=RuntimeError("boom")),
            FakeEntryPoint("wrong", "not-a-connector"),
            FakeEntryPoint("empty", []),
            FakeEntryPoint("good", acme_info()),
        ],
    )
    with caplog.at_level(logging.WARNING):
        registry = ConnectorRegistry()
        assert registry.has("acme")
    text = caplog.text
    assert "broken" in text
    assert "boom" in text
    assert "wrong" in text
    assert "empty" in text


def test_entry_point_cannot_shadow_builtin(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    patch_entry_points(monkeypatch, [FakeEntryPoint("csv", acme_info("csv"))])
    with caplog.at_level(logging.WARNING):
        registry = ConnectorRegistry()
        registry.ids()
    assert registry.get("csv").builtin
    assert "id taken" in caplog.text


def test_entry_points_unreadable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(**_: Any) -> Any:
        raise OSError("metadata broken")

    monkeypatch.setattr("importlib.metadata.entry_points", boom)
    with caplog.at_level(logging.WARNING):
        assert set(ConnectorRegistry().ids()) == BUILTIN_IDS


def test_third_party_import_error_gets_extra_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    def factory(cfg: Any) -> Any:
        raise ImportError("No module named 'acme_sdk'")

    info = ConnectorInfo(id="acme", display_name="Acme", factory=factory, extra="acme")
    patch_entry_points(monkeypatch, [FakeEntryPoint("acme", info)])
    with pytest.raises(ConnectorUnavailable, match=r"whoosh-ng\[acme\]") as exc:
        ConnectorRegistry().create(DataSourceConfig(type="acme"))
    assert exc.value.extra == "acme"


def test_unavailable_with_complete_hint_is_not_wrapped() -> None:
    def factory(cfg: Any) -> Any:
        raise ConnectorUnavailable("install pip install 'whoosh-ng[acme]' first", source="acme")

    registry = ConnectorRegistry(entry_points=False)
    registry.register(ConnectorInfo("acme", "Acme", factory, extra="acme"))
    with pytest.raises(ConnectorUnavailable, match="install pip") as exc:
        registry.create(DataSourceConfig(type="acme"))
    assert str(exc.value).count("whoosh-ng[acme]") == 1


def test_dotted_factory_that_fails_to_import_is_unavailable() -> None:
    registry = ConnectorRegistry(entry_points=False)
    registry.register(ConnectorInfo("acme", "Acme", "acme_missing_sdk_xyz:build", extra="acme"))
    with pytest.raises(ConnectorUnavailable, match=r"whoosh-ng\[acme\]") as exc:
        registry.create(DataSourceConfig(type="acme"))
    assert exc.value.extra == "acme"


def test_get_registry_is_a_singleton() -> None:
    assert get_registry() is get_registry()
    assert set(get_registry().ids()) >= BUILTIN_IDS


# -- DataSourceEngine ------------------------------------------------------


def engine_for(**kwargs: Any) -> DataSourceEngine:
    return DataSourceEngine(WhooshNGConfig(data_source=DataSourceConfigModel(**kwargs)))


def test_engine_unknown_type_keeps_message_and_gets_code() -> None:
    with pytest.raises(ConnectorNotFound, match="Unsupported data source type") as exc:
        engine_for(type="unknown").build()
    assert exc.value.code == "connector_not_found"


def test_engine_builds_types_it_used_to_reject(tmp_path: Path) -> None:
    graphql = engine_for(type="graphql", url="https://example.invalid/g", query="{ a }").build()
    assert type(graphql).__name__ == "GraphQLSource"
    async_sql = engine_for(
        type="sqlalchemy_async",
        connection="sqlite+aiosqlite://",
        query="SELECT 1 AS id",
        options={"allow_free_query": True},
    ).build()
    assert type(async_sql).__name__ == "AsyncSQLAlchemySource"
    path = tmp_path / "a.parquet"
    pytest.importorskip("pyarrow")
    import pandas as pd

    pd.DataFrame({"id": [1]}).to_parquet(path)
    assert type(engine_for(type="parquet", path=str(path)).build()).__name__ == "ParquetSource"


@pytest.mark.parametrize(
    ("kwargs", "param"),
    [
        ({"type": "pydantic"}, "models"),
        ({"type": "pandas"}, "dataframe"),
        ({"type": "polars"}, "dataframe"),
        ({"type": "iterable"}, "factory"),
        ({"type": "async_iterable"}, "factory"),
        ({"type": "tortoise"}, "model"),
        ({"type": "peewee"}, "model"),
        ({"type": "sqlalchemy"}, "engine"),
    ],
)
def test_engine_types_built_from_code_explain_what_is_missing(
    kwargs: dict[str, Any], param: str
) -> None:
    with pytest.raises(ConnectorConfigError, match=param):
        engine_for(**kwargs).build()


def test_engine_missing_params_raise_config_error() -> None:
    for cfg in ({"type": "csv"}, {"type": "json"}, {"type": "sql"}, {"type": "rest"}):
        with pytest.raises(ValueError, match="requires"):
            engine_for(**cfg).build()


def test_engine_applies_id_and_incremental_fields(tmp_path: Path) -> None:
    # Regression: the engine used to drop id_field/incremental_field/document_path.
    path = tmp_path / "a.json"
    path.write_text('{"items": [{"id": 1, "t": 2}]}', encoding="utf-8")
    source = engine_for(
        type="json", path=str(path), id_field="id", incremental_field="t", document_path="items"
    ).build()
    assert (source.id_field, source.incremental_field, source.document_path) == ("id", "t", "items")
    csv = tmp_path / "a.csv"
    csv.write_text("id\n1\n", encoding="utf-8")
    assert engine_for(type="csv", path=str(csv), id_field="id").build().id_field == "id"
    rest = engine_for(
        type="rest", url="https://example.invalid", pagination="page", page_size=7, timeout=3
    ).build()
    assert (rest.pagination, rest.page_size, rest.timeout) == ("page", 7, 3)


def test_engine_builds_third_party_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_entry_points(monkeypatch, [FakeEntryPoint("acme", acme_info())])
    monkeypatch.setattr("whoosh_modern.data_sources.registry._default", ConnectorRegistry())
    source = engine_for(type="acme", options={"token": "t", "region": "eu"}).build()
    assert source == ("acme-source", {"token": "t", "region": "eu"})


def test_config_repr_hides_empty_options() -> None:
    assert "options" not in repr(DataSourceConfig(type="csv", path="a.csv"))
    assert "options" in repr(DataSourceConfig(type="acme", options={"a": 1}))
