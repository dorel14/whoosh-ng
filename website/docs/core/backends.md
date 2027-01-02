---
title: "Backends"
sidebar_position: 45
---

# Backends

:::caution Experimental
`whoosh.backends` is experimental: `create_in` and `open_dir` do not use it (they go through `whoosh.filedb.filestore`), and `SQLiteBackend` is incomplete: some of its methods raise `NotImplementedError`. The API may change without a deprecation period (see [Stability](../stability.md)).
:::

`whoosh.backends` defines an abstract `Backend` class and a few implementations, registered by name in `BackendRegistry`. They are not yet connected to `whoosh.index`: to index and search today, use `create_in` / `open_dir`, which store the index as files on disk.

## Built-in Backends

| Registry name | Class | Description |
|---------|-------|-------------|
| `file` | `FileBackend` | Stores the index as files on disk (same storage as `create_in`) |
| `sqlite` (once `whoosh.backends.sqlite` is imported) | `SQLiteBackend` | Stores the index in a SQLite database. Incomplete: `add_field`, `remove_field`, `delete_by_term` and `delete_by_query` raise `NotImplementedError` |
| `lmdb` | `LmdbBackend` | LMDB-based backend (needs the `lmdb` extra) |

`whoosh.backends.encryption` also provides `KeyProvider` and `EncryptedStorage`, a thin wrapper that applies the cipher you give it (AES-GCM from a cryptography library, for example; there is none by default); it is not a `Backend`, and `create_in` and `open_dir` do not use it. To protect an index at rest, encrypt the volume that holds it. There is no in-memory backend: for tests, use `RamStorage` from `whoosh.filedb.filestore`.

## File Backend (Default)

```python
from whoosh.fields import Schema, TEXT, ID
from whoosh.index import create_in

schema = Schema(id=ID(stored=True), body=TEXT)

# create_in stores the index as files, like FileBackend
ix = create_in("indexdir", schema)
```

`FileBackend` wraps the same storage:

```python
from whoosh.backends import FileBackend

backend = FileBackend("indexdir", readonly=False)
ix = backend.create(schema)   # or backend.open() for an existing index
print(backend.exists())
```

## SQLite Backend

```python
from whoosh.backends.sqlite import SQLiteBackend

backend = SQLiteBackend("index.db")   # a path, or ":memory:"
ix = backend.create(schema)
```

Because it is incomplete, do not use it in production.

## Custom Backend

Create a custom backend by subclassing `Backend`. The abstract methods are `create(schema)`, `open(schema=None)` and `exists()`; `startup()` and `shutdown()` are optional async hooks:

```python
from whoosh.backends import Backend

class MyBackend(Backend):
    name = "my_backend"

    def create(self, schema):
        """Create a new index and return an Index."""
        ...

    def open(self, schema=None):
        """Open an existing index and return an Index."""
        ...

    def exists(self) -> bool:
        """Tell whether an index already exists."""
        ...
```

## Registering a Backend

```python
from whoosh.registry import BackendRegistry

BackendRegistry.register("my_backend", MyBackend, "my_package")
print(BackendRegistry.list_keys())
```

## Backend Selection

| Use Case | Recommended |
|----------|---------------------|
| Any production use | `create_in` / `open_dir` (file storage) |
| Tests | `RamStorage` |
| Distributed systems | `whoosh_modern.storage` (S3, hybrid; experimental) |

## Best Practices

1. **File storage for production**: the only path wired into `whoosh.index`
2. **Treat `whoosh.backends` as a preview**: pin the minor version if you experiment with it
3. **Backup strategy**: copy the index directory while no writer is active
