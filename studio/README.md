# whoosh-ng-studio

Search Studio: a NiceGUI workbench to explore, query and administer [whoosh-ng](https://github.com/dorel14/whoosh-ng) indexes.

```bash
pip install whoosh-ng-studio
whoosh-ng-studio path/to/indexes        # one index, or a directory of indexes
```

The command binds to `127.0.0.1`. To serve Studio on a network, start it from Python with an `auth` check:

```python
from whoosh_ng_studio import LocalBackend, run

run(
    LocalBackend.from_paths(["indexes/"]),
    host="0.0.0.0",
    auth=lambda conn: conn.headers.get("authorization") == "Bearer <token>",
)
```

Index files use pickle: only open index directories you control.

Studio uses only the public whoosh-ng API; whoosh-ng never depends on Studio. Documentation: <https://dorel14.github.io/whoosh-ng/>.
