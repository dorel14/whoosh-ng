"""Unified cache backends.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from whoosh_modern.cache.backend import CacheBackend
from whoosh_modern.cache.memory import MemoryCacheBackend
from whoosh_modern.cache.redis_backend import RedisCacheBackend
from whoosh_modern.cache.registry import CacheRegistry

__all__ = ["CacheBackend", "CacheRegistry", "MemoryCacheBackend", "RedisCacheBackend"]
