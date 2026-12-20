---
title: "Plugins"
sidebar_position: 50
---

# Plugins

Whoosh-NG utilise une architecture à plugins pour garder le core léger tout en permettant des fonctionnalités avancées. Les plugins sont chargés via des entry points et gérés par le `PluginManager`.

## Architecture des plugins

```text
PluginManager
    ├── load_plugins()           # Auto-découvrir depuis les entry points (classmethod)
    ├── register(plugin)         # Enregistrement manuel d'une instance de Plugin
    ├── enable(name)             # Activer un plugin
    ├── disable(name)            # Désactiver un plugin
    ├── get(name)                # Récupérer un plugin
    └── list_plugins()           # Lister tous les plugins
```

## Plugins intégrés

| Nom du plugin | Package | Description |
|--------|---------|-------------|
| `whoosh_vector` | `whoosh_modern.vector` | Enregistre le fournisseur vectoriel NumPy (HNSW et Faiss sont des fournisseurs distincts) |
| `whoosh_autocomplete` | `whoosh_modern.autocomplete` | Autocomplétion par edge n-gram |
| `whoosh_fastapi` | `whoosh_fastapi` | Factory d'app FastAPI |
| `whoosh_observability` | `whoosh.middleware.metrics` | Middleware Prometheus |
| `whoosh_admin` | `whoosh_admin` | Interface d'administration |

Les cinq sont déclarés dans le groupe d'entry points `whoosh_ng.plugins` ; les wrappers FastAPI, admin et observabilité se trouvent dans `whoosh_modern.api_plugins`.

## Créer un plugin

Tout plugin hérite de `whoosh.plugins.manager.Plugin`. Il définit `name` et `version` et implémente `register()` :

```python
from whoosh.plugins.manager import Plugin, PluginManager

class MonPlugin(Plugin):
    name = "mon_plugin"
    version = "1.0.0"
    depends_on: list[str] = []      # déclaratif, non résolu par le manager
    conflicts_with: list[str] = []  # utilisé par detect_conflicts()
    middleware: list[str] = []      # chemins pointés, voir get_middleware_chain()

    @classmethod
    def is_available(cls) -> bool:
        """Retourner False pour ignorer le plugin si un extra optionnel manque."""
        return True

    def register(self, manager: PluginManager) -> None:
        """Appelé une fois à l'enregistrement du plugin."""
        manager.register_vector_provider("mon_provider", object())

    def register_hooks(self) -> None:
        """Optionnel : enregistrer des hooks d'événements."""
```

Il n'existe pas de cycle `setup()` / `teardown()` / `on_startup()` : tout se passe dans `register()` et `register_hooks()`.

## Enregistrement de plugin

### Via entry_points (pyproject.toml)

```toml
[project.entry-points."whoosh_ng.plugins"]
mon_plugin = "mon_package.plugin:MonPlugin"
```

`PluginManager.load_plugins()` analyse aussi les anciens groupes `whoosh.*`, avec un `DeprecationWarning`. Voir le [Guide Système de Plugins](plugins-advanced.md).

### Programmatique

```python
from whoosh.plugins.manager import PluginManager

manager = PluginManager()
manager.register(MonPlugin())   # appelle register() puis register_hooks()
manager.disable("mon_plugin")
manager.enable("mon_plugin")
```

## Cycle de vie d'un plugin

```text
entry point découvert -> is_available() -> register(manager) -> register_hooks()
```

`enable()` et `disable()` ne font que basculer le nom dans `list_enabled()` ; un plugin est activé dès son enregistrement.

## Dépendances entre plugins

Un plugin peut déclarer `depends_on` et `conflicts_with` :

```python
class MonPlugin(Plugin):
    name = "mon_plugin"
    version = "1.0.0"
    depends_on = ["whoosh_vector"]
    conflicts_with = ["autre_plugin"]
```

`PluginManager.detect_conflicts(a, b)` et `validate_version(name, required)` sont des aides à appeler soi-même. Le manager enregistre les plugins dans l'ordre de découverte et ne les réordonne pas d'après `depends_on`.

## Bonnes pratiques

1. **Un plugin, une responsabilité** : gardez les plugins petits et focalisés
2. **Déclarez les dépendances** : `depends_on` documente ce dont votre plugin a besoin
3. **Extras optionnels** : surchargez `is_available()` pour que la découverte ignore le plugin si l'extra manque

## Guide Système de Plugins

Le `PluginManager` gère des registres pour les sources de données, les fournisseurs de vecteurs, les embeddings et les middlewares. Pour plus de détails sur l'architecture moderne des plugins, les groupes d'entry points et le déploiement, consultez le [Guide Système de Plugins](plugins-advanced.md).

## Voir aussi

- [Système de Plugins](./plugins-advanced.md) — enregistrement et découverte
- [Middleware & Pipeline de Plugins](./middleware-pipeline.md) — hooks du pipeline
- [Développement de Plugins](../examples/plugin-dev.md) — tutoriel pas à pas
- [API Plugins](../api/plugins.md) — référence complète de l'API
