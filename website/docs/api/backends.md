---
title: "Backends API"
sidebar_position: 185
---

# Backends API

:::caution Experimental
`whoosh.backends` is experimental: `create_in` and `open_dir` do not use it, and `SQLiteBackend` is incomplete. The API may change without a deprecation period (see [Stability](../stability.md)).
:::

Module: `whoosh.backends`. Guide: [Backends](../core/backends.md).

## Backend (ABC)

```python
class whoosh.backends.abc.Backend
```

Abstract base class. Subclasses set a `name` and implement:

| Method | Description |
|---|---|
| `create(schema) -> Index` | Create a new empty index (abstract) |
| `open(schema=None) -> Index` | Open an existing index; `schema` overrides the stored one. Raises `EmptyIndexError` if there is none (abstract) |
| `exists() -> bool` | Tell whether a non-empty index exists (abstract) |
| `destroy()` | Remove the index; raises `NotImplementedError` unless overridden |
| `async startup()`, `async shutdown()` | Optional hooks, no-ops by default |

## FileBackend

```python
class whoosh.backends.file.FileBackend(path, readonly=False, supports_mmap=True)
```

Registry name `file`. Stores the index as files in `path`, with the same `FileStorage` as `create_in`.

```python
from whoosh.backends import FileBackend

backend = FileBackend("indexdir")
ix = backend.create(schema) if not backend.exists() else backend.open()
```

## LmdbBackend

```python
class whoosh.backends.lmdb.LmdbBackend(path, readonly=False, map_size=1 << 30)
```

Registry name `lmdb`. Needs the `lmdb` extra.

## SQLiteBackend

```python
class whoosh.backends.sqlite.SQLiteBackend(path)
```

Registry name `sqlite`, registered when `whoosh.backends.sqlite` is imported. `path` is a file path or `":memory:"`. Incomplete: `add_field`, `remove_field`, `delete_by_term` and `delete_by_query` raise `NotImplementedError`. Do not use it in production.

## BackendRegistry

```python
class whoosh.registry.BackendRegistry
```

```python
from whoosh.registry import BackendRegistry

BackendRegistry.register("my_backend", MyBackend, "my_package")
backend_class = BackendRegistry.get("my_backend")
```

There is no in-memory backend: for tests, use `RamStorage` from `whoosh.filedb.filestore`.
