---
title: "API Backends"
sidebar_position: 185
---

# API Backends

:::caution Expérimental
`whoosh.backends` est expérimental : `create_in` et `open_dir` ne l'utilisent pas, et `SQLiteBackend` est incomplet. L'API peut changer sans période de dépréciation (voir [Stabilité](../stability.md)).
:::

Module : `whoosh.backends`. Guide : [Backends](../core/backends.md).

## Backend (ABC)

```python
class whoosh.backends.abc.Backend
```

Classe de base abstraite. Une sous-classe définit un `name` et implémente :

| Méthode | Description |
|---|---|
| `create(schema) -> Index` | Crée un index vide (abstraite) |
| `open(schema=None) -> Index` | Ouvre un index existant ; `schema` remplace le schéma stocké. Lève `EmptyIndexError` s'il n'y en a pas (abstraite) |
| `exists() -> bool` | Indique si un index non vide existe (abstraite) |
| `destroy()` | Supprime l'index ; lève `NotImplementedError` si elle n'est pas redéfinie |
| `async startup()`, `async shutdown()` | Points d'accroche facultatifs, sans effet par défaut |

## FileBackend

```python
class whoosh.backends.file.FileBackend(path, readonly=False, supports_mmap=True)
```

Nom dans le registre : `file`. Stocke l'index sous forme de fichiers dans `path`, avec le même `FileStorage` que `create_in`.

```python
from whoosh.backends import FileBackend

backend = FileBackend("indexdir")
ix = backend.create(schema) if not backend.exists() else backend.open()
```

## LmdbBackend

```python
class whoosh.backends.lmdb.LmdbBackend(path, readonly=False, map_size=1 << 30)
```

Nom dans le registre : `lmdb`. Nécessite l'extra `lmdb`.

## SQLiteBackend

```python
class whoosh.backends.sqlite.SQLiteBackend(path)
```

Nom dans le registre : `sqlite`, enregistré à l'import de `whoosh.backends.sqlite`. `path` est un chemin de fichier ou `":memory:"`. Incomplet : `add_field`, `remove_field`, `delete_by_term` et `delete_by_query` lèvent `NotImplementedError`. Ne pas l'utiliser en production.

## BackendRegistry

```python
class whoosh.registry.BackendRegistry
```

```python
from whoosh.registry import BackendRegistry

BackendRegistry.register("my_backend", MyBackend, "my_package")
backend_class = BackendRegistry.get("my_backend")
```

Il n'existe pas de backend en mémoire : pour les tests, utilisez `RamStorage` de `whoosh.filedb.filestore`.
