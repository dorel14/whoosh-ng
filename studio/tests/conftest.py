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
