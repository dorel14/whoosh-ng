"""Tests for the datasets package (mapping, dataset, store)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from whoosh.fields import ID, KEYWORD, NUMERIC, TEXT
from whoosh_modern.data_sources.registry import ConnectorRegistry
from whoosh_modern.datasets import (
    Dataset,
    DatasetConflictError,
    DatasetError,
    DatasetStore,
    FieldMapping,
    FileDatasetStore,
    MappingError,
    MappingSpec,
    SourceRef,
)
from whoosh_modern.discovery import analyze


def _mapping() -> MappingSpec:
    return MappingSpec(
        (
            FieldMapping("pk", "id", role="id", required=True),
            FieldMapping("title", role="text", analyzer="stemming"),
            FieldMapping(
                "price", "cost", role="numeric", convert="float", options={"sortable": True}
            ),
            FieldMapping("tags", role="keyword"),
            FieldMapping("secret_blob", role="exclude"),
            FieldMapping("emb", role="vector", options={"dimension": 8, "model": "m"}),
        )
    )


def _dataset(**kw: object) -> Dataset:
    args: dict[str, object] = {
        "name": "books",
        "source_ref": SourceRef("csv", {"path": "a.csv"}),
        "id_field": "id",
        "mapping": _mapping(),
    }
    args.update(kw)
    return Dataset(**args)  # type: ignore[arg-type]


def test_mapping_round_trip_json() -> None:
    spec = _mapping()
    assert MappingSpec.from_json(spec.to_json()) == spec
    assert MappingSpec.from_dict(json.loads(json.dumps(spec.to_dict()))) == spec


def test_mapping_rejects_unknown_values() -> None:
    with pytest.raises(MappingError, match="conversion"):
        FieldMapping("a", convert="lambda x: x")
    with pytest.raises(MappingError, match="role"):
        FieldMapping("a", role="nope")
    with pytest.raises(MappingError, match="on_error"):
        FieldMapping("a", on_error="x")
    with pytest.raises(MappingError, match="analyzer"):
        FieldMapping("a", analyzer="x")
    with pytest.raises(MappingError, match="option"):
        FieldMapping("a", options={"evil": 1})
    with pytest.raises(MappingError, match="JSON"):
        FieldMapping("a", default=object())
    with pytest.raises(MappingError, match="unknown mapping keys"):
        FieldMapping.from_dict({"source": "a", "bogus": 1})


def test_compile_to_field_specs_and_schema() -> None:
    specs = _mapping().compile()
    assert list(specs) == ["id", "title", "cost", "tags"]
    assert specs["cost"].coerce == "float"
    schema = _mapping().build_schema()
    assert isinstance(schema["id"], ID)
    assert isinstance(schema["title"], TEXT)
    assert isinstance(schema["cost"], NUMERIC)
    assert schema["cost"].numtype is float
    assert isinstance(schema["tags"], KEYWORD)
    assert "secret_blob" not in schema.names()
    assert "emb" not in schema.names()


def test_duplicate_target_on_compile() -> None:
    spec = MappingSpec((FieldMapping("a", "x"), FieldMapping("b", "x")))
    with pytest.raises(MappingError, match="duplicate"):
        spec.compile()


def test_from_report() -> None:
    docs = [
        {"pk": i, "title": f"t{i}", "price": 1.5 * i, "ok": True, "when": f"2024-01-0{i + 1}"}
        for i in range(5)
    ]
    spec = MappingSpec.from_report(analyze(docs))
    roles = {m.source: m.role for m in spec.fields}
    assert roles["pk"] == "id"
    assert roles["price"] == "numeric"
    assert roles["ok"] == "boolean"
    assert roles["title"] in ("text", "keyword")
    assert spec.build_schema() is not None


def test_dataset_round_trip_and_validate_ok() -> None:
    ds = _dataset()
    assert Dataset.from_dict(json.loads(json.dumps(ds.to_dict()))) == ds
    assert ds.validate(ConnectorRegistry(entry_points=False)) == []
    assert ds.build_schema().names()


def test_validate_issues() -> None:
    reg = ConnectorRegistry(entry_points=False)
    ds = _dataset(
        source_ref=SourceRef("nope"),
        id_field="missing",
        mapping=MappingSpec(
            (
                FieldMapping("a", "x", role="text"),
                FieldMapping("b", "x", role="text"),
                FieldMapping("v", role="vector"),
            )
        ),
    )
    codes = {i.code for i in ds.validate(reg)}
    assert {
        "unknown_connector",
        "duplicate_target",
        "id_not_in_mapping",
        "vector_dimension",
    } <= codes
    with pytest.raises(DatasetError):
        ds.build_schema()
    wrong_role = _dataset(mapping=MappingSpec((FieldMapping("a", "id", role="text"),)))
    assert "id_role" in {i.code for i in wrong_role.validate(reg)}
    assert "empty_mapping" in {i.code for i in _dataset(mapping=MappingSpec()).validate(reg)}


@pytest.mark.parametrize(
    "options",
    [
        {"url": "postgresql://u:pw@h/db"},
        {"password": "hunter2"},
        {"headers": {"Authorization": "Bearer abc"}},
        {"dsn": "host=h password=abc"},
    ],
)
def test_inline_secrets_refused(options: dict[str, object]) -> None:
    with pytest.raises(DatasetError):
        SourceRef("sql", options)


def test_secret_refs_allowed() -> None:
    ref = SourceRef("sql", {"url": "env:DB_URL", "password": "keyring:svc/user"})
    assert ref.options["password"] == "keyring:svc/user"
    with pytest.raises(DatasetError):
        _dataset(index_params={"api_key": "abc"})


@pytest.mark.parametrize("name", ["", "A", "../x", "a b", "-a", "a" * 70])
def test_bad_names(name: str) -> None:
    with pytest.raises(DatasetError):
        _dataset(name=name)


def test_store_save_get_list_delete(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path / "ds")
    assert isinstance(store, DatasetStore)
    assert store.list() == []
    assert store.get("books") is None
    saved = store.save(_dataset())
    assert saved.version == 1
    assert saved.created
    assert saved.updated
    store.save(_dataset(name="alpha"))
    assert [d.name for d in store.list()] == ["alpha", "books"]
    assert store.get("books") == saved
    assert store.delete("books") is True
    assert store.delete("books") is False
    assert not list((tmp_path / "ds").glob("*.tmp"))


def test_store_versioning(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    v1 = store.save(_dataset())
    v2 = store.save(_dataset(version=v1.version, id_field="id"))
    assert v2.version == 2
    assert v2.created == v1.created
    with pytest.raises(DatasetConflictError, match="reload"):
        store.save(v1)
    with pytest.raises(DatasetConflictError):
        store.save(_dataset())  # new dataset over an existing one


def test_store_atomic_failure_keeps_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileDatasetStore(tmp_path)
    v1 = store.save(_dataset())
    before = (tmp_path / "books.json").read_text(encoding="utf-8")

    def boom(*_: object) -> None:
        raise OSError("disk")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk"):
        store.save(v1)
    monkeypatch.undo()
    assert (tmp_path / "books.json").read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("*.tmp"))
    assert "\r" not in before


def test_store_corrupt_file_and_bad_name(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    store = FileDatasetStore(tmp_path)
    with pytest.raises(DatasetError, match="corrupt"):
        store.get("bad")
    with pytest.raises(DatasetError):
        store.get("../etc")


@pytest.mark.parametrize(
    ("role", "option"),
    [("date", "field_boost"), ("id", "phrase"), ("boolean", "sortable"), ("metadata", "unique")],
)
def test_option_not_accepted_by_role_field_is_refused(role: str, option: str) -> None:
    with pytest.raises(MappingError, match="unknown option"):
        FieldMapping(source="x", role=role, options={option: True})


def test_store_waits_for_lock_then_fails(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path, lock_timeout=0.1)
    (tmp_path / "books.json.lock").write_text("")
    with pytest.raises(DatasetError, match="lock"):
        store.save(_dataset())
    assert store.get("books") is None


def test_store_removes_stale_lock(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path, lock_timeout=0.1)
    lock = tmp_path / "books.json.lock"
    lock.write_text("")
    os.utime(lock, (0, 0))
    assert store.save(_dataset()).version == 1
    assert not lock.exists()


def test_delete_waits_for_the_dataset_lock(tmp_path: Path) -> None:
    from whoosh_modern._atomic import exclusive_lock

    store = FileDatasetStore(tmp_path / "ds", lock_timeout=0.2)
    store.save(_dataset())
    lock = store._path("books").with_name("books.json.lock")
    with exclusive_lock(lock, 1.0, RuntimeError), pytest.raises(DatasetError):
        store.delete("books")
    assert store.get("books") is not None
    assert store.delete("books") is True
    assert store.delete("books") is False
