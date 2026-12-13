"""RedisCacheBackend with a fake client, and against a real Redis when configured.

Set ``WHOOSH_NG_REDIS_URL`` (for example ``redis://localhost:6379/15``) to run
the integration test; it uses a unique key prefix and cleans up after itself.
"""

from __future__ import annotations

import fnmatch
import os
import uuid
from typing import Any

import numpy as np
import pytest

from whoosh_modern.cache import CacheBackend, RedisCacheBackend
from whoosh_modern.embeddings.caching import CachingEmbeddingProvider


class FakeRedis:
    """The subset of redis.Redis the backend uses; values come back as bytes."""

    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.expiry: dict[str, int] = {}
        self.round_trips = 0

    def get(self, key: str) -> bytes | None:
        return self.data.get(key)

    def set(self, key: str, value: Any, px: int | None = None) -> None:
        if isinstance(value, str):
            value = value.encode()
        elif isinstance(value, int | float):
            value = str(value).encode()
        self.data[key] = value
        if px is not None:
            self.expiry[key] = px

    def mget(self, keys: list[str]) -> list[bytes | None]:
        self.round_trips += 1
        return [self.data.get(k) for k in keys]

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        return FakePipeline(self)

    def delete(self, *keys: str) -> int:
        return sum(self.data.pop(k, None) is not None for k in keys)

    def scan_iter(self, match: str = "*", count: int = 10) -> list[str]:
        return [k for k in self.data if fnmatch.fnmatchcase(k, match)]


class FakePipeline:
    def __init__(self, client: FakeRedis) -> None:
        self.client = client
        self.ops: list[tuple[str, Any, int | None]] = []

    def set(self, key: str, value: Any, px: int | None = None) -> None:
        self.ops.append((key, value, px))

    def execute(self) -> None:
        self.client.round_trips += 1
        for key, value, px in self.ops:
            self.client.set(key, value, px=px)


def _backend(**kw: Any) -> tuple[RedisCacheBackend, FakeRedis]:
    client = FakeRedis()
    return RedisCacheBackend(client=client, **kw), client


def test_is_a_cache_backend() -> None:
    backend, _ = _backend()
    assert isinstance(backend, CacheBackend)


def test_get_set_delete_with_prefix() -> None:
    backend, client = _backend(prefix="app:")
    assert backend.get("k") is None
    backend.set("k", b"v")
    assert client.data == {"app:k": b"v"}
    assert backend.get("k") == b"v"
    backend.delete("k")
    backend.delete("k")  # missing: no error
    assert backend.get("k") is None


def test_str_and_numbers_come_back_as_bytes() -> None:
    backend, _ = _backend()
    backend.set("s", "été")
    backend.set("i", 3)
    backend.set("f", 1.5)
    assert backend.get("s") == "été".encode()
    assert backend.get("i") == b"3"
    assert backend.get("f") == b"1.5"


@pytest.mark.parametrize("value", [[1, 2], {"a": 1}, None, True, object()])
def test_rejects_values_that_would_need_pickle(value: Any) -> None:
    backend, client = _backend()
    with pytest.raises(TypeError):
        backend.set("k", value)
    assert client.data == {}


def test_ttl_in_milliseconds_and_default_ttl() -> None:
    backend, client = _backend(default_ttl=2.0)
    backend.set("a", b"1")
    backend.set("b", b"1", ttl=0.25)
    backend.set("c", b"1", ttl=0.0001)
    assert client.expiry == {"whoosh:a": 2000, "whoosh:b": 250, "whoosh:c": 1}
    plain, plain_client = _backend()
    plain.set("x", b"1")
    assert plain_client.expiry == {}


def test_clear_only_removes_own_prefix() -> None:
    client = FakeRedis()
    client.data["other:k"] = b"keep"
    backend = RedisCacheBackend(client=client, prefix="mine:")
    for i in range(2500):
        backend.set(f"k{i}", b"x")
    assert backend.stats()["size"] == 2500
    backend.clear()
    assert client.data == {"other:k": b"keep"}


def test_stats_counts_hits_and_misses() -> None:
    backend, _ = _backend()
    backend.set("k", b"v")
    backend.get("k")
    backend.get("k")
    backend.get("missing")
    stats = backend.stats()
    assert stats == {"hits": 2, "misses": 1, "size": 1, "hit_rate": 66.67, "evictions": 0}


def test_empty_prefix_is_refused() -> None:
    with pytest.raises(ValueError, match="prefix"):
        RedisCacheBackend(client=FakeRedis(), prefix="")


def test_missing_redis_package_gives_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "redis", None)
    with pytest.raises(ImportError, match=r"whoosh-ng\[redis\]"):
        RedisCacheBackend("redis://localhost:6379/0")


class _CountingProvider:
    model_name = "fake-model"

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, text: str) -> np.ndarray:
        self.calls += 1
        return np.array([len(text), 1.0, 2.0], dtype=np.float32)


def test_embedding_cache_shared_through_redis_backend() -> None:
    client = FakeRedis()
    first = _CountingProvider()
    CachingEmbeddingProvider(first, RedisCacheBackend(client=client)).embed("hello")
    # A second worker with its own backend object on the same Redis
    second = _CountingProvider()
    vec = CachingEmbeddingProvider(second, RedisCacheBackend(client=client)).embed("hello")
    assert second.calls == 0
    np.testing.assert_array_equal(vec, np.array([5.0, 1.0, 2.0], dtype=np.float32))


@pytest.mark.skipif(
    not os.environ.get("WHOOSH_NG_REDIS_URL"),
    reason="set WHOOSH_NG_REDIS_URL to test against Redis",
)
def test_against_real_redis() -> None:
    pytest.importorskip("redis")
    prefix = f"whoosh-test-{uuid.uuid4().hex}:"
    backend = RedisCacheBackend(os.environ["WHOOSH_NG_REDIS_URL"], prefix=prefix)
    try:
        backend.set("k", b"\x00\x01binary")
        backend.set("t", "x", ttl=60)
        assert backend.get("k") == b"\x00\x01binary"
        assert backend.get("t") == b"x"
        assert backend.stats()["size"] == 2
        provider = _CountingProvider()
        cached = CachingEmbeddingProvider(provider, backend)
        cached.embed_batch(["a", "bb", "a"])
        cached.embed_batch(["bb"])
        assert provider.calls == 2
    finally:
        backend.clear()
    assert backend.stats()["size"] == 0


def test_get_many_and_set_many_use_one_round_trip() -> None:
    backend, client = _backend(prefix="p:")
    backend.set_many({"a": b"1", "b": "2"}, ttl=1.0)
    assert client.round_trips == 1
    assert client.expiry == {"p:a": 1000, "p:b": 1000}
    assert backend.get_many(["a", "missing", "b"]) == [b"1", None, b"2"]
    assert client.round_trips == 2
    stats = backend.stats()
    assert (stats["hits"], stats["misses"]) == (2, 1)
    with pytest.raises(TypeError):
        backend.set_many({"x": [1]})
    assert backend.get_many([]) == []


def test_embed_batch_uses_batched_backend_calls() -> None:
    client = FakeRedis()
    provider = _CountingProvider()
    cached = CachingEmbeddingProvider(provider, RedisCacheBackend(client=client))
    first = cached.embed_batch(["a", "bb", "a", "ccc"])
    assert provider.calls == 3
    assert client.round_trips == 2  # one MGET, one pipeline
    again = cached.embed_batch(["ccc", "a", "bb"])
    assert provider.calls == 3
    assert client.round_trips == 3  # one MGET, nothing to store
    np.testing.assert_array_equal(again[0], first[3])
