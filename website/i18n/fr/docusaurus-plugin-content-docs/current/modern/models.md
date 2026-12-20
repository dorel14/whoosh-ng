---
title: "Modèles"
sidebar_position: 45
---

# Modèles

Whoosh-NG peut mapper automatiquement des modèles Python vers des champs `Schema` de Whoosh avec `ModelIndex` et `TypeMapper`. Cela couvre les dataclasses, les modèles Pydantic, SQLAlchemy, SQLModel, msgspec et les classes simples annotées.

> **Module :** `whoosh_modern.models`
> **Version :** 3.0.0

## ModelIndex

`ModelIndex` inspecte les annotations de type d'un modèle Python et construit automatiquement un `Schema` Whoosh.

```python
from dataclasses import dataclass
from whoosh_modern.models import ModelIndex

@dataclass
class Book:
    title: str
    count: int
    tag: str | None = None

idx = ModelIndex(Book)
schema = idx.schema
```

### Types de modèles pris en charge

| Type de modèle | Détection |
|----------------|-----------|
| Dataclass | `dataclasses.is_dataclass()` |
| Pydantic / HasFields | `isinstance(model, HasFields)` |
| SQLAlchemy | `hasattr(model, "__mapper__")` |
| Classe simple | `inspect.get_annotations()` |

### Mapping automatique des types

| Type Python | Champ Whoosh |
|-------------|--------------|
| `str` | `TEXT` |
| `int` / `float` | `NUMERIC` |
| `bool` | `BOOLEAN` |
| `datetime` / `date` | `DATETIME` |
| `Decimal` | `NUMERIC(int, decimal_places=2)` |
| `Enum` | `KEYWORD` |
| `bytes` | `KEYWORD` (encodé en hexadécimal) |
| `list[str]` | `KEYWORD` |
| `Optional[T]` | type mappé ou `STORED` |

### Détection du champ ID

`ModelIndex` détecte automatiquement le champ ID dans cet ordre :
1. `SearchOptions(id=True)` explicite
2. Champ nommé `id`, `ID` ou `_id`
3. Premier champ `str`

### Convertir des instances en documents

```python
doc = idx.to_whoosh_document(book_instance)
# {"title": "Whoosh-NG", "count": 42, "tag": "search"}
```

## SearchOptions et SearchField

Utilisez `SearchField` et `SearchOptions` pour remplacer les valeurs par défaut du mapping automatique :

```python
from whoosh_modern.models import SearchField, SearchOptions

class Book:
    title: str = SearchField(fulltext=True, stored=True, analyzer="Simple")
    count: int = SearchField(sortable=True)
    tags: list[str] = SearchField(multi=True)
```

Ou avec `Annotated` :

```python
from typing import Annotated
from whoosh_modern.models import SearchField

class Book:
    title: Annotated[str, SearchField(fulltext=True, stored=True)]
```

## TypeMapper

`TypeMapper` est le registre central qui associe types Python, valeurs d'exécution et noms de dtype aux types de champs Whoosh.

```python
from whoosh_modern.models import TypeMapper, SearchOptions

# Mapper un type Python
field = TypeMapper.map(str, SearchOptions(stored=True))

# Mapper une annotation (déballe Optional et Annotated)
field = TypeMapper.map_annotation(int | None)

# Mapper une valeur d'exécution
field = TypeMapper.map_value(42)

# Mapper un nom de dtype (pandas, polars, SQL, etc.)
field = TypeMapper.map_dtype("int64")
```

### Enregistrer des mappings personnalisés

```python
TypeMapper.register(MyType, lambda opt: TEXT(stored=opt.stored))
```

### Suggestion de type

`TypeMapper.suggest_type(current, usage)` recommande un type de champ Whoosh plus précis pour un champ `TEXT`, à partir de statistiques d'usage :

```python
suggestion = TypeMapper.suggest_type("TEXT", {
    "doc_count": 1000,
    "unique_values": 950,
    "is_id": True,
    "is_bool": False,
    "is_datetime": False,
})
# "ID" ou "KEYWORD" ou None
```

## Voir aussi

- [Schéma](/core/schema) — Concepts du schéma Whoosh
- [Auto-indexation](/modern/auto-indexing) — Découverte de schéma depuis les sources de données
- [Moteur de configuration](/modern/configuration-engine) — Surface de configuration typée
