"""Tests of the DSM-4 schema discovery engine and report."""

# ruff: noqa: PT018

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from whoosh_modern.data_sources.sql_table import SQLTableSource
from whoosh_modern.discovery import FieldReport, Provenance, SchemaReport, analyze
from whoosh_modern.discovery.engine import MAX_EXAMPLE_LENGTH


def test_normalized_types_and_mixed() -> None:
    docs: list[dict[str, Any]] = [
        {"s": "a", "i": 1, "f": 1.5, "b": True, "j": {"k": 1}, "x": b"\x00\x01", "m": 1, "n": None},
        {"s": "b", "i": 2, "f": 2, "b": False, "j": [1], "x": b"2", "m": "text", "n": None},
    ]
    r = analyze(docs)
    got = {f.name: f.normalized_type for f in r.fields}
    assert got == {
        "s": "string",
        "i": "int",
        "f": "float",
        "b": "bool",
        "j": "json",
        "x": "binary",
        "m": "mixed",
        "n": "null",
    }
    assert r.rows_seen == 2


def test_python_dates_and_iso_strings() -> None:
    r = analyze(
        [
            {"d": date(2024, 1, 2), "dt": datetime(2024, 1, 2, 3, 4), "sd": "2024-01-02"},
            {"d": date(2024, 1, 3), "dt": datetime(2024, 1, 3, 3, 4), "sd": "2024-02-30"},
            {"d": date(2024, 1, 4), "dt": "2024-01-04T10:00:00Z", "sd": "2024-01-05"},
        ]
    )
    assert r.field("d").normalized_type == "date"
    assert r.field("dt").normalized_type == "datetime"
    assert r.field("sd").normalized_type == "mixed"  # 2024-02-30 is not a date
    only = analyze([{"a": "2024-01-02 10:00"}, {"a": "2024-01-03T11:30:00+02:00"}])
    assert only.field("a").normalized_type == "datetime"
    assert only.field("a").suggested_type == "DATETIME"
    assert "date" in only.field("a").roles


def test_nulls_and_missing_keys() -> None:
    r = analyze([{"a": 1}, {"a": None, "late": "x"}, {"a": 3, "late": "y"}, {}])
    a, late = r.field("a"), r.field("late")
    assert a.null_rate == 0.5 and a.nullable
    assert a.provenance["nullable"] is Provenance.ESTIMATED
    assert late.null_rate == 0.5  # missing in rows 1 and 4
    assert r.field("a").distinct_estimate == 2


def test_id_candidates_and_ordering() -> None:
    docs = [
        {"uid": "u1", "code": 1, "cat": "x", "ref_id": 7, "opt": None},
        {"uid": "u2", "code": 1, "cat": "x", "ref_id": 7, "opt": "k"},
        {"uid": "u3", "code": 2, "cat": "y", "ref_id": 7, "opt": "j"},
    ]
    r = analyze(docs)
    assert r.field("uid").is_id_candidate
    assert r.field("uid").provenance["is_id_candidate"] is Provenance.ESTIMATED
    assert r.field("ref_id").provenance["is_id_candidate"] is Provenance.INFERRED
    assert not r.field("code").is_id_candidate
    assert not r.field("opt").is_id_candidate
    assert r.id_candidates == ("uid", "ref_id")
    assert "id" in r.field("uid").roles


def test_text_numeric_metadata_roles() -> None:
    long = "lorem ipsum dolor sit amet consectetur adipiscing elit"
    r = analyze([{"body": long + str(i), "n": 1.5, "tag": "a"} for i in range(3)])
    assert "text" in r.field("body").roles and r.field("body").suggested_type == "TEXT"
    assert r.field("n").roles == ("numeric",) and r.field("n").suggested_type == "NUMERIC"
    assert r.field("tag").roles == ("metadata",) and r.field("tag").suggested_type == "KEYWORD"


def test_examples_truncated_and_redacted() -> None:
    r = analyze([{"t": "z" * 500, "b": b"secret"}] + [{"t": str(i), "b": b"x"} for i in range(9)])
    ex = r.field("t").examples
    assert len(ex) == 3 and len(ex[0]) == MAX_EXAMPLE_LENGTH and ex[0].endswith("\u2026")
    assert all("secret" not in e for e in r.field("b").examples)
    assert r.field("b").examples[0] == "<binary 6 bytes>"


def test_distinct_cap_marks_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("whoosh_modern.discovery.engine.MAX_DISTINCT", 5)
    r = analyze([{"v": i} for i in range(20)])
    f = r.field("v")
    assert f.distinct_bounded and f.distinct_estimate == 5
    assert not f.is_id_candidate  # uniqueness cannot be confirmed past the cap


def test_sample_size_limits_rows() -> None:
    def gen() -> Any:
        yield from ({"a": i} for i in range(100))

    r = analyze(gen(), sample_size=10)
    assert r.rows_seen == 10 and r.sample_size == 10
    assert analyze([{"a": 1}]).sample_size == 1000
    with pytest.raises(ValueError, match="at least 1"):
        analyze([], sample_size=0)
    with pytest.raises(TypeError):
        analyze([1, 2])


def test_empty_input() -> None:
    r = analyze([])
    assert r.fields == () and r.rows_seen == 0 and r.id_candidates == ()
    assert r.fingerprint


def test_fingerprint_stable_and_sensitive() -> None:
    a = analyze([{"id": 1, "t": "x"}])
    assert a.fingerprint == analyze([{"t": "x", "id": 1}]).fingerprint
    assert a.fingerprint != analyze([{"id": 1, "t": "x", "u": "y"}]).fingerprint


def test_to_dict_round_trip() -> None:
    r = analyze([{"id": 1, "t": "abc", "d": "2024-01-01", "n": None}, {"id": 2, "t": "d"}])
    data = json.loads(json.dumps(r.to_dict()))
    back = SchemaReport.from_dict(data)
    assert back == r
    assert isinstance(back.fields[0], FieldReport)
    assert back.fields[0].provenance["roles"] is Provenance.INFERRED
    with pytest.raises(KeyError):
        r.field("nope")


@pytest.fixture
def sql_url(tmp_path: Path) -> str:
    path = tmp_path / "d.db"
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE items (id INTEGER PRIMARY KEY, sku VARCHAR(20) NOT NULL UNIQUE, "
                "price REAL, note TEXT, created DATE, ext_id INTEGER)"
            )
        )
        for i in range(1, 5):
            conn.execute(
                sa.text("INSERT INTO items VALUES (:i, :s, :p, NULL, '2024-01-0' || :i, 9)"),
                {"i": i, "s": f"S{i}", "p": i * 2},
            )
    eng.dispose()
    return f"sqlite:///{path}"


def test_sql_source_merges_guaranteed_facts(sql_url: str) -> None:
    src = SQLTableSource(sql_url, "items")
    r = analyze(src)
    src.close()
    assert r.source == "sql_table:items"
    pk, sku, price, note = (r.field(n) for n in ("id", "sku", "price", "note"))
    assert pk.source_type == "INTEGER" and pk.provenance["source_type"] is Provenance.GUARANTEED
    assert pk.provenance["is_id_candidate"] is Provenance.GUARANTEED
    assert sku.is_id_candidate and sku.provenance["is_id_candidate"] is Provenance.GUARANTEED
    assert not sku.nullable and sku.provenance["nullable"] is Provenance.GUARANTEED
    assert price.nullable and price.provenance["nullable"] is Provenance.GUARANTEED
    assert price.normalized_type == "float"  # declared REAL, sampled ints
    assert price.provenance["normalized_type"] is Provenance.GUARANTEED
    assert note.normalized_type == "string" and note.null_rate == 1.0
    assert r.field("created").normalized_type == "date"
    assert r.field("ext_id").provenance["is_id_candidate"] is Provenance.INFERRED
    assert r.id_candidates[:2] == ("id", "sku")


def test_plain_dicts_have_no_guaranteed_facts(sql_url: str) -> None:
    src = SQLTableSource(sql_url, "items")
    docs = list(src.iter_documents())
    src.close()
    r = analyze(docs)
    assert r.field("id").source_type is None
    assert all(Provenance.GUARANTEED not in f.provenance.values() for f in r.fields)
    assert r.field("id").provenance["is_id_candidate"] is Provenance.ESTIMATED


def test_empty_table_still_reports_columns(tmp_path: Path) -> None:
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'e.db'}")
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
    eng.dispose()
    src = SQLTableSource(f"sqlite:///{tmp_path / 'e.db'}", "t")
    r = analyze(src)
    src.close()
    assert r.rows_seen == 0
    assert [f.name for f in r.fields] == ["id", "name"]
    assert r.field("id").normalized_type == "int" and r.field("id").is_id_candidate
    assert r.id_candidates == ("id",)


def test_discovery_sample_size_from_options() -> None:
    class Opt:
        discovery_sample_size = 3

    class Src:
        options = Opt()
        name = "fake"

        def iter_documents(self) -> Any:
            return iter({"a": i} for i in range(50))

    r = analyze(Src())
    assert r.rows_seen == 3 and r.source == "fake"


def test_non_string_keys_are_counted() -> None:
    report = analyze([{1: "a", "x": 1}, {1: "b", "x": 2}])
    field = next(f for f in report.fields if f.name == "1")
    assert field.null_rate == 0.0
    assert field.normalized_type == "string"
