"""Tests for MemoryCacheBackend and the CacheBackend protocol."""

from __future__ import annotations

import threading

import pytest

from whoosh_modern.cache import CacheBackend, MemoryCacheBackend
from whoosh_modern.cache import memory as memory_mod


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    c = _Clock()
    monkeypatch.setattr(memory_mod.time, "monotonic", c)
    return c


def test_protocol_runtime_check() -> None:
    assert isinstance(MemoryCacheBackend(), CacheBackend)


def test_invalid_maxsize() -> None:
    with pytest.raises(ValueError, match="maxsize"):
        MemoryCacheBackend(maxsize=0)
    with pytest.raises(ValueError, match="maxsize"):
        MemoryCacheBackend(maxsize=-1)


def test_get_set_miss() -> None:
    c = MemoryCacheBackend()
    assert c.get("a") is None
    c.set("a", 1)
    assert c.get("a") == 1


def test_lru_order_and_evictions() -> None:
    c = MemoryCacheBackend(maxsize=2)
    c.set("a", 1)
    c.set("b", 2)
    assert c.get("a") == 1  # a becomes most recent
    c.set("c", 3)  # evicts b
    assert c.get("b") is None
    assert c.get("a") == 1
    assert c.get("c") == 3
    assert c.stats()["evictions"] == 1
    assert len(c) == 2


def test_overwrite_does_not_evict() -> None:
    c = MemoryCacheBackend(maxsize=2)
    c.set("a", 1)
    c.set("b", 2)
    c.set("a", 3)
    assert c.stats()["evictions"] == 0
    assert c.get("a") == 3


def test_ttl_expiry(clock: _Clock) -> None:
    c = MemoryCacheBackend()
    c.set("a", 1, ttl=10)
    clock.now += 9
    assert c.get("a") == 1
    clock.now += 2
    assert c.get("a") is None
    assert len(c) == 0
    assert c.stats()["misses"] == 1


def test_default_ttl_and_override(clock: _Clock) -> None:
    c = MemoryCacheBackend(default_ttl=5)
    c.set("a", 1)
    c.set("b", 2, ttl=100)
    clock.now += 6
    assert c.get("a") is None
    assert c.get("b") == 2


def test_contains_respects_expiry_without_counting(clock: _Clock) -> None:
    c = MemoryCacheBackend()
    c.set("a", 1, ttl=1)
    assert "a" in c
    assert "z" not in c
    clock.now += 2
    assert "a" not in c
    s = c.stats()
    assert s["hits"] == 0
    assert s["misses"] == 0


def test_delete_and_clear() -> None:
    c = MemoryCacheBackend()
    c.set("a", 1)
    c.set("b", 2)
    c.delete("a")
    c.delete("missing")
    assert c.get("a") is None
    c.clear()
    assert len(c) == 0


def test_stats_hit_rate() -> None:
    c = MemoryCacheBackend()
    assert c.stats()["hit_rate"] == 0.0
    c.set("a", 1)
    c.get("a")
    c.get("b")
    s = c.stats()
    assert (s["hits"], s["misses"], s["size"]) == (1, 1, 1)
    assert s["hit_rate"] == 50.0


def test_thread_safety_smoke() -> None:
    c = MemoryCacheBackend(maxsize=100)
    errors: list[BaseException] = []

    def work(n: int) -> None:
        try:
            for i in range(500):
                k = f"k{(n * 7 + i) % 300}"
                c.set(k, i)
                c.get(k)
                if i % 10 == 0:
                    c.delete(k)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(c) <= 100
