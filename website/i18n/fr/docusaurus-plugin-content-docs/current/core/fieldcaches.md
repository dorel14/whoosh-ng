---
title: "Field Caches"
sidebar_position: 16
---

# Caches de champs

Whoosh 2.x pré-calculait l'ordre des documents dans des *field caches*
(`whoosh.filedb.fieldcache`). Ce module n'existe plus, pas plus que
`set_caching_policy()` et `FieldCachingPolicy`.

Le tri et les facettes lisent désormais des données de *colonnes* écrites à
l'indexation. Pour trier ou facetter sur un champ, déclarez-le
`sortable=True` dans le schéma :

```python
from whoosh import fields

schema = fields.Schema(title=fields.TEXT(stored=True), price=fields.NUMERIC(sortable=True))
```

Les colonnes sont stockées dans le segment de l'index : rien à générer, à
mettre en cache ou à expirer au moment de la recherche.

## Voir aussi

- [Tri](/core/sorting) — Facettes et clés de tri
- [API : sorting](../api/sorting) — Référence du tri et des facettes
