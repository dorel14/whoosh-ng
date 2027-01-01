"""Identifiers made of several fields: finding, mapping and reading them."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh_modern.data_sources.changes import Change
from whoosh_modern.datasets import FieldMapping, MappingSpec
from whoosh_modern.datasets.mapping import MappingError, compose_id, composed_id
from whoosh_modern.discovery import SchemaReport, analyze, check_key, find_keys
from whoosh_modern.sync.bridge import DocumentMapper, RowRejectedError, to_index_change

ROWS = [{"order": n // 3, "line": n % 3, "item": f"A{n % 2}", "shop": "S"} for n in range(30)]


def test_find_keys() -> None:
    assert find_keys(ROWS, ["shop", "order", "line", "item"]) == (("order", "line"),)
    assert find_keys(ROWS, ["line", "item"]) == ()
    assert find_keys([], ["line"]) == ()
    assert find_keys([*ROWS, {"order": 99}], ["order", "line"]) == ()  # an empty part
    assert find_keys([{"a": 1, "b": 1}, {"a": 2, "b": 2}], ["a", "b"]) == (("a",), ("b",))


def test_check_key() -> None:
    check = check_key([*ROWS, {"order": 1, "line": None}], ["order"])
    assert (check.empty, check.repeated, check.unique) == (0, 21, False)
    assert check_key([{"a": None}, {"a": ""}, {"a": 1}], ["a"]).empty == 2


def test_report_proposes_and_survives_json() -> None:
    report = analyze(ROWS)
    assert report.key_candidates == (("order", "line"),)
    assert not report.is_declared_key(["order", "line"])
    assert SchemaReport.from_dict(report.to_dict()) == report
    spec = MappingSpec.from_report(report, report.key_candidates[0])
    assert MappingSpec.from_json(spec.to_json()) == spec
    assert [f.target for f in spec.fields if f.role == "id"] == ["id"]
    assert "parts" not in spec.fields[0].to_dict()
    assert [f.role for f in MappingSpec.from_report(report, ()).fields if f.role == "id"] == []


def test_compose_id_never_mixes_values() -> None:
    assert compose_id([1001, 2]) == "1001|2"
    made = {compose_id(v) for v in (["a|b", "c"], ["a", "b|c"], ["a\\", "b|c"], ["a\\|b", "c"])}
    assert len(made) == 4


def test_parts_need_an_identifier() -> None:
    with pytest.raises(MappingError, match="parts need"):
        FieldMapping("a+b", role="text", parts=("a", "b"))
    with pytest.raises(MappingError, match="parts need"):
        FieldMapping("a", role="id", parts=("a", "a"))


def test_mapper() -> None:
    spec = MappingSpec((FieldMapping("order", role="numeric"), composed_id(["order", "line"], [])))
    mapper = DocumentMapper(spec, "id")
    assert mapper.map_document({"order": 7, "line": 2}) == {"order": 7, "id": "7|2"}
    with pytest.raises(RowRejectedError, match="'line' is empty"):
        mapper.map_document({"order": 7, "line": None})
    assert to_index_change(Change.delete((7, 2)), mapper).doc_id == "7|2"


def test_sql_tables(tmp_path: Path) -> None:
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from whoosh_modern.data_sources.errors import NoUsableKeyError
    from whoosh_modern.data_sources.sql_table import SQLTableSource

    url = f"sqlite:///{tmp_path / 'a.db'}"
    engine = sqlalchemy.create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql("create table pk(a int, b int, primary key(a, b))")
        conn.exec_driver_sql("create table uk(a int not null, b int not null, c int, unique(a, b))")
        conn.exec_driver_sql("create table none(a int, b int, c int)")
        for n in range(20):
            conn.exec_driver_sql("insert into pk values (?, ?)", (n // 4, n % 4))
            conn.exec_driver_sql("insert into uk values (?, ?, 1)", (n // 4, n % 4))
            conn.exec_driver_sql("insert into none values (?, ?, ?)", (n // 4, n % 4, n or None))
    engine.dispose()

    for table in ("pk", "uk"):
        report = analyze(SQLTableSource(url, table))
        assert report.key_candidates == (("a", "b"),)
        assert report.is_declared_key(["b", "a"])
        assert len(list(SQLTableSource(url, table, batch_size=3).iter_documents())) == 20

    assert analyze(SQLTableSource(url, "none")).key_candidates == (("a", "b"),)
    with pytest.raises(NoUsableKeyError):
        list(SQLTableSource(url, "none").iter_documents())
    chosen = SQLTableSource(url, "none", key_columns=["a", "b"], batch_size=3)
    assert len(list(chosen.iter_documents())) == 20
    for wrong, why in ((["a"], "repeated"), (["a", "c"], "empty")):
        with pytest.raises(NoUsableKeyError, match=why):
            list(SQLTableSource(url, "none", key_columns=wrong).iter_documents())
