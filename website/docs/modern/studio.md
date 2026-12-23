---
title: "Search Studio"
sidebar_position: 280
---

# Search Studio

Search Studio is a NiceGUI workbench to explore whoosh-NG indexes. It is an
early preview of the 8.0.0 line. The home page lists every index with its
document count and fields; each card opens the index explorer at
`/index/<name>`, with three tabs:

- **Schema**: every field with its type, kind (text, numeric, vector...),
  and whether it is indexed, stored, unique, sortable or scored, and its
  analyzer.
- **Statistics**: live and deleted documents, segments, and for each indexed
  text field its distinct terms, total terms, average length and most
  frequent terms.
- **Documents**: the stored documents, 20 per page, in index order.

Query, results and ranking, sources and evaluation pages are planned. All
values come from `whoosh_modern.introspection`.

> **Module:** `whoosh_ng_studio` (separate distribution `whoosh-ng-studio`, folder `studio/`)

## Install and run

```bash
pip install whoosh-ng-studio
whoosh-ng-studio PATH [PATH ...] [--port N] [--no-browser]
```

| Option | Behaviour |
|---|---|
| `PATH` | A directory holding an index is registered under its directory name. Any other directory is scanned: one index per subdirectory. |
| `--port N` | TCP port (default `8080`). |
| `--no-browser` | Do not open a browser tab. |

## Security

- The command binds to `127.0.0.1`.
- `run(..., host=<non-loopback>)` raises `ValueError` unless you pass `auth`.
- `auth` is a fast, synchronous callable `(starlette HTTPConnection) -> bool`. It runs on every HTTP request (failure answers 401) and every WebSocket request (the socket is closed with code 1008).
- Index files use pickle: only open directories you control.

```python
from whoosh_ng_studio import LocalBackend, run

run(
    LocalBackend.from_paths(["indexes/"]),
    host="0.0.0.0",
    auth=lambda conn: conn.headers.get("authorization") == "Bearer <token>",
)
```

## Python API

| Name | Behaviour |
|---|---|
| `LocalBackend.from_paths(paths)` | Opens the indexes found at `paths` (rules above). Raises `NotADirectoryError` if a path is not a directory. |
| `LocalBackend(hub)` | In-process backend over a `whoosh_modern.searching.hub.SearchHub`; its targets may be an `Index` or a `SearchApplication`. |
| `StudioBackend` | Protocol used by the pages: `indexes() -> list[IndexSummary]` (registration order), `schema(name)`, `stats(name, top_terms=10)`, `browse(name, offset=0, limit=20)` and `close()`. The three per-index methods raise `UnknownIndexError` for an unknown name. |
| `IndexSummary` | Frozen dataclass: `name`, `doc_count`, `fields` (schema order). |
| `build_root(backend)` | Returns the root function for `ui.run` or `user_simulation`. |
| `run(backend, *, host="127.0.0.1", port=8080, auth=None, show=True)` | Starts the server and blocks. The backend is closed on shutdown. |

## Testing your own pages

NiceGUI's simulated user needs no browser. With pytest-asyncio
(`asyncio_mode = "auto"`):

```python
from nicegui.testing import user_simulation
from whoosh_ng_studio import build_root

async def test_home(backend):
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        await user.should_see(marker="index-books")
```

## Boundary

The engine never imports Studio or NiceGUI. Studio uses only the public
whoosh-NG API, and pages reach the engine through `StudioBackend`.
