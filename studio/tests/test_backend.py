"""LocalBackend over SearchHub."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh.index import open_dir
from whoosh_modern.datasets import FileDatasetStore
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import IndexSummary, LocalBackend, UnknownDatasetError, UnknownIndexError


def test_from_parent_directory_discovers_every_index(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    assert backend.indexes() == [
        IndexSummary("books", 3, ("id", "title")),
        IndexSummary("news", 1200, ("id", "title")),
    ]
    backend.close()


def test_from_index_directory_uses_its_name(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir / "books"])
    assert [s.name for s in backend.indexes()] == ["books"]


def test_application_targets_are_read_through_their_index(indexes_dir: Path) -> None:
    class App:  # stands for a SearchApplication: exposes the built index
        index = open_dir(indexes_dir / "news")

    hub = SearchHub()
    hub.register("app", App())
    assert LocalBackend(hub).indexes()[0].doc_count == 1200


def test_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        LocalBackend.from_paths([tmp_path / "nope"])


def test_schema_stats_and_browse_by_name(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    assert [f.name for f in backend.schema("books")] == ["id", "title"]
    assert backend.stats("books").doc_count == 3
    page = backend.browse("news", offset=10, limit=5)
    assert (page.total, len(page.documents)) == (1200, 5)


def test_unknown_index_raises_unknown_index_error(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    with pytest.raises(UnknownIndexError):
        backend.schema("nope")


def test_datasets_listed_and_validated(indexes_dir: Path, datasets_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir], datasets_dir)
    assert [d.name for d in backend.datasets()] == ["books", "broken"]
    assert backend.dataset_issues("books") == []
    assert [i.code for i in backend.dataset_issues("broken")] == ["id_not_in_mapping"]


@pytest.mark.parametrize("name", ["nope", "../etc", "Bad Name"])
def test_unknown_or_invalid_dataset_name(datasets_dir: Path, name: str) -> None:
    backend = LocalBackend(SearchHub(), FileDatasetStore(datasets_dir))
    with pytest.raises(UnknownDatasetError):
        backend.dataset(name)


def test_no_dataset_store_means_no_dataset() -> None:
    backend = LocalBackend(SearchHub())
    assert backend.datasets() == []
    with pytest.raises(UnknownDatasetError):
        backend.dataset("books")
