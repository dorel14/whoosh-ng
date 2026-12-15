"""Tests for CachingReranker and ChunkedReranker."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from whoosh_modern.cache.memory import MemoryCacheBackend
from whoosh_modern.reranking import BaseReranker, CachingReranker, ChunkedReranker


class CountingReranker(BaseReranker):
    """Score = number of 'gold' words; records each call."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.closed = False

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        self.calls.append(list(documents))
        return [float(d.split().count("gold")) for d in documents]

    def close(self) -> None:
        self.closed = True


class _TtlBackend(MemoryCacheBackend):
    def __init__(self) -> None:
        super().__init__()
        self.ttls: list[float | None] = []

    def set(self, key: str, value: object, ttl: float | None = None) -> None:
        self.ttls.append(ttl)
        super().set(key, value, ttl)


class _NoManyBackend:
    """Backend without get_many/set_many."""

    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    def get(self, key: str) -> object | None:
        return self.data.get(key)

    def set(self, key: str, value: object, ttl: float | None = None) -> None:
        self.data[key] = value


class _ShortManyBackend(MemoryCacheBackend):
    """A faulty backend whose get_many drops the last value."""

    def get_many(self, keys: list[str]) -> list[object | None]:
        return super().get_many(keys)[:-1]


class TestCachingReranker:
    def test_nul_characters_do_not_collide(self) -> None:
        c = CachingReranker(CountingReranker(), MemoryCacheBackend(), namespace="t:")
        assert c._key("a\0b", "c") != c._key("a", "b\0c")

    def test_short_get_many_reply_falls_back_to_get(self) -> None:
        inner = CountingReranker()
        c = CachingReranker(inner, _ShortManyBackend(), namespace="t:")
        c.score("q", ["gold", "gold gold"])
        assert c.score("q", ["gold", "gold gold"]) == [1.0, 2.0]
        assert len(inner.calls) == 1  # second call fully served from the cache

    def test_unreadable_cached_value_is_scored_again(self) -> None:
        inner = CountingReranker()
        backend = MemoryCacheBackend()
        c = CachingReranker(inner, backend, namespace="t:")
        backend.set(c._key("q", "gold"), "not-a-number")
        assert c.score("q", ["gold"]) == [1.0]
        assert len(inner.calls) == 1

    def test_hits_partial_hits_and_order(self) -> None:
        inner = CountingReranker()
        c = CachingReranker(inner, MemoryCacheBackend(), namespace="t:")
        assert c.score("q", ["gold", "plain gold gold"]) == [1.0, 2.0]
        assert len(inner.calls) == 1
        assert c.score("q", ["gold", "plain gold gold"]) == [1.0, 2.0]
        assert len(inner.calls) == 1  # all hits
        out = c.score("q", ["new", "gold", "gold gold gold", "plain gold gold"])
        assert out == [0.0, 1.0, 3.0, 2.0]
        assert inner.calls[-1] == ["new", "gold gold gold"]  # one call, misses only
        assert len(inner.calls) == 2

    def test_query_and_namespace_isolate_entries(self) -> None:
        inner = CountingReranker()
        backend = MemoryCacheBackend()
        CachingReranker(inner, backend, namespace="a:").score("q1", ["gold"])
        CachingReranker(inner, backend, namespace="a:").score("q2", ["gold"])
        CachingReranker(inner, backend, namespace="b:").score("q1", ["gold"])
        assert len(inner.calls) == 3

    def test_ttl_is_passed(self) -> None:
        backend = _TtlBackend()
        CachingReranker(CountingReranker(), backend, namespace="t:", ttl=30.0).score("q", ["gold"])
        assert backend.ttls == [30.0]

    def test_backend_without_many_methods(self) -> None:
        inner = CountingReranker()
        c = CachingReranker(inner, _NoManyBackend(), namespace="t:")  # type: ignore[arg-type]
        c.score("q", ["gold", "x"])
        assert c.score("q", ["gold", "x"]) == [1.0, 0.0]
        assert len(inner.calls) == 1

    def test_bytes_values_from_remote_backend(self) -> None:
        inner = CountingReranker()
        backend = MemoryCacheBackend()
        c = CachingReranker(inner, backend, namespace="t:")
        c.score("q", ["gold"])
        key = next(iter(backend._data))  # noqa: SLF001
        backend.set(key, b"7.5")
        assert c.score("q", ["gold"]) == [7.5]

    def test_empty_and_close(self) -> None:
        inner = CountingReranker()
        c = CachingReranker(inner, MemoryCacheBackend(), namespace="t:")
        assert c.score("q", []) == []
        assert inner.calls == []
        c.close()
        assert inner.closed

    def test_wrong_score_count_raises(self) -> None:
        class Bad(CountingReranker):
            def score(self, query: str, documents: Sequence[str]) -> list[float]:
                return [1.0]

        c = CachingReranker(Bad(), MemoryCacheBackend(), namespace="t:")
        with pytest.raises(ValueError, match="scores"):
            c.score("q", ["a", "b"])


class TestChunkedReranker:
    def test_relevant_tail_ranks_first_with_max(self) -> None:
        inner = CountingReranker()
        long_doc = " ".join(["filler"] * 100 + ["gold"] * 3)
        medium = "gold gold " + " ".join(["filler"] * 100)  # 2 golds up front, fits one window
        ch = ChunkedReranker(inner, max_words=20, overlap=5)
        scores = ch.score("q", [medium, long_doc])
        assert scores == [2.0, 3.0]
        assert ch.rerank("q", [medium, long_doc])[0][0] == 1

    def test_mean_dilutes_long_document(self) -> None:
        inner = CountingReranker()
        long_doc = " ".join(["filler"] * 100 + ["gold"] * 3)
        mx = ChunkedReranker(inner, max_words=20, overlap=0, aggregate="max").score(
            "q", [long_doc]
        )[0]
        mean = ChunkedReranker(inner, max_words=20, overlap=0, aggregate="mean").score(
            "q", [long_doc]
        )[0]
        assert mx == 3.0
        assert 0.0 < mean < mx

    def test_short_documents_unchanged_and_one_call(self) -> None:
        inner = CountingReranker()
        ch = ChunkedReranker(inner, max_words=50)
        docs = ["gold a b", "c d", " ".join(["w"] * 120)]
        scores = ch.score("q", docs)
        assert scores[:2] == [1.0, 0.0]
        assert len(inner.calls) == 1
        assert inner.calls[0][:2] == docs[:2]
        assert len(inner.calls[0]) > 3

    def test_windows_overlap_and_cover_tail(self) -> None:
        ch = ChunkedReranker(CountingReranker(), max_words=4, overlap=2)
        words = [f"w{i}" for i in range(9)]
        chunks = ch._split(" ".join(words))  # noqa: SLF001
        assert chunks[0] == "w0 w1 w2 w3"
        assert chunks[1].split()[:2] == ["w2", "w3"]
        assert chunks[-1].endswith("w8")

    @pytest.mark.parametrize(
        ("kwargs"),
        [{"max_words": 0}, {"max_words": 4, "overlap": 4}, {"overlap": -1}, {"aggregate": "min"}],
    )
    def test_validation(self, kwargs: dict) -> None:
        with pytest.raises(ValueError, match="max_words|overlap|aggregate"):
            ChunkedReranker(CountingReranker(), **kwargs)

    def test_empty_close_and_count_mismatch(self) -> None:
        inner = CountingReranker()
        ch = ChunkedReranker(inner)
        assert ch.score("q", []) == []
        ch.close()
        assert inner.closed

        class Bad(CountingReranker):
            def score(self, query: str, documents: Sequence[str]) -> list[float]:
                return []

        with pytest.raises(ValueError, match="scores"):
            ChunkedReranker(Bad()).score("q", ["a"])


def test_cache_key_accepts_lone_surrogates() -> None:
    c = CachingReranker(CountingReranker(), MemoryCacheBackend(), namespace="t:")
    assert c._key("q\udcff", "doc") != c._key("q", "doc")
