"""Tests for CacheRegistry."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from whoosh_modern.cache import CacheRegistry, MemoryCacheBackend


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    CacheRegistry.reset()
    yield
    CacheRegistry.reset()


def test_get_creates_default_memory() -> None:
    b = CacheRegistry.get("x")
    assert isinstance(b, MemoryCacheBackend)
    assert CacheRegistry.get("x") is b


def test_get_with_factory_only_once() -> None:
    calls: list[int] = []

    def factory() -> MemoryCacheBackend:
        calls.append(1)
        return MemoryCacheBackend(maxsize=3)

    a = CacheRegistry.get("f", factory)
    b = CacheRegistry.get("f", factory)
    assert a is b
    assert len(calls) == 1


def test_register_and_names_unregister() -> None:
    b = MemoryCacheBackend()
    CacheRegistry.register("r", b)
    assert CacheRegistry.get("r") is b
    assert CacheRegistry.names() == ["r"]
    CacheRegistry.unregister("r")
    CacheRegistry.unregister("r")
    assert CacheRegistry.names() == []


def test_clear_all_and_stats_all() -> None:
    a = CacheRegistry.get("a")
    b = CacheRegistry.get("b")
    a.set("k", 1)
    b.set("k", 2)
    a.get("k")
    stats = CacheRegistry.stats_all()
    assert set(stats) == {"a", "b"}
    assert stats["a"]["hits"] == 1
    CacheRegistry.clear_all()
    assert a.get("k") is None
    assert b.get("k") is None


def test_reset() -> None:
    CacheRegistry.get("a")
    CacheRegistry.reset()
    assert CacheRegistry.names() == []
