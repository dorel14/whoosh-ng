---
title: "Introspection d'index"
sidebar_position: 75
---

# Introspection d'index

Décrit un index sous forme de données simples : ses champs, ses statistiques et ses documents stockés, page par page. Le module est destiné aux outils qui affichent un index, comme Search Studio ou une page d'administration. Tout est en lecture seule et aucun score n'est calculé.

> **Module :** `whoosh_modern.introspection`

## API

| Fonction | Retourne | Comportement |
|---|---|---|
| `describe_schema(schema)` | `list[FieldInfo]` | Une entrée par champ, dans l'ordre du schéma, puis les champs dynamiques (glob). |
| `index_stats(index, top_terms=0)` | `IndexStats` | Nombres de documents et de segments, plus les statistiques de termes des champs texte indexés. |
| `browse(index, offset=0, limit=20)` | `DocumentPage` | Une page de documents stockés, dans l'ordre de l'index. Les documents supprimés sont ignorés. |

### FieldInfo

| Champ | Signification |
|---|---|
| `name` | Nom du champ, ou le glob (`"tag_*"`) pour un champ dynamique. |
| `type` | Nom de la classe du type de champ (`TEXT`, `NUMERIC`, `VECTOR`...). |
| `kind` | `text`, `numeric` (dates comprises), `boolean`, `vector`, `sparse`, `stored` (stocké seulement) ou `other`. |
| `indexed`, `stored`, `unique` | Interrogeable, renvoyé avec les résultats, clé unique. |
| `sortable` | Le champ a une colonne (tri et facettes rapides). |
| `scorable` | Les longueurs de champ sont conservées, donc BM25 peut le scorer. |
| `analyzer` | Nom de la classe de l'analyseur, ou `None`. |
| `dynamic` | `True` pour un champ glob. |
| `dimension` | Dimension d'un champ vectoriel dense, si elle est déclarée. |

Les champs `VECTOR` et `SPARSE` sont détectés par le nom de leur classe : décrire un schéma n'importe donc jamais numpy.

### IndexStats

- `doc_count`, `deleted_count` (supprimés mais pas encore fusionnés) et `segment_count`.
- `fields` : un `FieldStats` par champ texte indexé, dans l'ordre du schéma : `distinct_terms`, `total_terms` et `average_length` (seulement pour les champs scorables, sinon `None`), et `top_terms` sous forme de paires `(terme, fréquence)` quand `top_terms > 0`.
- Les champs numériques sont ignorés : ils indexent plusieurs termes par valeur, leurs comptes seraient trompeurs.
- Le comptage lit tout le dictionnaire de termes de chaque champ texte. Mettez le résultat en cache sur les gros index.

### DocumentPage

`total` (documents vivants), `offset`, et `documents`, une liste de `(docnum, champs stockés)`. `limit` doit être compris entre 1 et `MAX_PAGE` (1000) et `offset` ne doit pas être négatif, sinon une `ValueError` est levée. Atteindre une page parcourt les numéros de documents qui la précèdent, sans lire leurs champs stockés.

## Exemple

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.introspection import browse, describe_schema, index_stats

schema = Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True))
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(id="1", title="hello world")
    w.add_document(id="2", title="hello again")

for info in describe_schema(ix.schema):
    print(info.name, info.kind, info.stored)

stats = index_stats(ix, top_terms=3)
print(stats.doc_count, stats.fields[0].top_terms)

page = browse(ix, offset=0, limit=10)
print(page.total, page.documents)
```

## Champs dynamiques dans le cœur

`describe_schema` s'appuie sur la nouvelle méthode `Schema.glob_items()` du cœur, qui retourne les paires `(glob, objet champ)` des champs dynamiques, triées par glob.
