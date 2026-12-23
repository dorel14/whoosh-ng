"""SearchApplication.open: search an index built earlier, without its source."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern import SearchApplication
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    {"id": "doc1", "title": "python search", "content": "python"},
    {"id": "doc2", "title": "java search", "content": "java"},
]


class _Source:
    name = "fake"

    def discover_schema(self) -> Schema:
        return Schema(id=ID(stored=True), title=TEXT(stored=True), content=TEXT(stored=True))

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter(DOCS)

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        yield list(DOCS)

    def health_check(self) -> bool:
        return True


class _Embedder:
    """python -> [1, 0], anything else -> [0, 1]."""

    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0] if "python" in text else [0.0, 1.0]


@pytest.fixture
def built(tmp_path: Path) -> Path:
    app = SearchApplication(
        source=_Source(),
        storage=FileStorage(str(tmp_path)),
        vector_provider=NumpyProvider(),
        embedding_provider=_Embedder(),
    )
    app.build()
    app.close()
    return tmp_path


def test_open_searches_without_a_source(built: Path) -> None:
    app = SearchApplication(storage=FileStorage(str(built))).open()
    try:
        assert app.index.doc_count() == 2
        assert [hit["id"] for hit in app.search("java")] == ["doc2"]
    finally:
        app.close()


def test_open_fills_the_vector_provider_for_hybrid_search(built: Path) -> None:
    app = SearchApplication(
        storage=FileStorage(str(built)),
        vector_provider=NumpyProvider(),
        embedding_provider=_Embedder(),
    ).open()
    try:
        results = app.hybrid_search("search python", method="rrf", limit=2)
        assert results[0].doc_id == "doc1"
        assert results[0].vector_score == pytest.approx(1.0)
    finally:
        app.close()


def test_open_twice_reopens_the_index(built: Path) -> None:
    app = SearchApplication(storage=FileStorage(str(built))).open()
    try:
        first = app.index
        assert app.open().index is not first
        assert app.search("python")[0]["id"] == "doc1"
    finally:
        app.close()


def test_open_without_index_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no index"):
        SearchApplication(storage=FileStorage(str(tmp_path))).open()


def test_open_without_file_storage_raises() -> None:
    with pytest.raises(ValueError, match="FileStorageProvider"):
        SearchApplication().open()


def test_failed_reopen_keeps_the_current_index(
    built: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import whoosh.index

    app = SearchApplication(storage=FileStorage(str(built))).open()
    try:
        assert app.search("java")[0]["id"] == "doc2"
        current, searcher = app.index, app._current_searcher()

        def broken(*_args: Any, **_kwargs: Any) -> Any:
            raise OSError("unreadable index")

        # exists_in itself calls open_dir: keep it true to reach the real open.
        monkeypatch.setattr(whoosh.index, "exists_in", lambda *_a, **_k: True)
        monkeypatch.setattr(whoosh.index, "open_dir", broken)
        with pytest.raises(OSError, match="unreadable"):
            app.open()
        assert app.index is current
        assert app._current_searcher() is searcher  # not closed and reopened
        assert app.search("java")[0]["id"] == "doc2"
    finally:
        app.close()
