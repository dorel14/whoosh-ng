---
title: "Security Guide"
sidebar_position: 2
---

# Security Guide

## Index directories are trusted input

Whoosh stores the schema and the segment list (TOC) with `pickle`, and codecs use pickle too. **Never open an index from an untrusted source**: unpickling attacker-controlled bytes can execute arbitrary code.

### Restricted unpickler

`whoosh.util.safe_pickle` reads every pickled part of an index through `RestrictedUnpickler`: schema and TOC, W3 postings blocks and inlined term info, stored fields (`PickleColumn`), and the legacy W2/plaintext codecs. Its `find_class` only resolves an allowlist: names defined in `whoosh` and `whoosh_modern`, a small set of harmless stdlib types, NumPy array and scalar reconstructors, and any module prefix you add with `register_safe_module`:

```python
from whoosh.util.safe_pickle import register_safe_module

register_safe_module("myapp.fields")  # custom field/analyzer classes, custom objects in STORED fields
```

Anything else raises `UnsafePickleError`. Writing is unchanged (plain pickle).

To fall back to the standard unpickler, set `WHOOSH_NG_UNSAFE_PICKLE=1` (also `true`, `yes`, `on`). A warning is logged once. Do this only for indexes you fully trust.

### Limits

- Stored values of your own types (objects of a class from your package in a `STORED` field) raise `UnsafePickleError` on read until you call `register_safe_module` for that package.
- `register_safe_module` also widens a package the allowlist already covers in part: `register_safe_module("numpy")` trusts all of NumPy, not only its array and scalar reconstructors.
- Indexes with a `VECTOR` field created by whoosh-ng 7.0.x stored `numpy.float32` or `numpy.float16` in their schema. Both are allowlisted, so these indexes open with the default checks. Newer versions no longer pickle them.
- The allowlist blocks code execution through `find_class`. It does not bound memory use: a crafted index can still exhaust memory. Keep treating index directories as trusted input.
- `externalsort` and `multiproc` use plain pickle for temporary files the same process writes; they never read index files.

### Data written by Whoosh-NG without pickle

- The embedding cache (`whoosh_modern.embeddings.embedding_cache`) is a NumPy `.npz` file.
- HNSW labels are saved as JSON in `<path>.labels.json`. A legacy pickled `<path>.labels` is read through the restricted unpickler (builtins only).

## HTTP surfaces

`whoosh_fastapi` and `whoosh_admin` do not authenticate requests unless you pass `auth`.

### `whoosh_fastapi`

`create_app(index, prefix="/api/v1", *, auth=None, max_limit=100, search_timeout=10.0)` and `mount(app, index, *, prefix, auth, max_limit, search_timeout)`:

- `auth`: a FastAPI dependency applied to every route except the health check; raise `HTTPException` to reject. It also guards the autocomplete WebSocket: type its argument as `HTTPConnection`, not `Request`, or the WebSocket fails.

```python
from fastapi import HTTPException
from fastapi.requests import HTTPConnection

def require_key(conn: HTTPConnection) -> None:
    if conn.headers.get("x-api-key") != API_KEY:
        raise HTTPException(status_code=401)

app = create_app(ix, auth=require_key)
```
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

Use GitHub private vulnerability reporting: [https://github.com/dorel14/whoosh-ng/security/advisories/new](https://github.com/dorel14/whoosh-ng/security/advisories/new). Do not open a public issue. See also `SECURITY.md` in the repository root.
