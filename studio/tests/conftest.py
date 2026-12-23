"""Shared fixtures: small on-disk indexes."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in


def make_index(path: Path, docs: int) -> Path:
    """Create an index of ``docs`` documents at ``path``."""
    path.mkdir(parents=True)
    ix = create_in(path, Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True)))
    with ix.writer() as writer:
        for i in range(docs):
            writer.add_document(id=str(i), title=f"document {i}")
    ix.close()
    return path


@pytest.fixture
def indexes_dir(tmp_path: Path) -> Path:
    """A directory holding two indexes, ``books`` (3 docs) and ``news`` (1200 docs)."""
    make_index(tmp_path / "books", 3)
    make_index(tmp_path / "news", 1200)
    return tmp_path


@pytest.fixture
def datasets_dir(tmp_path: Path) -> Path:
    """A FileDatasetStore with ``books`` (valid) and ``broken`` (no id mapping)."""
    from whoosh_modern.datasets import (
        Dataset,
        FieldMapping,
        FileDatasetStore,
        MappingSpec,
        SourceRef,
    )

    store = FileDatasetStore(tmp_path / "datasets")
    store.save(
        Dataset(
            name="books",
            source_ref=SourceRef("csv", {"path": "books.csv", "password": "env:BOOKS_PW"}),
            id_field="id",
            mapping=MappingSpec(
                fields=(FieldMapping(source="id", role="id"), FieldMapping(source="title"))
            ),
        )
    )
    store.save(
        Dataset(
            name="broken",
            source_ref=SourceRef("csv"),
            id_field="id",
            mapping=MappingSpec(fields=(FieldMapping(source="title"),)),
        )
    )
    return tmp_path / "datasets"
