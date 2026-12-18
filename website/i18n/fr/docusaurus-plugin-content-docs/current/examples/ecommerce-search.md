---
title: "Recherche e-commerce"
sidebar_position: 258
---

# Recherche e-commerce

Un petit catalogue de produits avec navigation à facettes (marque, tranches de
prix avec drill-down), statistiques de prix et histogramme mensuel des
arrivées. D'abord en Python, puis via le corps de `POST /search` de FastAPI.

> **Modules :** `whoosh_modern.searching.faceted`, `whoosh_modern.searching.aggregations`, `whoosh_fastapi`

## 1. Indexer le catalogue

```python
import datetime as dt

from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage

schema = Schema(
    sku=ID(stored=True, unique=True),
    name=TEXT(stored=True),
    brand=KEYWORD(stored=True),
    price=NUMERIC(int, stored=True, sortable=True),
    added=DATETIME(stored=True, sortable=True),
)
ix = RamStorage().create_index(schema)
products = [
    ("p1", "laptop pro", "acme", 900, dt.datetime(2024, 1, 5)),
    ("p2", "laptop air", "acme", 450, dt.datetime(2024, 1, 20)),
    ("p3", "laptop gamer", "zeta", 950, dt.datetime(2024, 3, 1)),
    ("p4", "laptop bag", "zeta", 40, dt.datetime(2024, 3, 15)),
    ("p5", "phone case", "acme", 15, dt.datetime(2024, 3, 20)),
]
with ix.writer() as w:
    for sku, name, brand, price, added in products:
        w.add_document(sku=sku, name=name, brand=brand, price=price, added=added)
```

`price` et `added` sont `sortable=True` : les agrégations les lisent dans des
colonnes.

## 2. Facettes et agrégations

```python
from whoosh import sorting
from whoosh_modern.searching.aggregations import aggregations_from_dict
from whoosh_modern.searching.faceted import faceted_search

facets = {
    "brand": sorting.FieldFacet("brand"),
    "price": sorting.RangeFacet("price", 0, 1000, 500),
}
aggs = aggregations_from_dict({
    "price": {"stats": {"field": "price"}},
    "per_month": {"date_histogram": {"field": "added", "interval": "month"}},
})

with ix.searcher() as searcher:
    res = faceted_search(searcher, "laptop", facets=facets, aggs=aggs)
    res.total                 # 4
    res.to_dict()["facets"]
    # {"brand": {"acme": 2, "zeta": 2}, "price": {"0..500": 2, "500..1000": 2}}
    res.aggregations["price"]
    # {"count": 4, "min": 40, "max": 950, "avg": 585.0, "sum": 2340}
```

## 3. Drill-down sur une tranche de prix

L'utilisateur clique sur `0..500` : le filtre utilise la clé affichée dans la
facette.

```python
with ix.searcher() as searcher:
    res = faceted_search(
        searcher, "laptop", facets=facets, filters={"price": "0..500"}, aggs=aggs
    )
    [hit["sku"] for hit in res.hits]   # ["p2", "p4"]
    res.facets["price"]                # {(0, 500): 2, (500, 1000): 2}
    res.facets["brand"]                # {"acme": 1, "zeta": 1}
    res.aggregations["price"]["max"]   # 450
    res.to_dict()["aggregations"]["per_month"]["buckets"]
    # [{"key": "2024-01-01T00:00:00", "doc_count": 1},
    #  {"key": "2024-03-01T00:00:00", "doc_count": 1}]
```

- La facette de prix garde ses autres tranches (`disjunctive=True`) : l'utilisateur
  peut changer de tranche ; les comptes de `brand` et les agrégations suivent
  le filtre.
- Une clé qui n'est pas une tranche (`"0..501"`) lève `ValueError`.

## 4. La même chose via FastAPI

```python
# app.py
from whoosh_fastapi import create_app

app = create_app(ix, prefix="/api/v1")
```

```bash
uvicorn app:app --port 8000
```

Les facettes de `facets` sont résolues depuis le schéma : `brand` compte les
termes, et `price` (numérique) utilise les plages par défaut de 100 de 0 à
1000, donc ses clés sont `"0..100"`, `"100..200"`... Un prix hors de ces
tranches n'est pas compté dans la facette ; configurez la facette (config de
`FacetManager` ou configuration de `SearchApplication`) pour couvrir votre
gamme de prix.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{
    "q": "laptop",
    "limit": 2,
    "facets": ["brand", "price"],
    "filters": {"price": "0..100"},
    "aggs": {
      "price": {"stats": {"field": "price"}},
      "per_month": {"date_histogram": {"field": "added", "interval": "month"}}
    }
  }'
```

```json
{
  "hits": [{"docnum": 3, "score": 2.0, "fields": {"sku": "p4", "name": "laptop bag", "brand": "zeta", "price": 40, "added": "2024-03-15T00:00:00"}}],
  "total": 1,
  "limit": 2,
  "offset": 0,
  "facets": {"brand": {"zeta": 1}, "price": {"0..100": 1, "400..500": 1, "900..1000": 2}},
  "aggregations": {
    "price": {"count": 1, "min": 40, "max": 40, "avg": 40.0, "sum": 40},
    "per_month": {"buckets": [{"key": "2024-03-01T00:00:00", "doc_count": 1}]}
  }
}
```

Un nom ou une clé invalide répond `400` :

```json
{"error": {"code": "invalid_facets", "message": "'0..500' is not a bucket of facet 'price'"}}
```

## Voir aussi

- [Facettes](../modern/facets.md)
- [Agrégations](../modern/aggregations.md)
- [Intégration FastAPI](fastapi-search.md)
