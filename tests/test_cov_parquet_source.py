"""Coverage tests for ``whoosh_modern.data_sources.parquet_ds`` using small local parquet files."""

from __future__ import annotations

import builtins
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

pd = pytest.importorskip("pandas")
pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from whoosh_modern.data_sources.parquet_ds import ParquetSource, _to_datetime  # noqa: E402
from whoosh_modern.exceptions import DataSourceError  # noqa: E402

ROWS = [
    {"id": 1, "title": "alpha", "score": 1.5, "day": date(2024, 1, 2)},
    {"id": 2, "title": "beta", "score": 2.5, "day": date(2024, 2, 3)},
    {"id": 3, "title": "gamma", "score": 3.5, "day": date(2024, 3, 4)},
    {"id": 4, "title": "delta", "score": 4.5, "day": date(2024, 4, 5)},
    {"id": 5, "title": "epsilon", "score": 5.5, "day": date(2024, 5, 6)},
]


@pytest.fixture
def pq_path(tmp_path: Path) -> str:
    path = tmp_path / "data.parquet"
    table = pa.table(
        {
            "id": [r["id"] for r in ROWS],
            "title": [r["title"] for r in ROWS],
            "score": [r["score"] for r in ROWS],
            "day": [r["day"] for r in ROWS],
        }
    )
    pq.write_table(table, str(path), row_group_size=2)
    return str(path)


@pytest.fixture
def empty_path(tmp_path: Path) -> str:
    path = tmp_path / "empty.parquet"
    table = pa.table({"id": pa.array([], pa.int64()), "title": pa.array([], pa.string())})
    pq.write_table(table, str(path))
    return str(path)


def _block(monkeypatch: pytest.MonkeyPatch, *prefixes: str) -> None:
    """Make ``import <prefix>...`` raise ImportError."""
    real_import = builtins.__import__

    def fake(name: str, *args: Any, **kwargs: Any) -> Any:
        for p in prefixes:
            if name == p or name.startswith(p + "."):
                raise ImportError(f"blocked {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake)


def _expected_docs() -> list[dict[str, Any]]:
    return [{**r, "day": datetime.combine(r["day"], datetime.min.time())} for r in ROWS]


def _flat(batches: Iterator[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [d for b in batches for d in b]


# ---------------------------------------------------------------- helpers


def test_to_datetime() -> None:
    assert _to_datetime(date(2024, 1, 2)) == datetime(2024, 1, 2, 0, 0)
    now = datetime(2024, 1, 2, 3, 4)
    assert _to_datetime(now) is now
    assert _to_datetime("x") == "x"
    assert _to_datetime(None) is None


def test_name_metadata_health(pq_path: str, tmp_path: Path) -> None:
    src = ParquetSource(pq_path, incremental_field="day", id_field="id", engine="pyarrow")
    assert src.name == f"parquet:{pq_path}"
    assert src.metadata() == {
        "type": "parquet",
        "path": pq_path,
        "engine": "pyarrow",
        "incremental_field": "day",
        "id_field": "id",
    }
    assert src.health_check() is True
    assert ParquetSource(str(tmp_path / "nope.parquet")).health_check() is False
    assert ParquetSource(str(tmp_path)).health_check() is False  # a directory


# ---------------------------------------------------------------- reading


def test_iter_documents_converts_dates(pq_path: str) -> None:
    docs = list(ParquetSource(pq_path).iter_documents())
    assert docs == _expected_docs()


def test_stream_batches_sizes(pq_path: str) -> None:
    batches = list(ParquetSource(pq_path).stream_batches(batch_size=2))
    sizes = [len(b) for b in batches]
    assert sum(sizes) == 5
    assert max(sizes) <= 2
    assert _flat(iter(batches)) == _expected_docs()
    big = list(ParquetSource(pq_path).stream_batches())
    assert _flat(iter(big)) == _expected_docs()


def test_document_count(pq_path: str, empty_path: str) -> None:
    assert ParquetSource(pq_path).document_count() == 5
    assert ParquetSource(empty_path).document_count() == 0
    assert list(ParquetSource(empty_path).iter_documents()) == []
    assert list(ParquetSource(empty_path).stream_batches()) == []


def test_iter_changes_is_empty(pq_path: str) -> None:
    src = ParquetSource(pq_path, incremental_field="day")
    assert list(src.iter_changes(datetime(2000, 1, 1))) == []


def test_missing_file_errors(tmp_path: Path) -> None:
    src = ParquetSource(str(tmp_path / "nope.parquet"))
    for call in (
        lambda: list(src.iter_documents()),
        lambda: list(src.stream_batches()),
        src.discover_schema,
        src.document_count,
    ):
        with pytest.raises(DataSourceError, match="not found or not readable"):
            call()


# ---------------------------------------------------------------- schema


def test_discover_schema_pyarrow(pq_path: str) -> None:
    src = ParquetSource(pq_path)
    schema = src.discover_schema()
    assert sorted(schema.names()) == ["day", "id", "score", "title"]
    assert src._schema is schema


def test_discover_schema_without_pyarrow_uses_pandas(
    pq_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    schema = ParquetSource(pq_path, sample_size=2).discover_schema()
    assert sorted(schema.names()) == ["day", "id", "score", "title"]


# ---------------------------------------------------------------- _read_parquet


@pytest.mark.parametrize("engine", ["auto", "pyarrow"])
def test_read_parquet_with_pandas(pq_path: str, engine: str) -> None:
    src = ParquetSource(pq_path, sample_size=2, engine=engine)  # type: ignore[arg-type]
    assert len(src._read_parquet()) == 5
    sample = src._read_parquet(sample=True)
    assert list(sample["id"]) == [1, 2]


def test_read_parquet_polars_fallback(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    pl = pytest.importorskip("polars")
    _block(monkeypatch, "pandas")
    src = ParquetSource(pq_path, sample_size=3)
    full = src._read_parquet()
    assert isinstance(full, pl.DataFrame)
    assert full.height == 5
    assert src._read_parquet(sample=True).height == 3


def test_read_parquet_pyarrow_fallback(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # pyarrow's own to_pandas() needs pandas, so serve a fake frame from the table.
    import pyarrow.parquet as real_pq

    class Frame:
        def __init__(self, n: int) -> None:
            self.n = n

        def __len__(self) -> int:
            return self.n

    class FakeTable:
        def __init__(self, table: Any) -> None:
            self.table = table

        def slice(self, start: int, length: int) -> FakeTable:
            return FakeTable(self.table.slice(start, length))

        def to_pandas(self) -> Frame:
            return Frame(self.table.num_rows)

    monkeypatch.setattr(
        real_pq, "read_table", lambda path: FakeTable(real_pq.ParquetFile(path).read())
    )
    _block(monkeypatch, "pandas", "polars")
    src = ParquetSource(pq_path, sample_size=2)
    assert len(src._read_parquet()) == 5
    assert len(src._read_parquet(sample=True)) == 2


def test_read_parquet_no_engine(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, "pandas", "polars", "pyarrow")
    with pytest.raises(DataSourceError, match="No Parquet engine"):
        ParquetSource(pq_path)._read_parquet()
    with pytest.raises(DataSourceError, match="No Parquet engine"):
        ParquetSource(pq_path).document_count()


# ---------------------------------------------------------------- fallbacks without pyarrow


def test_iter_documents_without_pyarrow(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    docs = list(ParquetSource(pq_path).iter_documents())
    assert [d["id"] for d in docs] == [1, 2, 3, 4, 5]
    assert [d["title"] for d in docs] == [r["title"] for r in ROWS]
    assert all(isinstance(d["day"], datetime) for d in docs)


def test_stream_batches_without_pyarrow(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    batches = list(ParquetSource(pq_path).stream_batches(batch_size=2))
    assert [len(b) for b in batches] == [2, 2, 1]
    assert [d["id"] for b in batches for d in b] == [1, 2, 3, 4, 5]


def test_stream_batches_without_pyarrow_exact_multiple(
    pq_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    batches = list(ParquetSource(pq_path).stream_batches(batch_size=5))
    assert [len(b) for b in batches] == [5]


def test_document_count_without_pyarrow(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    assert ParquetSource(pq_path).document_count() == 5


# ---------------------------------------------------------------- compile_mapper


def test_compile_mapper_pyarrow(pq_path: str) -> None:
    src = ParquetSource(pq_path)
    mapper = src.compile_mapper()
    assert src.compile_mapper() is mapper  # cached
    row = {
        "id": [1, 2],
        "title": ["a", "b"],
        "score": [1.0, 2.0],
        "day": [date(2024, 1, 1), None],
    }
    out = mapper(row, 2)
    assert out[0] == {"id": 1, "title": "a", "score": 1.0, "day": datetime(2024, 1, 1)}
    assert out[1]["day"] is None


def test_compile_mapper_without_pyarrow(pq_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, "pyarrow.parquet")
    mapper = ParquetSource(pq_path).compile_mapper()
    got = mapper((7, "x", 0.5, date(2024, 1, 1)))
    assert got == {"id": 7, "title": "x", "score": 0.5, "day": datetime(2024, 1, 1)}


def test_compile_mapper_on_empty_file(empty_path: str) -> None:
    # Regression: next(iter_batches()) raised StopIteration on a file with no rows.
    mapper = ParquetSource(empty_path).compile_mapper()
    assert mapper({"id": [4], "title": ["z"]}, 1) == [{"id": 4, "title": "z"}]
