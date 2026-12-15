---
title: "Facettes"
sidebar_position: 65
---

# Facettes

Whoosh-NG fournit un `FacetManager` moderne qui découvre automatiquement les
champs facettables d'un `Schema` Whoosh et accepte des surcharges manuelles.
Toutes les facettes produites sont de véritables instances `FacetType` du
coeur, utilisables directement comme argument `groupedby=` de
`searcher.search()`.

> **Module :** `whoosh_modern.facets`
> **Version :** 3.0.0

## Démarrage rapide

```python
from whoosh.fields import Schema, TEXT, NUMERIC, DATETIME
from whoosh_modern.facets import FacetManager

schema = Schema(
    title=TEXT(stored=True),
    category=TEXT(sortable=True),
    price=NUMERIC(),
    published=DATETIME(),
)

manager = FacetManager(schema)
facets = manager.get_facets()

# Utilisation directe dans une recherche
with ix.searcher() as searcher:
    results = searcher.search("query", groupedby=facets)
```

## Règles de découverte automatique

`FacetManager` inspecte le type de chaque champ et propose une facette par
défaut :

| Type de champ Whoosh | Facette produite |
|----------------------|------------------|
| `TEXT`, `KEYWORD`, `BOOLEAN`, `ID` | `TermsFacet` |
| `NUMERIC` | `RangeFacet` |
| `DATETIME` | `DateRangeFacet` |

Valeurs par défaut :
- `TermsFacet` utilise `limit=100`
- `RangeFacet` va de `0` à `1000` avec `gap=100`
- `DateRangeFacet` va du `1970-01-01` au `2100-01-01` avec `gap=365 days`

## TermsFacet

`TermsFacet` est une fine sous-classe de `whoosh.sorting.FieldFacet` du coeur
qui accepte les arguments nommés historiques `limit` et `name` par
compatibilité ascendante.

```python
from whoosh_modern.facets import TermsFacet

facet = TermsFacet("category", limit=50, name="Category")
```

## Surcharges manuelles

```python
manager.set_manual_override("price", {
    "type": "range",
    "start": 0,
    "end": 1000,
    "gap": 100,
})

manager.set_manual_override("category", {
    "type": "terms",
    "limit": 50,
})
```

Les surcharges manuelles priment sur les facettes découvertes automatiquement.

## Inspection

```python
manager.is_facetable("category")          # True
config = manager.get_facet_config("category")  # {"type": "terms", "limit": 50}
all_configs = manager.get_all_facet_configs()
stats = manager.get_facet_stats()
# {
#   "total_fields": 4,
#   "auto_discovered_facets": 2,
#   "manual_overrides": 1,
#   "total_facets_configured": 3,
#   "facet_fields": ["category", "price", ...]
# }
```

## Config du constructeur et champs configurés

Le mapping `config` passé à `FacetManager(schema, config=...)` est appliqué
comme surcharges manuelles (il était auparavant ignoré) :

```python
import datetime as dt

manager = FacetManager(
    schema,
    config={
        "published": {
            "type": "date_range",
            "start": dt.datetime(2024, 1, 1),
            "end": dt.datetime(2026, 1, 1),
            "gap": dt.timedelta(days=366),
        }
    },
)
```

Quand les facettes sont construites depuis une `WhooshNGConfig`
(`FacetEngine`), le type de champ configuré détermine le type de facette : les
champs numériques donnent `range`, les champs datetime donnent `date_range`, et
tout autre type donne `terms`.

## Recherche à facettes

`faceted_search` exécute une requête, la restreint avec les valeurs de facettes
sélectionnées (drill-down) et compte les valeurs de chaque facette demandée sur
**tous** les documents correspondants, pas seulement sur les résultats
retournés.

> **Module :** `whoosh_modern.searching.faceted`

Les exemples utilisent ces documents (`sku`, `name`, `brand`, `kind`, `price`) :

| sku | name | brand | kind | price |
|-----|------|-------|------|-------|
| p1 | laptop pro | acme | pc | 900 |
| p2 | laptop air | acme | pc | 450 |
| p3 | laptop gamer | zeta | pc | 1500 |
| p4 | laptop bag | zeta | bag | 40 |
| p5 | phone case | acme | case | 15 |

```python
from whoosh_modern.searching.faceted import faceted_search

with ix.searcher() as searcher:
    res = faceted_search(
        searcher, "laptop", facets=["brand", "kind"], limit=1
    )
    len(res.hits)   # 1 : seulement les `limit` meilleurs résultats
    res.total       # 4 : documents correspondant à la requête et à tous les filtres
    res.facets
    # {"brand": {"acme": 2, "zeta": 2}, "kind": {"pc": 3, "bag": 1}}
```

| Paramètre | Comportement |
|-----------|--------------|
| `searcher` | Un `Searcher` Whoosh. |
| `query` | Une chaîne de requête (analysée sur chaque champ `TEXT`) ou une `Query`. |
| `facets` | Noms de facettes (champs du schéma, ou facettes configurées dans `facet_manager`) ou mapping nom -> objet facette du coeur. Défaut `()`. |
| `filters` | Nom de facette -> valeur sélectionnée, ou liste de valeurs. Défaut `None`. |
| `facet_manager` | `FacetManager` optionnel qui résout les noms de facettes. |
| `disjunctive` | Défaut `True`, voir ci-dessous. |
| `limit` | Nombre maximal de résultats, défaut `10` ; `None` pour tous. Les décomptes couvrent toujours tous les documents correspondants. |
| `aggs` | Agrégations optionnelles (nom -> objet, voir [Agrégations](aggregations.md)), calculées sur les documents correspondant à la requête **et à tous les filtres**. Défaut `None`. |
| `**kwargs` | Transmis à `Searcher.search` (`sortedby`, `terms`...). |

Avec `SearchApplication` (après `build()`), `app.faceted_search(query, ...)`
prend les mêmes arguments, sauf `searcher` et `facet_manager`. Les noms sont
résolus avec `app.facet_manager`, construit à la première utilisation : les
champs marqués `faceted` dans la configuration utilisent leur facette
configurée, les autres utilisent la facette découverte automatiquement selon
leur type.

```python
res = app.faceted_search("laptop", facets=["brand"], filters={"brand": "zeta"})
res.facets  # {"brand": {"acme": 2, "zeta": 2}}
```

### Filtres

Une valeur de filtre est un terme du champ pour une facette de champ, ou une
clé de tranche pour une facette de plage, donnée sous forme de tuple `(0, 100)`
ou de clé JSON `"0..100"` (la forme que renvoient `to_dict()` et l'API HTTP).
Une liste de valeurs pour un même
filtre est combinée par OU ; des filtres différents sont combinés par ET. Un
filtre sur un nom absent de `facets` filtre sur ce champ sans le compter.

```python
from whoosh import sorting

with ix.searcher() as searcher:
    # Valeur unique
    res = faceted_search(searcher, "laptop", facets=["brand"], filters={"kind": "pc"})
    res.facets["brand"]   # {"acme": 2, "zeta": 1}
    res.filters           # {"kind": ["pc"]}

    # Plusieurs valeurs : pc OU bag
    res = faceted_search(searcher, "laptop", facets=["brand"], filters={"kind": ["pc", "bag"]})
    res.total             # 4

    # Tranche de plage : la clé est le tuple (début, fin)
    price = sorting.RangeFacet("price", 0, 2000, 500)
    res = faceted_search(searcher, "laptop", facets={"price": price})
    res.facets["price"]   # {(0, 500): 2, (500, 1000): 1, (1500, 2000): 1}
    res = faceted_search(
        searcher,
        "laptop",
        facets={"price": price, "brand": sorting.FieldFacet("brand")},
        filters={"price": (0, 500)},
    )
    res.facets["brand"]   # {"acme": 1, "zeta": 1}
```

### Décompte disjonctif

Par défaut (`disjunctive=True`), une facette filtrée est comptée sans son
propre filtre, ce qui laisse ses autres valeurs sélectionnables (comme la liste
« marque » d'une boutique). Les autres facettes sont comptées avec tous les
filtres. Avec `disjunctive=False`, toutes les facettes sont comptées avec tous
les filtres.

```python
faceted_search(searcher, "laptop", facets=["kind"], filters={"kind": "pc"})
# facets["kind"] == {"pc": 3, "bag": 1}

faceted_search(
    searcher, "laptop", facets=["kind"], filters={"kind": "pc"}, disjunctive=False
)
# facets["kind"] == {"pc": 3}
```

### Résultats

`FacetedResults` contient :

- `hits` : les `limit` meilleurs résultats, du meilleur au moins bon.
- `total` : documents correspondant à la requête et à tous les filtres.
- `results` : les `Results` Whoosh de la requête filtrée.
- `facets` : nom de facette -> valeur -> compte. Les valeurs sont triées par
  compte décroissant, puis par valeur ; les facettes de plage sont indexées par
  `(début, fin)`.
- `filters` : les filtres appliqués, sous la forme nom -> liste de valeurs.
- `aggregations` : résultats de `aggs`, nom -> résultat (`{}` si aucune demandée).

`to_dict()` retourne des données prêtes pour JSON avec `total`, `hits`
(`docnum`, `score`, `fields`), `facets`, `filters` et `aggregations`. Les clés de plage
`(début, fin)` deviennent `"début..fin"` et les dates utilisent le format ISO
(les résultats d'agrégation passent par `to_json`, voir
[Agrégations](aggregations.md#depuis-json)).

```python
import json

data = res.to_dict()
json.dumps(data)
```

### Agrégations à côté des facettes

```python
from whoosh_modern.searching.aggregations import aggregations_from_dict

aggs = aggregations_from_dict({"price": {"stats": {"field": "price"}}})
with ix.searcher() as searcher:
    res = faceted_search(
        searcher, "laptop", facets=["brand"], filters={"brand": "zeta"}, aggs=aggs
    )
    res.facets["brand"]            # {"acme": 2, "zeta": 2} (disjonctif)
    res.aggregations["price"]      # stats des 2 laptops zeta
```

Les agrégations suivent toujours la requête et **tous** les filtres, quelle que
soit la valeur de `disjunctive`. Un exemple complet est dans
l'[exemple e-commerce](../examples/ecommerce-search.md).

### Erreurs

- `ValueError` : un nom de facette ou de filtre n'est ni une facette
  configurée ni un champ du schéma, ou une valeur de filtre de plage n'est pas
  une tranche de sa facette.
- `TypeError` : `groupedby` est passé (`faceted_search` compte ses facettes
  lui-même).

## Voir aussi

- [Storage Providers](/modern/storage-providers) — Persistance des index à facettes
- [Provider Integration](/modern/provider-integration) — Guide du pipeline complet
