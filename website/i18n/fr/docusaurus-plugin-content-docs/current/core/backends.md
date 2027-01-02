---
title: "Backends"
sidebar_position: 45
---

# Backends

:::caution Expérimental
`whoosh.backends` est expérimental : `create_in` et `open_dir` ne l'utilisent pas (ils passent par `whoosh.filedb.filestore`), et `SQLiteBackend` est incomplet : certaines de ses méthodes lèvent `NotImplementedError`. L'API peut changer sans période de dépréciation (voir [Stabilité](../stability.md)).
:::

`whoosh.backends` définit une classe abstraite `Backend` et quelques implémentations, enregistrées par nom dans `BackendRegistry`. Elles ne sont pas encore branchées sur `whoosh.index` : pour indexer et rechercher aujourd'hui, utilisez `create_in` / `open_dir`, qui stockent l'index sous forme de fichiers sur disque.

## Backends intégrés

| Nom dans le registre | Classe | Description |
|---------|-------|-------------|
| `file` | `FileBackend` | Stocke l'index comme fichiers sur disque (même stockage que `create_in`) |
| `sqlite` (après import de `whoosh.backends.sqlite`) | `SQLiteBackend` | Stocke l'index dans une base SQLite. Incomplet : `add_field`, `remove_field`, `delete_by_term` et `delete_by_query` lèvent `NotImplementedError` |
| `lmdb` | `LmdbBackend` | Backend LMDB (nécessite l'extra `lmdb`) |

`whoosh.backends.encryption` fournit aussi `KeyProvider` et `EncryptedStorage`, un wrapper léger qui applique le chiffrement que vous lui donnez (AES-GCM d'une bibliothèque de cryptographie, par exemple ; il n'y en a aucun par défaut) ; ce n'est pas un `Backend`, et `create_in` et `open_dir` ne s'en servent pas. Pour protéger un index au repos, chiffrez le volume qui le contient. Il n'existe pas de backend en mémoire : pour les tests, utilisez `RamStorage` de `whoosh.filedb.filestore`.

## Backend Fichier (défaut)

```python
from whoosh.fields import Schema, TEXT, ID
from whoosh.index import create_in

schema = Schema(id=ID(stored=True), body=TEXT)

# create_in stocke l'index sous forme de fichiers, comme FileBackend
ix = create_in("indexdir", schema)
```

`FileBackend` enveloppe le même stockage :

```python
from whoosh.backends import FileBackend

backend = FileBackend("indexdir", readonly=False)
ix = backend.create(schema)   # ou backend.open() pour un index existant
print(backend.exists())
```

## Backend SQLite

```python
from whoosh.backends.sqlite import SQLiteBackend

backend = SQLiteBackend("index.db")   # un chemin, ou ":memory:"
ix = backend.create(schema)
```

Étant incomplet, ne l'utilisez pas en production.

## Backend personnalisé

Créez un backend en dérivant `Backend`. Les méthodes abstraites sont `create(schema)`, `open(schema=None)` et `exists()` ; `startup()` et `shutdown()` sont des hooks async optionnels :

```python
from whoosh.backends import Backend

class MonBackend(Backend):
    name = "mon_backend"

    def create(self, schema):
        """Crée un nouvel index et retourne un Index."""
        ...

    def open(self, schema=None):
        """Ouvre un index existant et retourne un Index."""
        ...

    def exists(self) -> bool:
        """Indique si un index existe déjà."""
        ...
```

## Enregistrer un backend

```python
from whoosh.registry import BackendRegistry

BackendRegistry.register("mon_backend", MonBackend, "mon_package")
print(BackendRegistry.list_keys())
```

## Bonnes pratiques

1. **Stockage fichier pour la production** : le seul chemin branché sur `whoosh.index`
2. **Considérez `whoosh.backends` comme un aperçu** : épinglez la version mineure si vous l'expérimentez
3. **Stratégie de sauvegarde** : copiez le répertoire d'index quand aucun writer n'est actif
