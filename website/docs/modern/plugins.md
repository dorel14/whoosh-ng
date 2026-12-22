---
title: "Plugins"
sidebar_position: 50
---

# Plugins

Whoosh-NG uses a plugin architecture to keep the core lightweight while enabling advanced features. Plugins are loaded via entry points and managed by the `PluginManager`.

## Plugin Architecture

```text
PluginManager
    ├── load_plugins()     # Auto-discover from entry points (classmethod)
    ├── register(plugin)   # Manual registration of a Plugin instance
    ├── enable(name)       # Enable a plugin
    ├── disable(name)      # Disable a plugin
    ├── get(name)          # Retrieve a plugin
    └── list_plugins()     # List all plugins
```

## Built-in Plugins

| Plugin name | Package | Description |
|--------|---------|-------------|
| `whoosh_vector` | `whoosh_modern.vector` | Registers the NumPy vector provider (HNSW and Faiss are separate providers) |
| `whoosh_autocomplete` | `whoosh_modern.autocomplete` | Edge ngram autocomplete |
| `whoosh_fastapi` | `whoosh_fastapi` | FastAPI app factory |
| `whoosh_observability` | `whoosh.middleware.metrics` | Prometheus middleware |
| `whoosh_admin` | `whoosh_admin` | Admin UI |

All five are declared under the `whoosh_ng.plugins` entry-point group; the FastAPI, admin and observability wrappers live in `whoosh_modern.api_plugins`.

## Creating a Plugin

Every plugin is a subclass of `whoosh.plugins.manager.Plugin`. It sets `name` and `version` and implements `register()`:

```python
from whoosh.plugins.manager import Plugin, PluginManager

class MyPlugin(Plugin):
    name = "my_plugin"
    version = "1.0.0"
    depends_on: list[str] = []      # declarative, not resolved by the manager
    conflicts_with: list[str] = []  # used by detect_conflicts()
    middleware: list[str] = []      # dotted paths, see get_middleware_chain()

    @classmethod
    def is_available(cls) -> bool:
        """Return False to skip the plugin when an optional extra is missing."""
        return True

    def register(self, manager: PluginManager) -> None:
        """Called once when the plugin is registered."""
        manager.register_vector_provider("my_provider", object())

    def register_hooks(self) -> None:
        """Optional: register event hooks."""
```

There is no `setup()` / `teardown()` / `on_startup()` lifecycle: everything happens in `register()` and `register_hooks()`.

## Plugin Registration

### Via entry_points (pyproject.toml)

```toml
[project.entry-points."whoosh_ng.plugins"]
my_plugin = "my_package.plugin:MyPlugin"
```

`PluginManager.load_plugins()` also scans the legacy `whoosh.*` groups, with a `DeprecationWarning`. See the [Plugin System Guide](plugins-advanced.md).

### Programmatic

```python
from whoosh.plugins.manager import PluginManager

manager = PluginManager()
manager.register(MyPlugin())   # calls register() then register_hooks()
manager.disable("my_plugin")
manager.enable("my_plugin")
```

## Plugin Lifecycle

```text
entry point discovered -> is_available() -> register(manager) -> register_hooks()
```

`enable()` and `disable()` only toggle the name in `list_enabled()`; a plugin is enabled as soon as it is registered.

## Plugin Dependencies

Plugins can declare `depends_on` and `conflicts_with`:

```python
class MyPlugin(Plugin):
    name = "my_plugin"
    version = "1.0.0"
    depends_on = ["whoosh_vector"]
    conflicts_with = ["other_plugin"]
```

`PluginManager.detect_conflicts(a, b)` and `validate_version(name, required)` are helpers you call yourself. The manager registers plugins in discovery order and does not reorder them from `depends_on`.

## Best Practices

1. **Keep plugins small**: One plugin, one responsibility
2. **Declare dependencies**: `depends_on` documents what your plugin needs
3. **Handle conflicts**: Check for existing registrations before adding
4. **Optional extras**: Override `is_available()` so discovery skips the plugin when the extra is missing
5. **Version your plugin**: Semver for compatibility checking

## Plugin System Guide

The `PluginManager` has registry support for datasources, vector providers, embeddings, and middleware. For full details on the modern plugin architecture, entry point groups, and deployment, see the [Plugin System Guide](plugins-advanced.md).

## See also

- [Plugin System](./plugins-advanced.md) — registration and discovery
- [Middleware & Plugin Pipeline](./middleware-pipeline.md) — pipeline hooks
- [Plugin Development](../examples/plugin-dev.md) — step-by-step tutorial
- [Plugins & Registry](../api/plugins.md) — full API reference
