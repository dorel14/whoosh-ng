"""Middleware integration tests for embeddings.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

from unittest.mock import MagicMock

from whoosh.middleware.context import MiddlewareContext
from whoosh_modern.middleware.embedding import EmbeddingMiddleware


def test_embedding_middleware_no_provider() -> None:
    """Test middleware is a no-op when no provider is configured."""
    middleware = EmbeddingMiddleware(embedding_provider=None)
    context = MiddlewareContext("index")
    context.document = {"content": "hello"}
    result = middleware.before_index(context)
    assert result.document == {"content": "hello"}


def test_embedding_middleware_enriches_document() -> None:
    """Test middleware enriches document with embedding."""
    provider = MagicMock()
    provider.embed.return_value = [0.1, 0.2, 0.3]
    middleware = EmbeddingMiddleware(
        embedding_provider=provider,
        source_field="content",
        target_field="embedding",
        batch_size=1,
    )
    context = MiddlewareContext("index")
    context.document = {"content": "hello world"}
    result = middleware.before_index(context)
    assert result.document is not None
    assert result.document["embedding"] == [0.1, 0.2, 0.3]
    provider.embed.assert_called_once_with("hello world")


def test_embedding_middleware_skips_non_string() -> None:
    """Test middleware skips embedding when field is not a string."""
    provider = MagicMock()
    middleware = EmbeddingMiddleware(
        embedding_provider=provider,
        source_field="content",
        target_field="embedding",
        batch_size=1,
    )
    context = MiddlewareContext("index")
    context.document = {"content": 123}
    result = middleware.before_index(context)
    assert result.document is not None
    assert "embedding" not in result.document
    provider.embed.assert_not_called()


def test_embedding_middleware_handles_error() -> None:
    """Test middleware handles provider errors gracefully."""
    provider = MagicMock()
    provider.embed.side_effect = RuntimeError("boom")
    middleware = EmbeddingMiddleware(
        embedding_provider=provider,
        source_field="content",
        target_field="embedding",
        batch_size=1,
    )
    context = MiddlewareContext("index")
    context.document = {"content": "hello"}
    result = middleware.before_index(context)
    assert result.document == {"content": "hello"}


def test_embedding_middleware_multi_field() -> None:
    """Test middleware enriches multiple fields with embeddings."""
    provider = MagicMock()
    provider.embed.side_effect = lambda text: [float(len(text))]
    middleware = EmbeddingMiddleware(
        embedding_provider=provider,
        batch_size=1,
        embedding_fields=[
            {"source_field": "title", "target_field": "title_vector"},
            {"source_field": "body", "target_field": "body_vector"},
        ],
    )
    context = MiddlewareContext("index")
    context.document = {"title": "Hi", "body": "World"}
    result = middleware.before_index(context)
    assert result.document is not None
    assert result.document["title_vector"] == [2.0]
    assert result.document["body_vector"] == [5.0]
    assert provider.embed.call_count == 2


def test_embedding_middleware_multi_field_skips_missing() -> None:
    """Test middleware skips missing source fields in multi-field mode."""
    provider = MagicMock()
    middleware = EmbeddingMiddleware(
        embedding_provider=provider,
        batch_size=1,
        embedding_fields=[
            {"source_field": "title", "target_field": "title_vector"},
            {"source_field": "body", "target_field": "body_vector"},
        ],
    )
    context = MiddlewareContext("index")
    context.document = {"title": "Hi"}
    result = middleware.before_index(context)
    assert result.document is not None
    assert result.document["title_vector"] is not None
    assert "body_vector" not in result.document
    provider.embed.assert_called_once_with("Hi")


def _provider():
    from unittest.mock import MagicMock

    provider = MagicMock()
    provider.embed_batch = MagicMock(side_effect=lambda texts: [[float(len(t))] for t in texts])
    return provider


def test_partial_batch_embedded_on_commit_search_view(tmp_path):
    """The final partial batch is embedded and indexed when the view commits."""
    from whoosh.fields import ID, STORED, TEXT, Schema
    from whoosh.index import create_in
    from whoosh_modern.views.search import SearchView

    mw = EmbeddingMiddleware(embedding_provider=_provider(), batch_size=3)
    view = SearchView.__new__(SearchView)
    view.middleware = [mw]
    schema = Schema(id=ID(stored=True), content=TEXT(stored=True), embedding=STORED)
    ix = create_in(str(tmp_path), schema)
    with view._middleware_writer(ix.writer()) as writer:
        for i in range(5):
            writer.add_document(
                **view._coerce_doc({"id": str(i), "content": "x" * (i + 1)}, schema)
            )
    with ix.searcher() as s:
        assert s.doc_count() == 5
        assert all(d.get("embedding") for d in s.documents())


def test_partial_batch_embedded_on_commit_middleware_writer():
    from unittest.mock import MagicMock

    from whoosh.middleware.chain import MiddlewareChain
    from whoosh.middleware.wrappers import MiddlewareWriter

    mw = EmbeddingMiddleware(embedding_provider=_provider(), batch_size=3)
    inner = MagicMock()
    writer = MiddlewareWriter(inner, MiddlewareChain([mw]))
    for i in range(4):
        writer.add_document(content="x" * (i + 1))
    assert inner.add_document.call_count == 3
    writer.commit()
    assert inner.add_document.call_count == 4
    assert all("embedding" in c.kwargs for c in inner.add_document.call_args_list)


def _buffering_writer(batch_size: int = 3):
    """Return ``(middleware, inner mock writer, MiddlewareWriter)``."""
    from unittest.mock import MagicMock

    from whoosh.middleware.chain import MiddlewareChain
    from whoosh.middleware.wrappers import MiddlewareWriter

    mw = EmbeddingMiddleware(embedding_provider=_provider(), batch_size=batch_size)
    inner = MagicMock()
    return mw, inner, MiddlewareWriter(inner, MiddlewareChain([mw]))


def test_deferred_update_is_written_as_update():
    """A deferred update_document must not be flushed as add_document."""
    _, inner, writer = _buffering_writer()
    writer.add_document(id="1", content="a")
    writer.update_document(id="2", content="b")
    writer.commit()
    assert [c.kwargs["id"] for c in inner.add_document.call_args_list] == ["1"]
    assert [c.kwargs["id"] for c in inner.update_document.call_args_list] == ["2"]


def test_full_batch_keeps_each_document_mode():
    """When a batch fills, each released document keeps its own operation."""
    _, inner, writer = _buffering_writer(batch_size=2)
    writer.update_document(id="1", content="a")
    writer.add_document(id="2", content="b")
    assert [c.kwargs["id"] for c in inner.update_document.call_args_list] == ["1"]
    assert [c.kwargs["id"] for c in inner.add_document.call_args_list] == ["2"]


def test_context_manager_writes_deferred_documents():
    """Leaving a ``with`` block commits through the middleware flush."""
    _, inner, writer = _buffering_writer()
    with writer as w:
        w.add_document(content="a")
    assert inner.add_document.call_count == 1
    assert "embedding" in inner.add_document.call_args.kwargs
    inner.__exit__.assert_called_once_with(None, None, None)


def test_context_manager_cancels_and_discards_on_error():
    """An exception inside ``with`` cancels and drops held documents."""
    import pytest

    mw, inner, writer = _buffering_writer()

    def index_then_fail() -> None:
        with writer as w:
            w.add_document(content="a")
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        index_then_fail()
    assert inner.__exit__.call_args.args[0] is RuntimeError
    inner.add_document.assert_not_called()
    assert mw.drain_ready() == []
    mw.flush()
    assert mw.drain_ready() == []


def test_on_commit_drops_and_reports_leftovers(caplog):
    """Documents still held after commit are reported and dropped."""
    mw = EmbeddingMiddleware(embedding_provider=_provider(), batch_size=3)
    ctx = MiddlewareContext("index")
    ctx.document = {"content": "a"}
    mw.before_index(ctx)
    with caplog.at_level("ERROR"):
        mw.on_commit(MiddlewareContext("commit"))
    assert "still held" in caplog.text
    mw.flush()
    assert mw.drain_ready() == []


def test_deferred_update_does_not_duplicate_in_real_index():
    """End to end: updating a document through a batching writer keeps one copy."""
    from whoosh.fields import ID, STORED, TEXT, Schema
    from whoosh.filedb.filestore import RamStorage
    from whoosh.middleware.chain import MiddlewareChain
    from whoosh.middleware.wrappers import MiddlewareWriter

    ix = RamStorage().create_index(
        Schema(id=ID(unique=True, stored=True), content=TEXT, content_vec=STORED)
    )
    with ix.writer() as w:
        w.add_document(id="1", content="old")
    mw = EmbeddingMiddleware(
        embedding_provider=_provider(), batch_size=3, target_field="content_vec"
    )
    with MiddlewareWriter(ix.writer(), MiddlewareChain([mw])) as w:
        w.update_document(id="1", content="new")
    assert ix.doc_count() == 1
    with ix.searcher() as s:
        (stored,) = list(s.documents())
    assert stored["content_vec"] == [3.0]


def test_untracked_released_document_is_reported(caplog):
    """A document the writer did not defer is written as add, with a warning."""
    from unittest.mock import MagicMock

    from whoosh.middleware.base import Middleware
    from whoosh.middleware.chain import MiddlewareChain
    from whoosh.middleware.wrappers import MiddlewareWriter

    class _Stray(Middleware):
        def drain_ready(self):
            return [{"id": "x"}]

    inner = MagicMock()
    writer = MiddlewareWriter(inner, MiddlewareChain([_Stray()]))
    with caplog.at_level("WARNING"):
        writer.add_document(id="1")
    assert "did not defer" in caplog.text
    assert [c.kwargs["id"] for c in inner.add_document.call_args_list] == ["1", "x"]


def test_context_manager_closes_buffered_writer():
    """The inner writer's own exit runs: a BufferedWriter is closed, not restarted."""
    from whoosh.fields import ID, STORED, Schema
    from whoosh.filedb.filestore import RamStorage
    from whoosh.middleware.chain import MiddlewareChain
    from whoosh.middleware.wrappers import MiddlewareWriter
    from whoosh.writing import BufferedWriter

    ix = RamStorage().create_index(Schema(id=ID(stored=True), content=STORED, embedding=STORED))
    mw = EmbeddingMiddleware(embedding_provider=_provider(), batch_size=3)
    inner = BufferedWriter(ix, period=60, limit=100)
    with MiddlewareWriter(inner, MiddlewareChain([mw])) as w:
        w.add_document(id="1", content="abc")
    assert inner.timer is None or inner.timer.finished.is_set()
    assert ix.doc_count() == 1
