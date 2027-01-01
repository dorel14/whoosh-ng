"""A value that cannot be read costs the value, not the row, and is counted."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.csv_options import CSVOptions
from whoosh_modern.data_sources.errors import ConnectorConfigError
from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.data_sources.registry import ConnectorRegistry, get_registry
from whoosh_modern.datasets import Dataset, FieldMapping, FileDatasetStore, MappingSpec, SourceRef
from whoosh_modern.sync import FileJobStore, SyncCounters, SyncManager

CSV = "ref;name;price\nA;chaises;1,5\nB;table;abc\nC;lampe;2,5\n"


@pytest.fixture
def prices(tmp_path: Path) -> Path:
    path = tmp_path / "prices.csv"
    # The type comes from the first 1 row: "abc" is a surprise of the full read.
    path.write_text(CSV, encoding="utf-8")
    return path


def _options(**kwargs: Any) -> dict[str, Any]:
    settings = {"delimiter": ";", "decimal_separator": ",", "infer_types": True}
    return {**settings, "discovery_sample_size": 1, **kwargs}


def _manager(tmp_path: Path, dataset: Dataset) -> tuple[SyncManager, Any]:
    index = RamStorage().create_index(dataset.build_schema())
    manager = SyncManager(
        FileDatasetStore(tmp_path / "ds"),
        index,
        FileJobStore(tmp_path / "jobs"),
        FileCheckpointStore(tmp_path / "cp"),
        batch_size=2,
    )
    return manager, index


def _dataset(path: Path, **options: Any) -> Dataset:
    fields = (
        FieldMapping("ref", role="id", required=True, options={"unique": True}),
        FieldMapping("name", analyzer="fr"),
        FieldMapping("price", role="numeric", convert="float", options={"numtype": "float"}),
    )
    ref = SourceRef("csv", {"path": str(path), **_options(**options)})
    return Dataset("prices", ref, "ref", MappingSpec(fields))


def test_csv_keeps_or_rejects_the_row(prices: Path) -> None:
    def rows(**kwargs: Any) -> list[Any]:
        options = CSVOptions.from_mapping(_options(**kwargs))
        source = FastCSVSource(str(prices), delimiter=";", options=options)
        return [(row["ref"], row["price"]) for row in source.iter_documents()]

    assert rows() == [("A", 1.5), ("C", 2.5)]
    assert rows(on_bad_value="keep") == [("A", 1.5), ("B", "abc"), ("C", 2.5)]
    with pytest.raises(ConnectorConfigError, match="on_bad_value"):
        CSVOptions(on_bad_value="drop")  # type: ignore[arg-type]


def test_sync_counts_the_value_and_reports_progress(tmp_path: Path, prices: Path) -> None:
    dataset = _dataset(prices, on_bad_value="keep")
    manager, index = _manager(tmp_path, dataset)
    seen: list[int] = []
    run = manager.run(dataset, "full", progress=lambda counters: seen.append(counters.read))
    assert (run.status.value, run.counters.created, run.counters.unreadable) == ("succeeded", 3, 1)
    assert "price" in run.error_samples[0]
    assert seen == [2]
    assert manager.history("prices")[0].counters == run.counters  # saved and read back
    with index.searcher() as searcher:
        assert "price" not in searcher.document(ref="B")
        from whoosh.qparser import QueryParser

        # The analyzer of the language: stem and accents.
        query = QueryParser("name", index.schema).parse("chaise")
        assert [hit["ref"] for hit in searcher.search(query)] == ["A"]
    assert SyncCounters.from_dict({"read": 3}) == SyncCounters(read=3)


def test_open_source_reads_without_a_dataset(tmp_path: Path, prices: Path) -> None:
    dataset = _dataset(prices)
    manager, _ = _manager(tmp_path, dataset)
    assert next(iter(manager.open_source(dataset.source_ref).iter_documents()))["ref"] == "A"


@pytest.mark.parametrize(
    ("name", "connector"),
    [
        ("a.CSV", "csv"),
        ("dir/a.tsv", "tsv"),
        ("a.jsonl", "json"),
        ("a.parquet", "parquet"),
        ("a.exe", None),
    ],
)
def test_connector_of_a_file(name: str, connector: str | None) -> None:
    info = get_registry().for_file(name)
    assert (info.id if info else None) == connector
    assert ConnectorRegistry(entry_points=False).get("csv").to_dict()["suffixes"] == [
        ".csv",
        ".txt",
    ]


def test_type_tolerance(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    rows = [f"{n},{n}.5,x{n}" for n in range(9)] + ["n/a,7,x"]
    path.write_text("a,b,c\n" + "\n".join(rows), encoding="utf-8")

    def types(**kwargs: Any) -> dict[str, str]:
        options = CSVOptions(infer_types=True, discovery_sample_size=100, **kwargs)
        return FastCSVSource(str(path), options=options).column_types()

    assert types() == {"a": "str", "b": "float", "c": "str"}
    # "b" stays float: one whole number among decimals does not make it an int.
    assert types(type_tolerance=0.1) == {"a": "int", "b": "float", "c": "str"}
    assert types(type_tolerance=0.05)["a"] == "str"
    with pytest.raises(ConnectorConfigError, match="type_tolerance"):
        CSVOptions(type_tolerance=1.0)


def test_names_a_schema_refuses_can_be_analyzed() -> None:
    from whoosh_modern.discovery import analyze

    report = analyze([{"_id": "a", "full name": "Ada"}, {"_id": "b", "full name": "Alan"}])
    assert [field.name for field in report.fields] == ["_id", "full name"]
