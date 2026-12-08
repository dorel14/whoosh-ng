---
title: "Security Guide"
sidebar_position: 2
---

# Security Guide

## Index directories are trusted input

Whoosh stores the schema and the segment list (TOC) with `pickle`, and codecs use pickle too. **Never open an index from an untrusted source**: unpickling attacker-controlled bytes can execute arbitrary code.

### Restricted unpickler

`whoosh.util.safe_pickle` reads the schema and TOC through `RestrictedUnpickler`. Its `find_class` only resolves an allowlist: names defined in `whoosh` and `whoosh_modern`, a small set of harmless stdlib types, and any module prefix you add with `register_safe_module`:

```python
from whoosh.util.safe_pickle import register_safe_module

register_safe_module("myapp.fields")  # custom field/analyzer classes in the schema
```

Anything else raises `UnsafePickleError`. Writing is unchanged (plain pickle).

To fall back to the standard unpickler, set `WHOOSH_NG_UNSAFE_PICKLE=1` (also `true`, `yes`, `on`). A warning is logged once. Do this only for indexes you fully trust.

### Remaining raw pickle

The allowlist protects the schema and TOC only. Other parts of an index still use pickle without restriction:

- stored fields (`PickleColumn`, used for `STORED_COLUMN` in the W3 codec);
- W3 postings block info and term info.

An allowlisted schema does not make an untrusted index safe.

### Data written by Whoosh-NG without pickle

- The embedding cache (`whoosh_modern.embeddings.embedding_cache`) is a NumPy `.npz` file.
- HNSW labels are saved as JSON in `<path>.labels.json`. A legacy pickled `<path>.labels` is read through the restricted unpickler (builtins only).

## HTTP surfaces

`whoosh_fastapi` and `whoosh_admin` do not authenticate requests unless you pass `auth`.

### `whoosh_fastapi`

`create_app(index, prefix="/api/v1", *, auth=None, max_limit=100, search_timeout=10.0)` and `mount(app, index, *, prefix, auth, max_limit, search_timeout)`:

- `auth`: a FastAPI dependency applied to every route except the health check; raise `HTTPException` to reject.
- `max_limit`: a `limit` outside `1..max_limit` is rejected (HTTP 422).
- `search_timeout`: seconds allowed per search (`None` disables it). On expiry the answer is HTTP 504 `search_timeout`.

### `whoosh_admin`

`create_admin_app(index, prefix="/admin", *, auth=None, allow_write=False, ...)`:

- `auth`: dependency applied to every admin route. Without it a `UserWarning` is emitted: the UI is open. Bind to `127.0.0.1` in that case.
- `allow_write`: state-changing endpoints answer HTTP 403 unless `True`.

```python
from whoosh_admin import create_admin_app

app = create_admin_app(ix, auth=require_admin, allow_write=False)
```

## Reporting a vulnerability

Use GitHub private vulnerability reporting: <https://github.com/dorel14/whoosh-ng/security/advisories/new>. Do not open a public issue. See also `SECURITY.md` in the repository root.
