---
title: "Cache backends"
sidebar_position: 72
---

# Cache backends

Whoosh-NG has one cache contract, `CacheBackend`, shared by the embedding
pipeline. Today the only implementation is in-memory; a remote backend (for
example Redis) can implement the same protocol later without changing callers.

> **Module:** `whoosh_modern.cache`

## The `CacheBackend` protocol

| Method | Behaviour |
|---|---|
| `get(key)` | Value, or `None` on a miss or an expired entry |
| `set(key, value, ttl=None)` | Store; `ttl` in seconds, `None` means no expiry |
| `delete(key)` | Remove; no error if missing |
| `clear()` | Remove everything |
| `stats()` | `hits`, `misses`, `size`, `hit_rate` (percent), `evictions` |

Callers namespace their keys (for example `emb:<model>:<sha1>`). Values meant
for a remote backend must be plain data such as `bytes`; the memory backend
stores any object as is.

## `MemoryCacheBackend`

```python
from whoosh_modern.cache import MemoryCacheBackend

cache = MemoryCacheBackend(maxsize=8192, default_ttl=300.0)
cache.set("k", b"value")
cache.set("short", b"x", ttl=5)
cache.get("k")
```

- Thread-safe, LRU eviction once `maxsize` is exceeded (`maxsize <= 0` raises `ValueError`).
- Expired entries count as misses and are removed on access.
- `len(cache)` and `key in cache` are available; `in` is not a lookup (no stats).

## `CacheRegistry`

Share a backend between unrelated components by name:

```python
from whoosh_modern.cache import CacheRegistry

cache = CacheRegistry.get("embeddings")            # created on first use
CacheRegistry.get("embeddings") is cache           # True
CacheRegistry.register("remote", my_backend)
CacheRegistry.stats_all()
CacheRegistry.clear_all()
```

`reset()` forgets every registration (useful in tests).

## `RedisCacheBackend`

Shares a cache between processes or machines, for example the query embeddings of several API workers. Install the extra: `pip install whoosh-ng[redis]`.

```python
from whoosh_modern.cache import RedisCacheBackend

backend = RedisCacheBackend("redis://localhost:6379/0", prefix="myapp:", default_ttl=86400)
```

- Values must be `bytes`, `str`, `int` or `float`; anything else raises `TypeError`. Nothing is pickled, because a shared Redis is not trusted input. `get()` returns `bytes`.
- Every key gets the prefix (`"whoosh:"` by default). `clear()` deletes only the keys under that prefix, never the whole database.
- `ttl` and `default_ttl` are in seconds. Eviction is done by the Redis server (`maxmemory-policy`), so `stats()["evictions"]` is always 0. `stats()["size"]` scans the prefix: do not call it in a hot path.
- Pass `client=` to reuse an existing `redis.Redis` client.
- `get_many(keys)` and `set_many(items, ttl)` read or write a batch in one round trip (`MGET`, pipeline). `CachingEmbeddingProvider.embed_batch` uses them when the backend has them: re-embedding 1000 unchanged documents through a local Redis drops from 0.61 s to 0.06 s.

## Caching embeddings

`CachingEmbeddingProvider` wraps any provider. Vectors are stored as float32
bytes under `emb:<namespace>:<sha1(text)>`; the namespace defaults to the
provider `model_name`, so two models never collide.

```python
from whoosh_modern.cache import MemoryCacheBackend
from whoosh_modern.embeddings.caching import CachingEmbeddingProvider
from whoosh_modern.indexing.embedding_writer import EmbeddingBatchWriter

backend = MemoryCacheBackend(maxsize=50_000)

# Search time: query embeddings
query_provider = CachingEmbeddingProvider(provider, backend, ttl=3600)
vec = query_provider.embed("red shoes")

# Index time: the writer shares the same backend
writer = EmbeddingBatchWriter(index, embedding_provider=provider, cache_backend=backend)
```

`embed_batch` sends only the misses (deduplicated) to the provider, once.
Unknown attributes (`dimension`, ...) are forwarded to the wrapped provider.

With `cache_backend`, `EmbeddingBatchWriter` stores its vectors under the
`embw:` prefix and ignores `cache_size`. Without it, behaviour is unchanged.

## What is not cached here

Search `Results` (`CacheMiddleware`) stay in-process: they are bound to an open
searcher and cannot be moved to a shared or remote backend.
