"""Tests for FieldSpec contracts, schema modes and the quality report."""

from __future__ import annotations

import asyncio
import datetime as dt
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import DATETIME, ID, NUMERIC, STORED, TEXT
from whoosh.query import NumericRange
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.exceptions import ValidationError
from whoosh_modern.schema_contract import COERCIONS, FieldSpec, QualityReport
from whoosh_modern.views import SearchView

ROWS = [
    (1, "Blue", "1999", "2024-01-01"),
    (2, "Red", "invalid-year", "2024-01-02"),
    (3, "Green", "2019.0", "2024-01-03"),
    (4, "Black", None, "2024-01-04"),
]


def _db(rows: list[tuple[Any, ...]] = ROWS) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE albums (id INTEGER, title TEXT, year TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO albums VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    return conn


def _source(conn: sqlite3.Connection, **kwargs: Any) -> SQLSource:
    return SQLSource(
        connection=conn,
        query="SELECT * FROM albums ORDER BY id",
        id_field="id",
        **kwargs,
        allow_free_query=True,
    )


def _stored(index: Any) -> dict[str, dict[str, Any]]:
    with index.searcher() as searcher:
        return {str(doc["id"]): doc for doc in searcher.all_stored_fields()}


# -- coercions -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "raw", "expected"),
    [
        ("int", 7, 7),
        ("int", 7.0, 7),
        ("int", " 42 ", 42),
        ("int", "2019.0", 2019),
        ("float", 3, 3.0),
        ("float", "2.5", 2.5),
        ("bool", True, True),
        ("bool", 0, False),
        ("bool", "Yes", True),
        ("bool", "off", False),
        ("date", "2024-03-05", dt.date(2024, 3, 5)),
        ("date", dt.datetime(2024, 3, 5, 10), dt.date(2024, 3, 5)),
        ("date", dt.date(2024, 3, 5), dt.date(2024, 3, 5)),
        ("datetime", "2024-03-05T10:00:00", dt.datetime(2024, 3, 5, 10)),
        ("datetime", "2024-03-05T10:00:00Z", dt.datetime(2024, 3, 5, 10)),
        ("datetime", "2024-03-05T12:00:00+02:00", dt.datetime(2024, 3, 5, 10)),
        ("datetime", dt.date(2024, 3, 5), dt.datetime(2024, 3, 5)),
        ("str", 12, "12"),
        ("str", "x", "x"),
    ],
)
def test_coercion_accepts(name: str, raw: Any, expected: Any) -> None:
    assert COERCIONS[name](raw) == expected


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("int", True),
        ("int", 1.5),
        ("int", "1.5"),
        ("int", "invalid-year"),
        ("int", "   "),
        ("float", False),
        ("float", "abc"),
        ("bool", 2),
        ("bool", "maybe"),
        ("date", "05/03/2024"),
        ("datetime", "not a date"),
    ],
)
def test_coercion_rejects(name: str, raw: Any) -> None:
    with pytest.raises((ValueError, TypeError)):
        COERCIONS[name](raw)


# -- FieldSpec -----------------------------------------------------------------


def test_fieldspec_rejects_unknown_coercion() -> None:
    with pytest.raises(ValueError, match="unknown coercion"):
        FieldSpec(NUMERIC(int), coerce="integer")


def test_fieldspec_rejects_non_callable_coerce() -> None:
    with pytest.raises(ValueError, match="callable"):
        FieldSpec(NUMERIC(int), coerce=3)  # type: ignore[arg-type]


def test_fieldspec_rejects_unknown_on_error() -> None:
    with pytest.raises(ValueError, match="on_error"):
        FieldSpec(NUMERIC(int), on_error="ignore")  # type: ignore[arg-type]


def test_fieldspec_convert() -> None:
    assert FieldSpec(TEXT).convert(" a ") == " a "
    assert FieldSpec(NUMERIC(int), coerce="int").convert("3") == 3
    assert FieldSpec(TEXT, coerce=str.upper).convert("a") == "A"


# -- QualityReport -------------------------------------------------------------


def test_quality_report_counts_and_samples() -> None:
    report = QualityReport(sample_limit=2)
    for value in ("a", "a", "b", "c"):
        report.record("year", value)
    assert report.rejected == {"year": 4}
    assert report.samples == {"year": ["a", "b"]}
    assert report.total_rejected == 4
    report.skipped_documents = 1
    assert report.to_dict() == {
        "rejected": {"year": 4},
        "samples": {"year": ["a", "b"]},
        "skipped_documents": 1,
        "total_rejected": 4,
    }
    report.reset()
    assert report.to_dict()["total_rejected"] == 0
    assert report.skipped_documents == 0


# -- SearchView options --------------------------------------------------------


def test_unknown_schema_mode_raises() -> None:
    with pytest.raises(ValueError, match="schema_mode"):
        SearchView("v", _source(_db()), schema_mode="auto")


def test_discover_mode_refuses_fields() -> None:
    with pytest.raises(ValueError, match="discover"):
        SearchView("v", _source(_db()), fields={"id": ID}, schema_mode="discover")


def test_contract_mode_needs_fields() -> None:
    with pytest.raises(ValueError, match="contract"):
        SearchView("v", _source(_db()), schema_mode="contract")


def test_contract_mode_refuses_exclude() -> None:
    with pytest.raises(ValueError, match="exclude"):
        SearchView(
            "v", _source(_db()), fields={"id": ID}, schema_mode="contract", exclude=["title"]
        )


# -- on_error policies ---------------------------------------------------------


def test_on_error_null_keeps_raw_and_reports(tmp_path: Path) -> None:
    issues: list[tuple[str, Any]] = []
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", keep_raw="year_raw"),
        },
        on_quality_issue=lambda field, raw, exc: issues.append((field, raw)),
    )
    index = view.build(str(tmp_path))
    assert isinstance(index.schema["year_raw"], STORED)
    docs = _stored(index)
    assert docs["1"]["year"] == 1999
    assert docs["3"]["year"] == 2019
    assert "year" not in docs["2"]
    assert docs["2"]["year_raw"] == "invalid-year"
    assert docs["1"]["year_raw"] == "1999"
    assert "year" not in docs["4"]
    assert "year_raw" not in docs["4"]
    assert issues == [("year", "invalid-year")]
    assert view.quality_report().rejected == {"year": 1}
    assert view.quality_report().samples == {"year": ["invalid-year"]}
    with index.searcher() as searcher:
        hits = searcher.search(NumericRange("year", 2000, 2030))
        assert [hit["id"] for hit in hits] == ["3"]


def test_on_error_default(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "year": FieldSpec(
                NUMERIC(int, stored=True), coerce="int", on_error="default", default=0
            ),
        },
    )
    docs = _stored(view.build(str(tmp_path)))
    assert docs["2"]["year"] == 0
    assert "year" not in docs["4"]


def test_on_error_default_without_value_leaves_field_out(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", on_error="default"),
        },
    )
    docs = _stored(view.build(str(tmp_path)))
    assert "year" not in docs["2"]


def test_on_error_skip_document(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", on_error="skip_document"),
        },
    )
    docs = _stored(view.build(str(tmp_path)))
    assert sorted(docs) == ["1", "3", "4"]
    assert view.quality_report().skipped_documents == 1


def test_on_error_raise(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", on_error="raise"),
        },
    )
    with pytest.raises(ValidationError, match="invalid-year"):
        view.build(str(tmp_path))


def test_spec_without_coerce_uses_field_conversion(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={
            "id": ID(stored=True),
            "updated_at": FieldSpec(DATETIME(stored=True), coerce="datetime"),
        },
    )
    docs = _stored(view.build(str(tmp_path)))
    assert docs["1"]["updated_at"] == dt.datetime(2024, 1, 1)


def test_plain_override_still_raises_on_bad_value(tmp_path: Path) -> None:
    view = SearchView(
        "albums", _source(_db()), fields={"id": ID(stored=True), "year": NUMERIC(int, stored=True)}
    )
    with pytest.raises(ValidationError):
        view.build(str(tmp_path))


def test_quality_report_reset_between_builds(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={"id": ID(stored=True), "year": FieldSpec(NUMERIC(int, stored=True), coerce="int")},
    )
    view.build(str(tmp_path / "a"))
    view.build(str(tmp_path / "b"))
    assert view.quality_report().rejected == {"year": 1}


# -- schema modes --------------------------------------------------------------


def test_merge_mode_with_exclude(tmp_path: Path) -> None:
    view = SearchView("albums", _source(_db()), exclude=["updated_at"])
    index = view.build(str(tmp_path))
    assert "updated_at" not in index.schema
    assert "title" in index.schema


def test_contract_mode_uses_fields_only(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        schema_mode="contract",
        fields={
            "id": ID(stored=True, unique=True),
            "title": FieldSpec(TEXT(stored=True)),
        },
    )
    index = view.build(str(tmp_path))
    assert sorted(index.schema.names()) == ["id", "title"]
    assert _stored(index)["2"] == {"id": "2", "title": "Red"}


def test_contract_mode_missing_required_field(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        schema_mode="contract",
        fields={"id": ID(stored=True), "genre": FieldSpec(TEXT(stored=True))},
    )
    with pytest.raises(ValidationError, match="genre"):
        view.build(str(tmp_path))


def test_contract_mode_optional_field_may_be_missing(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        schema_mode="contract",
        fields={"id": ID(stored=True), "genre": FieldSpec(TEXT(stored=True), required=False)},
    )
    index = view.build(str(tmp_path))
    assert "genre" in index.schema


def test_discover_mode(tmp_path: Path) -> None:
    view = SearchView("albums", _source(_db()), schema_mode="discover")
    index = view.build(str(tmp_path))
    assert {"id", "title", "year", "updated_at"} <= set(index.schema.names())


# -- refresh -------------------------------------------------------------------


def test_refresh_applies_field_specs(tmp_path: Path) -> None:
    conn = _db(ROWS[:1])
    view = SearchView(
        "albums",
        _source(conn, incremental_field="updated_at"),
        incremental_field="updated_at",
        fields={
            "id": ID(stored=True, unique=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", keep_raw="year_raw"),
        },
    )
    view.build(str(tmp_path))
    conn.executemany("INSERT INTO albums VALUES (?, ?, ?, ?)", ROWS[1:3])
    conn.commit()
    view.refresh()
    docs = _stored(view._index)
    assert docs["3"]["year"] == 2019
    assert docs["2"]["year_raw"] == "invalid-year"
    assert "year" not in docs["2"]
    assert view.quality_report().rejected == {"year": 1}


def _skip_view(conn: sqlite3.Connection) -> SearchView:
    return SearchView(
        "albums",
        _source(conn, incremental_field="updated_at"),
        incremental_field="updated_at",
        fields={
            "id": ID(stored=True, unique=True),
            "year": FieldSpec(NUMERIC(int, stored=True), coerce="int", on_error="skip_document"),
        },
    )


def test_refresh_skip_document_removes_stale_version(tmp_path: Path) -> None:
    conn = _db(ROWS[:1])
    view = _skip_view(conn)
    view.build(str(tmp_path))
    conn.execute("UPDATE albums SET year = 'bad', updated_at = '2024-02-01' WHERE id = 1")
    conn.commit()
    view.refresh()
    assert _stored(view._index) == {}
    assert view.quality_report().skipped_documents == 1


def test_arefresh_skip_document_removes_stale_version(tmp_path: Path) -> None:
    conn = _db(ROWS[:1])
    view = _skip_view(conn)
    view.build(str(tmp_path))
    conn.execute("UPDATE albums SET year = 'bad', updated_at = '2024-02-01' WHERE id = 1")
    conn.commit()
    asyncio.run(view.arefresh())
    assert _stored(view._index) == {}


def test_quality_report_concurrent_records() -> None:
    from concurrent.futures import ThreadPoolExecutor

    report = QualityReport()

    def work(_: int) -> None:
        for i in range(500):
            report.record("year", i % 5)
            report.record_skip()

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(work, range(4)))
    assert report.rejected == {"year": 2000}
    assert report.skipped_documents == 2000
    assert report.to_dict()["total_rejected"] == 2000


def test_coerce_doc_without_init_state() -> None:
    view = SearchView.__new__(SearchView)
    schema = SearchView("v", _source(_db())).source.discover_schema()
    assert view._coerce_doc({"title": "x"}, schema) == {"title": "x"}


# -- async ---------------------------------------------------------------------


def test_abuild_with_sync_source(tmp_path: Path) -> None:
    view = SearchView(
        "albums",
        _source(_db()),
        fields={"id": ID(stored=True), "year": FieldSpec(NUMERIC(int, stored=True), coerce="int")},
    )
    index = asyncio.run(view.abuild(str(tmp_path)))
    assert _stored(index)["1"]["year"] == 1999
    assert view.quality_report().rejected == {"year": 1}
