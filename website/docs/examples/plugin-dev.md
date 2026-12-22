---
title: "Plugin Development"
sidebar_position: 246
---

# Plugin Development

Guide to building, registering, and testing custom Whoosh-NG plugins.

## 1. Plugin Base Class

All plugins inherit from `whoosh.plugins.manager.Plugin`:

```python
from whoosh.plugins.manager import Plugin

class MyPlugin(Plugin):
    name = "my_plugin"
    version = "1.0.0"
    depends_on = []       # Other plugins this requires (declarative)
    conflicts_with = []   # Plugins that conflict (see detect_conflicts)
    middleware = []       # Dotted paths of middleware classes

    def register(self, manager):
        """Called when the plugin is registered. Register your providers here."""
        manager.register_datasource("my_source", object())

    def register_hooks(self):
        """Register hooks using the hookimpl decorator."""
        from whoosh.hooks import hookimpl, register_hook

        def on_search(request, response):
            pass

        register_hook("on_search", hookimpl(on_search))
```

## 2. Registering a Plugin

### Manual Registration

```python
from whoosh.plugins.manager import PluginManager

manager = PluginManager()
manager.register(MyPlugin())
```

### Auto-Discovery via Entry Points

In `pyproject.toml`:

```toml
[project]
name = "whoosh-ng-my-plugin"

[project.entry-points."whoosh_ng.plugins"]
my_plugin = "my_package.plugin:MyPlugin"
```

Auto-load all installed plugins:

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()  # Scans 'whoosh_ng.plugins' and the deprecated legacy groups
print(PluginManager.default.list_plugins())
```

## 3. Provider Plugin Example

A provider plugin registers a new implementation in a registry:

```python
from whoosh.plugins.manager import Plugin
from whoosh.registry import VectorRegistry

class MyVectorProvider:
    def search(self, query_vector, k=10):
        # Your vector similarity logic
        return [{"doc_id": "1", "score": 0.95}]

class MyVectorPlugin(Plugin):
    name = "my_vector"
    version = "1.0.0"

    def register(self, manager):
        VectorRegistry.register("my_vector", MyVectorProvider(), self.name)
```

## 4. Testing Your Plugin

```python
from whoosh.plugins.manager import PluginManager

def test_register():
    manager = PluginManager()
    manager.register(MyPlugin())
    assert "my_plugin" in manager.list_plugins()
    assert "my_plugin" in manager.list_enabled()

def test_conflict_detection():
    class Other(MyPlugin):
        name = "other"
        conflicts_with = ["my_plugin"]

    manager = PluginManager()
    manager.register(MyPlugin())
    manager.register(Other())
    assert manager.detect_conflicts("other", "my_plugin")
```

## 5. Async `register()`

`register()` may be a coroutine function; the manager runs it to completion:

```python
class AsyncPlugin(Plugin):
    name = "async_plugin"
    version = "1.0.0"

    async def register(self, manager):
        ...  # async initialisation
```

## 6. Plugin Manager API

```python
manager = PluginManager()
manager.register(MyPlugin())

manager.disable("my_plugin")
manager.enable("my_plugin")

manager.list_plugins()   # All registered
manager.list_enabled()   # Enabled plugins
plugin = manager.get("my_plugin")
manager.validate_version("my_plugin", "1.0.0")
```

## 7. Built-in Plugins

Whoosh-NG ships five plugins, all declared in the `whoosh_ng.plugins` group: `whoosh_vector` (NumPy provider), `whoosh_autocomplete`, `whoosh_fastapi`, `whoosh_admin` and `whoosh_observability` (Prometheus middleware). The last three are thin wrappers in `whoosh_modern.api_plugins`.

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()  # Auto-loads entry points
# Or manually:
from whoosh_modern.vector.plugin import VectorPlugin

manager = PluginManager()
manager.register(VectorPlugin())
```

## See also

- [Plugins](../modern/plugins.md) — usage guide
- [Plugin System](../modern/plugins-advanced.md) — registration and discovery
- [Plugins & Registry](../api/plugins.md) — full API reference
- [Middleware & Plugin Pipeline](../modern/middleware-pipeline.md) — pipeline hooks
