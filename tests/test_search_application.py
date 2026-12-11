"""Tests for SearchApplication."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh.fields import TEXT, Schema
from whoosh_modern import SearchApplication
from whoosh_modern.storage import FileStorage


class _FakeDataSource:
    def __init__(self, documents: list[dict[str, Any]]) -> None:
        self._documents = documents
        self._schema = Schema(title=TEXT(stored=True), content=TEXT)

    @property
    def name(self) -> str:
        return "fake"

    def discover_schema(self) -> Schema:
        return self._schema

    def iter_documents(self) -> Any:
        return iter(self._documents)

    def stream_batches(self, batch_size: int = 1000) -> Any:
        yield self._documents

    def health_check(self) -> bool:
        return True


class TestSearchApplication:
    def test_build_creates_index(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        app = SearchApplication(source=source, storage=storage)
        app.build()

        assert app.index is not None
        assert app.index.doc_count() == 1

    def test_search_returns_results(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        app = SearchApplication(source=source, storage=storage)
        app.build()

        results = app.search("title:hello")
        assert len(results) == 1

    def test_build_without_source_raises(self) -> None:
        app = SearchApplication()
        with pytest.raises(ValueError, match="A source is required"):
            app.build()

    def test_index_before_build_raises(self) -> None:
        app = SearchApplication()
        with pytest.raises(RuntimeError, match="Call build"):
            _ = app.index


class TestSearchApplicationEmbedding:
    def test_build_adds_vector_field_from_middleware(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)

        from unittest.mock import MagicMock

        from whoosh_modern.fields import VECTOR
        from whoosh_modern.middleware.embedding import EmbeddingMiddleware
        from whoosh_modern.views.search import SearchView

        provider = MagicMock()
        provider.embed.return_value = [0.1, 0.2, 0.3]

        view = SearchView(
            name="test",
            source=source,
            middleware=[
                EmbeddingMiddleware(
                    embedding_provider=provider,
                    source_field="content",
                    target_field="embedding",
                    batch_size=1,
                ),
            ],
        )
        index = view.build(str(tmp_path / "index"))
        assert "embedding" in index.schema
        assert isinstance(index.schema["embedding"], VECTOR)
        assert index.schema["embedding"].stored is True

    def test_build_indexes_embedding_vector(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)

        from unittest.mock import MagicMock

        from whoosh_modern.middleware.embedding import EmbeddingMiddleware
        from whoosh_modern.views.search import SearchView

        provider = MagicMock()
        provider.embed.return_value = [0.1, 0.2, 0.3]

        view = SearchView(
            name="test",
            source=source,
            middleware=[
                EmbeddingMiddleware(
                    embedding_provider=provider,
                    source_field="content",
                    target_field="embedding",
                    batch_size=1,
                ),
            ],
        )
        index = view.build(str(tmp_path / "index"))
        with index.searcher() as searcher:
            results = list(searcher.all_stored_fields())
            assert len(results) == 1
            assert results[0]["embedding"] == [0.1, 0.2, 0.3]

    def test_build_supports_multiple_vector_fields(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)

        from unittest.mock import MagicMock

        from whoosh_modern.fields import VECTOR
        from whoosh_modern.middleware.embedding import EmbeddingMiddleware
        from whoosh_modern.views.search import SearchView

        provider = MagicMock()
        provider.embed.side_effect = [[2.0], [5.0]]

        view = SearchView(
            name="test",
            source=source,
            middleware=[
                EmbeddingMiddleware(
                    embedding_provider=provider,
                    batch_size=1,
                    embedding_fields=[
                        {"source_field": "title", "target_field": "title_vector"},
                        {"source_field": "content", "target_field": "body_vector"},
                    ],
                ),
            ],
        )
        index = view.build(str(tmp_path / "index"))
        assert "title_vector" in index.schema
        assert "body_vector" in index.schema
        assert isinstance(index.schema["title_vector"], VECTOR)
        assert isinstance(index.schema["body_vector"], VECTOR)
        with index.searcher() as searcher:
            results = list(searcher.all_stored_fields())
            assert len(results) == 1
            assert results[0]["title_vector"] == [2.0]
            assert results[0]["body_vector"] == [5.0]

    def test_build_uses_config_embedding_defaults(self, tmp_path: Any) -> None:
        """SearchApplication.build() should resolve source/target fields from
        the ``config`` passed to the constructor when ``embedding_fields`` is
        not explicitly provided.
        """
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)

        from unittest.mock import MagicMock

        from whoosh_modern.config.models import EmbeddingConfig, WhooshNGConfig

        provider = MagicMock()
        provider.embed.return_value = [0.1, 0.2, 0.3]

        config = WhooshNGConfig(
            embedding=EmbeddingConfig(
                provider="onnx",
                source_field="content",
                target_field="content_vector",
            )
        )

        app = SearchApplication(
            source=source,
            storage=FileStorage(str(tmp_path)),
            embedding_provider=provider,
            config=config,
        )
        app.build()

        with app.index.searcher() as searcher:
            results = list(searcher.all_stored_fields())
            assert len(results) == 1
            assert results[0]["content_vector"] == [0.1, 0.2, 0.3]


class TestSearchApplicationSearcherConfig:
    def test_search_with_searcher_dict(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        app = SearchApplication(
            source=source,
            storage=storage,
            searcher={"weighting": "BM25F"},
        )
        app.build()

        results = app.search("title:hello")
        assert len(results) == 1

    def test_search_with_searcher_config(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        from whoosh_modern.config.models import SearcherConfig

        app = SearchApplication(
            source=source,
            storage=storage,
            searcher=SearcherConfig(weighting="BM25F"),
        )
        app.build()

        results = app.search("title:hello")
        assert len(results) == 1

    def test_search_without_searcher_config(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        app = SearchApplication(source=source, storage=storage)
        app.build()

        results = app.search("title:hello")
        assert len(results) == 1

    def test_search_with_config_object(self, tmp_path: Any) -> None:
        documents = [{"title": "hello", "content": "world"}]
        source = _FakeDataSource(documents)
        storage = FileStorage(str(tmp_path))

        from whoosh_modern.config.models import (
            SearchConfig,
            SearcherConfig,
            WhooshNGConfig,
        )

        config = WhooshNGConfig(
            search=SearchConfig(
                searcher=SearcherConfig(weighting="BM25F"),
            ),
        )

        app = SearchApplication(
            source=source,
            storage=storage,
            config=config,
        )
        app.build()

        results = app.search("title:hello")
        assert len(results) == 1


def test_application_closes_embedding_provider() -> None:
    """close() and the context manager close the embedding provider."""
    from unittest.mock import MagicMock

    provider = MagicMock()
    with SearchApplication(embedding_provider=provider) as app:
        assert app is not None
    provider.close.assert_called_once_with()
    app.close()
    assert provider.close.call_count == 2


class TestSearchResultsLifetime:
    """Results returned by search() must stay readable (regression)."""

    def _app(self, tmp_path: Any, n: int = 50) -> SearchApplication:
        documents = [{"title": f"hello {i}", "content": "world"} for i in range(n)]
        app = SearchApplication(
            source=_FakeDataSource(documents), storage=FileStorage(str(tmp_path))
        )
        return app.build()

    def test_results_readable_after_search(self, tmp_path: Any) -> None:
        app = self._app(tmp_path)
        results = app.search("title:hello", limit=5, terms=True)
        assert len(results) == 50  # counts beyond the top 5: reads the index
        assert [hit["title"] for hit in results] == [f"hello {i}" for i in range(5)]
        assert "hello" in results[0].highlights("title")
        app.close()

    def test_search_reuses_searcher_until_index_changes(self, tmp_path: Any) -> None:
        app = self._app(tmp_path, n=3)
        first = app._current_searcher()  # pyright: ignore[reportPrivateUsage]
        assert app._current_searcher() is first  # pyright: ignore[reportPrivateUsage]
        with app.index.writer() as w:
            w.add_document(title="hello new", content="world")
        assert len(app.search("title:new")) == 1
        assert app._current_searcher() is not first  # pyright: ignore[reportPrivateUsage]
        app.close()

    def test_close_closes_searcher(self, tmp_path: Any) -> None:
        app = self._app(tmp_path, n=3)
        app.search("title:hello")
        searcher = app._current_searcher()  # pyright: ignore[reportPrivateUsage]
        app.close()
        assert searcher.is_closed
        assert len(app.search("title:hello")) == 3  # reopens on demand
        app.close()


def test_search_from_many_threads_matches_sequential(tmp_path: Any) -> None:
    import threading

    words = [f"w{i}" for i in range(40)]
    documents = [
        {"title": " ".join(words[(i * k) % 40] for k in range(1, 9)), "content": "x"}
        for i in range(600)
    ]
    app = SearchApplication(source=_FakeDataSource(documents), storage=FileStorage(str(tmp_path)))
    app.build()
    rng = __import__("random").Random(5)
    for _ in range(3):  # several segments, many postings blocks
        with app.index.writer() as w:
            w.merge = False
            for _ in range(2000):
                w.add_document(title=" ".join(rng.choices(words, k=30)), content="x")
    queries = [f"title:{words[i]} OR title:{words[(i * 7) % 40]}" for i in range(40)]
    expected = [[h.docnum for h in app.search(q, limit=20)] for q in queries]
    failures: list[str] = []

    def worker(start: int) -> None:
        for _ in range(5):
            for i in range(start, len(queries), 8):
                try:
                    got = [h.docnum for h in app.search(queries[i], limit=20)]
                    if got != expected[i]:
                        failures.append(f"wrong {i}")
                except Exception as exc:  # noqa: BLE001 - collect, assert below
                    failures.append(type(exc).__name__)

    threads = [threading.Thread(target=worker, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    app.close()
    assert failures == []
