import pytest

from whoosh.middleware import (
    MiddlewareChain,
    MiddlewareContext,
    MiddlewareSearcher,
    MiddlewareWriter,
)
from whoosh.middleware.base import (
    CacheMiddleware,
    CompressionMiddleware,
    EncryptionMiddleware,
    MetricsMiddleware,
    Middleware,
)
from whoosh.middleware.exceptions import StopOperation

pytestmark = pytest.mark.filterwarnings("ignore:CacheMiddleware is deprecated:DeprecationWarning")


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
    def test_marks_document_for_encryption(self):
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


class TestCacheMiddleware:
    def test_caches_search_results(self):
        middleware = CacheMiddleware()
        ctx = MiddlewareContext("search")
        ctx.query = "test"
        ctx.results = [{"id": 1}]
        middleware.after_search(ctx)
        assert middleware.get_cached("test") == [{"id": 1}]

    def test_sets_cache_explicitly(self):
        middleware = CacheMiddleware()
        middleware.set_cached("foo", [{"id": 2}])
        assert middleware.get_cached("foo") == [{"id": 2}]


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


def _cached_ix():
    from whoosh.fields import ID, TEXT, Schema
    from whoosh.filedb.filestore import RamStorage

    ix = RamStorage().create_index(Schema(id=ID(stored=True), body=TEXT))
    with ix.writer() as w:
        for i in range(3):
            w.add_document(id=str(i), body="hello")
    return ix


class _CountingSearcher:
    """Delegate to a real searcher and count search calls."""

    def __init__(self, searcher):
        self._s = searcher
        self.calls = 0

    def search(self, *args, **kwargs):
        self.calls += 1
        return self._s.search(*args, **kwargs)

    def search_page(self, *args, **kwargs):
        self.calls += 1
        return self._s.search_page(*args, **kwargs)

    def close(self):
        self._s.close()


class TestCacheThroughSearcher:
    def test_hit_skips_the_search(self):
        from whoosh.query import Term

        cache = CacheMiddleware()
        inner = _CountingSearcher(_cached_ix().searcher())
        ms = MiddlewareSearcher(inner, MiddlewareChain([cache]))
        first = ms.search(Term("body", "hello"))
        second = ms.search(Term("body", "hello"))
        assert inner.calls == 1
        assert second is first
        assert cache.stats == {"hits": 1, "misses": 1, "size": 1}

    def test_key_includes_kwargs_and_page(self):
        from whoosh.query import Term

        inner = _CountingSearcher(_cached_ix().searcher())
        ms = MiddlewareSearcher(inner, MiddlewareChain([CacheMiddleware()]))
        q = Term("body", "hello")
        assert ms.search(q, limit=1).scored_length() == 1
        assert ms.search(q, limit=None).scored_length() == 3
        assert ms.search_page(q, 1, pagelen=1).pagenum == 1
        assert ms.search_page(q, 2, pagelen=1).pagenum == 2
        assert inner.calls == 4

    def test_entries_are_scoped_to_the_searcher(self):
        from whoosh.query import Term

        ix = _cached_ix()
        cache = CacheMiddleware()
        chain = MiddlewareChain([cache])
        first = _CountingSearcher(ix.searcher())
        ms1 = MiddlewareSearcher(first, chain)
        ms1.search(Term("body", "hello"))
        ms1.close()
        assert cache.stats["size"] == 0
        second = _CountingSearcher(ix.searcher())
        MiddlewareSearcher(second, chain).search(Term("body", "hello"))
        assert second.calls == 1

    def test_collector_searches_are_not_cached(self):
        cache = CacheMiddleware()
        ctx = MiddlewareContext("search_with_collector")
        ctx.query = "q"
        ctx.collector = object()
        ctx.results = [1]
        cache.after_search(ctx)
        assert cache.stats["size"] == 0

    def test_modern_cache_is_the_core_class(self):
        from whoosh_modern.middleware import CacheMiddleware as ModernCache

        assert ModernCache is CacheMiddleware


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

        ms = MiddlewareSearcher(_Failing(), MiddlewareChain([CacheMiddleware(), Middleware()]))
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


class TestCacheReviewFixes:
    def test_maxsize_must_be_positive(self):
        with pytest.raises(ValueError, match="positive"):
            CacheMiddleware(maxsize=0)

    def test_unweakrefable_searcher_does_not_evict(self):
        cache = CacheMiddleware(maxsize=1)
        cache.set_cached("kept", [1])
        ctx = MiddlewareContext("search", query="q", searcher=object())
        ctx.results = [2]
        cache.after_search(ctx)  # object() has no weakref: not cached
        assert cache.get_cached("kept") == [1]
        assert cache.stats["size"] == 1

    def test_find_key_keeps_field_and_query_apart(self):
        cache = CacheMiddleware()
        searcher = type("S", (), {})()

        def ctx(field, text):
            c = MiddlewareContext("find", query=text, searcher=searcher)
            c.metadata["defaultfield"] = field
            return c

        stored = ctx("a b", "c")
        stored.results = ["first"]
        cache.after_search(stored)
        probe = cache.before_search(ctx("a", "b c"))
        assert not probe.metadata.get("_cached")
        hit = cache.before_search(ctx("a b", "c"))
        assert hit.results == ["first"]

    def test_equal_query_objects_share_a_key(self):
        from whoosh.query import Term

        cache = CacheMiddleware()
        searcher = type("S", (), {})()
        first = MiddlewareContext("search", query="q", searcher=searcher)
        first.metadata["search_kwargs"] = {"filter": Term("f", "x")}
        first.results = ["r"]
        cache.after_search(first)
        again = MiddlewareContext("search", query="q", searcher=searcher)
        again.metadata["search_kwargs"] = {"filter": Term("f", "x")}
        assert cache.before_search(again).results == ["r"]

    def test_unhashable_kwargs_still_cached(self):
        cache = CacheMiddleware()
        wrapped = cache.wrap(lambda items: len(items))
        assert wrapped([1, 2]) == 2
        assert wrapped([1, 2]) == 2
        assert cache.stats == {"hits": 1, "misses": 1, "size": 1}

    def test_concurrent_use_is_safe(self):
        import threading

        cache = CacheMiddleware(maxsize=16)
        wrapped = cache.wrap(lambda x: x * 2)
        errors = []

        def worker(offset):
            try:
                for i in range(2000):
                    assert wrapped((i + offset) % 40) == ((i + offset) % 40) * 2
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        stats = cache.stats
        assert stats["size"] <= 16
        assert stats["hits"] + stats["misses"] == 8 * 2000


class TestCacheMiddlewareDeprecation:
    def test_construction_warns_and_still_works(self):
        with pytest.deprecated_call(match=r"whoosh_modern\.cache"):
            cache = CacheMiddleware(maxsize=4)
        assert cache.wrap(lambda x: x + 1)(1) == 2
