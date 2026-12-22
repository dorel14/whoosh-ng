---
title: "Développement de Plugins"
sidebar_position: 246
---

# Développement de plugins

Guide pour construire, enregistrer et tester des plugins Whoosh-NG.

## 1. Classe de base des Plugins

Tous les plugins héritent de `whoosh.plugins.manager.Plugin` :

```python
from whoosh.plugins.manager import Plugin

class MonPlugin(Plugin):
    name = "mon_plugin"
    version = "1.0.0"
    depends_on = []       # Autres plugins requis (déclaratif)
    conflicts_with = []   # Plugins en conflit (voir detect_conflicts)
    middleware = []       # Chemins pointés des classes de middleware

    def register(self, manager):
        """Appelée à l'enregistrement du plugin. Enregistrez vos providers ici."""
        manager.register_datasource("ma_source", object())

    def register_hooks(self):
        """Enregistre des hooks avec le décorateur hookimpl."""
        from whoosh.hooks import hookimpl, register_hook

        def on_search(request, response):
            pass

        register_hook("on_search", hookimpl(on_search))
```

## 2. Enregistrement d'un Plugin

### Enregistrement manuel

```python
from whoosh.plugins.manager import PluginManager

manager = PluginManager()
manager.register(MonPlugin())
```

### Découverte via entry points

Dans `pyproject.toml` :

```toml
[project]
name = "whoosh-ng-mon-plugin"

[project.entry-points."whoosh_ng.plugins"]
mon_plugin = "mon_package.plugin:MonPlugin"
```

Charger tous les plugins installés :

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()  # Analyse 'whoosh_ng.plugins' et les anciens groupes dépréciés
print(PluginManager.default.list_plugins())
```

## 3. Exemple de Plugin Provider

Un plugin provider enregistre une nouvelle implémentation dans un registre :

```python
from whoosh.plugins.manager import Plugin
from whoosh.registry import VectorRegistry

class MonProviderVectoriel:
    def search(self, query_vector, k=10):
        # Votre logique de similarité vectorielle
        return [{"doc_id": "1", "score": 0.95}]

class MonPluginVectoriel(Plugin):
    name = "mon_vecteur"
    version = "1.0.0"

    def register(self, manager):
        VectorRegistry.register("mon_vecteur", MonProviderVectoriel(), self.name)
```

## 4. Tester son Plugin

```python
from whoosh.plugins.manager import PluginManager

def test_register():
    manager = PluginManager()
    manager.register(MonPlugin())
    assert "mon_plugin" in manager.list_plugins()
    assert "mon_plugin" in manager.list_enabled()

def test_conflict_detection():
    class Autre(MonPlugin):
        name = "autre"
        conflicts_with = ["mon_plugin"]

    manager = PluginManager()
    manager.register(MonPlugin())
    manager.register(Autre())
    assert manager.detect_conflicts("autre", "mon_plugin")
```

## 5. `register()` asynchrone

`register()` peut être une coroutine ; le manager l'exécute jusqu'au bout :

```python
class PluginAsync(Plugin):
    name = "plugin_async"
    version = "1.0.0"

    async def register(self, manager):
        ...  # initialisation asynchrone
```

## 6. API du PluginManager

```python
manager = PluginManager()
manager.register(MonPlugin())

manager.disable("mon_plugin")
manager.enable("mon_plugin")

manager.list_plugins()   # Tous les enregistrés
manager.list_enabled()   # Plugins activés
plugin = manager.get("mon_plugin")
manager.validate_version("mon_plugin", "1.0.0")
```

## 7. Plugins intégrés

Whoosh-NG fournit cinq plugins, tous déclarés dans le groupe `whoosh_ng.plugins` : `whoosh_vector` (provider NumPy), `whoosh_autocomplete`, `whoosh_fastapi`, `whoosh_admin` et `whoosh_observability` (middleware Prometheus). Les trois derniers sont de fins wrappers dans `whoosh_modern.api_plugins`.

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()  # Charge automatiquement les entry points
# Ou manuellement :
from whoosh_modern.vector.plugin import VectorPlugin

manager = PluginManager()
manager.register(VectorPlugin())
```

## Voir aussi

- [Plugins](../modern/plugins.md) — guide d'utilisation
- [Système de Plugins](../modern/plugins-advanced.md) — enregistrement et découverte
- [API Plugins](../api/plugins.md) — référence complète de l'API
- [Middleware & Pipeline de Plugins](../modern/middleware-pipeline.md) — hooks du pipeline
