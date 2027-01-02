import pytest

from whoosh.middleware import (
    MiddlewareChain,
    MiddlewareContext,
    MiddlewareSearcher,
    MiddlewareWriter,
)
from whoosh.middleware.base import (
    CompressionMiddleware,
    EncryptionMiddleware,
    MetricsMiddleware,
    Middleware,
)
from whoosh.middleware.exceptions import StopOperation


class MockWriter:
    """Mock writer for testing MiddlewareWriter."""

    def __init__(self):
        self.documents = []
        self.committed = False

    def add_document(self, **fields) -> None:
        self.documents.append(dict(fields))

    def update_document(self, **fields) -> None:
        self.documents.append(dict(fields))

    def delete_document(self, docnum=None, term=None, **kwargs) -> None:
        pass

    def commit(self) -> None:
        self.committed = True

    def cancel(self) -> None:
        self.documents.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        pass


class MockSearcher:
    """Mock searcher for testing MiddlewareSearcher."""

    def __init__(self):
        self.queries = []

    def search(self, query, **kwargs) -> list:
        self.queries.append(str(query))
        return [0]

    def search_page(self, query, pagenum, **kwargs) -> list:
        self.queries.append(str(query))
        return [0]

    def search_with_collector(self, query, collector) -> list:
        self.queries.append(str(query))
        return [0]

    def close(self) -> None:
        pass


class TestMiddlewareWriter:
    def test_add_document_calls_middleware(self):
        mock = MockWriter()
        chain = MiddlewareChain([MetricsMiddleware()])
        wrapper = MiddlewareWriter(mock, chain)
        wrapper.add_document(title="test")
        assert len(mock.documents) == 1
        assert mock.documents[0]["title"] == "test"


class TestMiddlewareSearcher:
    def test_search_calls_middleware(self):
        mock = MockSearcher()
        chain = MiddlewareChain([MetricsMiddleware()])
        wrapper = MiddlewareSearcher(mock, chain)
        _result = wrapper.search("test query")
        assert len(mock.queries) == 1
        assert mock.queries[0] == "test query"


class TestMiddlewareContext:
    def test_context_initialization(self):
        ctx = MiddlewareContext("index")
        assert ctx.operation == "index"
        assert ctx.document is None
        assert ctx.query == ""
        assert ctx.labels == {}
        assert ctx.metadata == {}

    def test_context_copy(self):
        ctx = MiddlewareContext("search")
        ctx.index = "test_index"
        ctx.query = "test query"
        ctx.labels["key"] = "value"
        copy = ctx.copy()
        assert copy.operation == "search"
        assert copy.index == "test_index"
        assert copy.query == "test query"
        assert copy.labels == {"key": "value"}


class TestMiddlewareBase:
    def test_middleware_context_passing(self):
        middleware = Middleware()
        ctx = MiddlewareContext("index")
        result = middleware.before_index(ctx)
        assert result is ctx

    def test_middleware_before_index_returns_context(self):
        ctx = MiddlewareContext("index")
        ctx.document = {"title": "test"}
        middleware = Middleware()
        result = middleware.before_index(ctx)
        assert result.document == {"title": "test"}


class TestCompressionMiddleware:
    def test_marks_document_for_compression(self):
        middleware = CompressionMiddleware()
        ctx = MiddlewareContext("index")
        ctx.document = {"title": "test"}
        result = middleware.before_index(ctx)
        assert result is not None
        doc = result.document
        assert doc is not None
        assert doc.get("_compressed") is True


class TestEncryptionMiddleware:
    def test_marks_documents_and_says_that_it_encrypts_nothing(self):
        with pytest.warns(DeprecationWarning, match="encrypts nothing"):
            middleware = EncryptionMiddleware()
        ctx = MiddlewareContext("index")
        ctx.document = {"title": "secret"}
        result = middleware.before_index(ctx)
        assert result is not None
        doc = result.document
        assert doc is not None
        assert doc.get("_encrypted") is True


class TestMetricsMiddleware:
    def test_counts_indexed_documents(self):
        middleware = MetricsMiddleware()
        ctx = MiddlewareContext("index")
        middleware.after_index(ctx)
        middleware.after_index(ctx)
        assert middleware.get_metrics()["documents_indexed"] == 2

    def test_counts_searches(self):
        middleware = MetricsMiddleware()
        ctx = MiddlewareContext("search")
        ctx.results = []
        middleware.after_search(ctx)
        middleware.after_search(ctx)
        assert middleware.get_metrics()["searches_executed"] == 2


class TestMiddlewareChain:
    def test_empty_chain_passes_context_through(self):
        chain = MiddlewareChain()
        ctx = MiddlewareContext("index")
        ctx.document = {"test": "data"}
        before = chain.run_before("before_index", ctx)
        after = chain.run_after("after_index", before)
        assert before is after

    def test_chain_executes_middleware_in_order(self):
        class BeforeMiddleware(Middleware):
            def before_index(self, context):
                context.labels["order"] = context.labels.get("order", []) + ["before"]
                return context

        class AfterMiddleware(Middleware):
            def after_index(self, context):
                context.labels["order"] = context.labels.get("order", []) + ["after"]
                return context

        chain = MiddlewareChain([BeforeMiddleware(), AfterMiddleware()])
        ctx = MiddlewareContext("index")
        ctx = chain.run_before("before_index", ctx)
        ctx = chain.run_after("after_index", ctx)
        assert ctx.labels["order"] == ["before", "after"]

    def test_stop_operation_can_be_raised(self):
        class StoppingMiddleware(Middleware):
            def before_index(self, context):
                raise StopOperation("blocked")

        chain = MiddlewareChain([StoppingMiddleware()])
        ctx = MiddlewareContext("index")
        with pytest.raises(StopOperation):
            chain.run_before("before_index", ctx)


class _Boom(Middleware):
    def before_search(self, context):
        raise ValueError("hook failed")


class _Mark(Middleware):
    def before_search(self, context):
        context.metadata["seen"] = True
        return context


class TestChainErrors:
    def test_hook_error_propagates_by_default(self):
        with pytest.raises(ValueError, match="hook failed"):
            MiddlewareChain([_Boom(), _Mark()]).run_before(
                "before_search", MiddlewareContext("search")
            )

    def test_fail_open_skips_failing_hook(self, caplog):
        ctx = MiddlewareChain([_Boom(), _Mark()]).run_before(
            "before_search", MiddlewareContext("search"), fail_open=True
        )
        assert ctx.metadata["seen"] is True
        assert "fail_open" in caplog.text

    def test_stop_operation_is_never_swallowed(self):
        class _Stop(Middleware):
            def before_search(self, context):
                raise StopOperation("stop")

        with pytest.raises(StopOperation):
            MiddlewareChain([_Stop()]).run_before(
                "before_search", MiddlewareContext("search"), fail_open=True
            )

    def test_search_error_is_not_masked(self):
        class _Failing:
            def search(self, *args, **kwargs):
                raise KeyError("real cause")

        ms = MiddlewareSearcher(_Failing(), MiddlewareChain([Middleware()]))
        with pytest.raises(KeyError, match="real cause"):
            ms.search("q")


class TestContextDataclass:
    def test_copy_isolates_dicts(self):
        ctx = MiddlewareContext("search", query="q")
        ctx.metadata["a"] = 1
        clone = ctx.copy()
        clone.metadata["a"] = 2
        assert ctx.metadata["a"] == 1
        assert clone.query == "q"

    def test_identity_equality_and_hashable(self):
        a, b = MiddlewareContext("x"), MiddlewareContext("x")
        assert a != b
        assert len({a, b}) == 2
