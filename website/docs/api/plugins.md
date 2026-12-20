---
title: "Plugins & Registry"
sidebar_position: 180
---

# Plugins & Registry

Extend Whoosh-NG through the plugin system and registries. See [Plugins](../modern/plugins.md) and the [Plugin System guide](../modern/plugins-advanced.md) for usage.

## Plugin System

### Plugin

```python
class whoosh.plugins.manager.Plugin(ABC)
```

Base class of every plugin. Specialised bases: `AnalyzerPlugin` and `QueryRewritePlugin` (`rewrite(query, searcher)`).

#### Attributes

- `name (str)`: Unique plugin name.
- `version (str)`: Plugin version.
- `depends_on (list[str])`: Names of required plugins (declarative).
- `conflicts_with (list[str])`: Names of conflicting plugins, read by `detect_conflicts()`.
- `priority (int)`: Declared priority (informational).
- `middleware (list[str])`: Dotted paths of middleware classes, used by `get_middleware_chain()`.

#### Methods

```python
@classmethod
def is_available(cls) -> bool: ...        # False skips the plugin (missing extra)
def register(self, manager: PluginManager) -> None: ...   # may be async
def register_hooks(self) -> None: ...
```

---

### PluginManager

```python
class whoosh.plugins.manager.PluginManager
```

Manages plugin registration. `load_plugins()` is a classmethod that fills the shared `PluginManager.default` instance; every other method is an instance method.

| Method | Description |
|--------|-------------|
| `PluginManager.load_plugins(group=None, *, strict=False)` | Discover plugins from the `whoosh_ng.plugins` entry-point group, plus the deprecated legacy `whoosh.*` groups |
| `register(plugin)` | Register a `Plugin` instance (calls `register()` then `register_hooks()`); raises `ValueError` on a duplicate name |
| `enable(name)` / `disable(name)` | Toggle the name in `list_enabled()` |
| `get(name)` | Return the plugin, or raise `KeyError` |
| `list_plugins()` / `list_enabled()` | Registered / enabled plugin names |
| `validate_version(name, required)` | Compare the plugin version to a minimum |
| `detect_conflicts(name1, name2)` | `True` if `name1` declares `conflicts_with` `name2` |
| `get_middleware_chain()` | Build a `MiddlewareChain` from the plugins' `middleware` paths |
| `register_analyzer`, `register_datasource`, `register_vector_provider`, `register_middleware`, `register_embedding`, `register_query_rewriter` | Named registrations, with matching `get_*` and `list_*` methods |

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()
print(PluginManager.default.list_plugins())
```

---

## Registry System

Registries provide centralized object management.

### Registry

```python
class whoosh.registry.base.Registry(name: str = "")
```

Generic registry.

| Method | Description |
|--------|-------------|
| `register(key, item, owner="")` | Register an item; raises `KeyError` if `key` already exists |
| `get(key)` | Return the item, or raise `KeyError` |
| `unregister(key)` | Remove an item (no error if absent) |
| `list_keys()` | Registered keys |
| `owner(key)` | Owner recorded at registration |

Ready-made instances in `whoosh.registry`: `StorageRegistry`, `AnalyzerRegistry`, `RankingRegistry`, `SuggestRegistry`, `VectorRegistry`, `AutocompleteRegistry`, `BackendRegistry`.

```python
from whoosh.registry import VectorRegistry

VectorRegistry.register("my_vector", object(), "my_app")
print(VectorRegistry.list_keys(), VectorRegistry.owner("my_vector"))
```

## See also

- [Plugin Development](../examples/plugin-dev.md) — step-by-step tutorial
