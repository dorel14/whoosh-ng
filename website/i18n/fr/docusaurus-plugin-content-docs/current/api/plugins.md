---
title: "API Plugins"
sidebar_position: 180
---

# API Plugins

Système de plugins et registres de providers. Voir [Plugins](../modern/plugins.md) et le [Guide Système de Plugins](../modern/plugins-advanced.md) pour l'usage.

## Plugin

```python
class whoosh.plugins.manager.Plugin(ABC)
```

Classe de base de tous les plugins. Bases spécialisées : `AnalyzerPlugin` et `QueryRewritePlugin` (`rewrite(query, searcher)`).

### Attributs

| Attribut | Description |
|----------|-------------|
| `name` | Nom unique |
| `version` | Version du plugin |
| `depends_on` | Noms des plugins requis (déclaratif) |
| `conflicts_with` | Noms des plugins en conflit, lus par `detect_conflicts()` |
| `priority` | Priorité déclarée (informative) |
| `middleware` | Chemins pointés des classes de middleware, utilisés par `get_middleware_chain()` |

### Méthodes

| Méthode | Rôle |
|---------|------|
| `is_available()` (classmethod) | `False` ignore le plugin (extra manquant) |
| `register(manager)` | Appelée à l'enregistrement (peut être async) |
| `register_hooks()` | Enregistre des hooks (optionnel) |

## PluginManager

```python
class whoosh.plugins.manager.PluginManager
```

`load_plugins()` est une méthode de classe qui remplit l'instance partagée `PluginManager.default` ; toutes les autres méthodes sont des méthodes d'instance.

| Méthode | Description |
|---------|-------------|
| `PluginManager.load_plugins(group=None, *, strict=False)` | Découvre les plugins du groupe `whoosh_ng.plugins`, plus les anciens groupes `whoosh.*` (dépréciés) |
| `register(plugin)` | Enregistre une instance de `Plugin` (appelle `register()` puis `register_hooks()`) ; `ValueError` si le nom existe déjà |
| `enable(name)` / `disable(name)` | Bascule le nom dans `list_enabled()` |
| `get(name)` | Retourne le plugin, ou lève `KeyError` |
| `list_plugins()` / `list_enabled()` | Noms des plugins enregistrés / activés |
| `validate_version(name, required)` | Compare la version du plugin à un minimum |
| `detect_conflicts(name1, name2)` | `True` si `name1` déclare `conflicts_with` `name2` |
| `get_middleware_chain()` | Construit une `MiddlewareChain` depuis les chemins `middleware` des plugins |
| `register_analyzer`, `register_datasource`, `register_vector_provider`, `register_middleware`, `register_embedding`, `register_query_rewriter` | Enregistrements nommés, avec les méthodes `get_*` et `list_*` correspondantes |

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()
print(PluginManager.default.list_plugins())
```

## Registre

```python
class whoosh.registry.base.Registry(name: str = "")
```

Registre générique.

| Méthode | Description |
|---------|-------------|
| `register(key, item, owner="")` | Enregistre un élément ; `KeyError` si `key` existe déjà |
| `get(key)` | Retourne l'élément, ou lève `KeyError` |
| `unregister(key)` | Supprime un élément (sans erreur s'il est absent) |
| `list_keys()` | Clés enregistrées |
| `owner(key)` | Propriétaire noté à l'enregistrement |

Instances prêtes à l'emploi dans `whoosh.registry` : `StorageRegistry`, `AnalyzerRegistry`, `RankingRegistry`, `SuggestRegistry`, `VectorRegistry`, `AutocompleteRegistry`, `BackendRegistry`.

```python
from whoosh.registry import VectorRegistry

VectorRegistry.register("my_vector", object(), "mon_app")
print(VectorRegistry.list_keys(), VectorRegistry.owner("my_vector"))
```

## Voir aussi

- [Développement de Plugins](../examples/plugin-dev.md) — tutoriel pas à pas
