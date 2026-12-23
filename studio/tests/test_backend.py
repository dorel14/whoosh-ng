"""LocalBackend over SearchHub."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh.index import open_dir
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import IndexSummary, LocalBackend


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
