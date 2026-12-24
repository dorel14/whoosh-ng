---
title: "Agrégations"
sidebar_position: 66
---

# Agrégations

`aggregate()` calcule des métriques (min, max, moyenne, somme, comptage,
statistiques, nombre de valeurs distinctes) et des buckets (termes, plages,
histogrammes, histogrammes de dates) sur tous les documents qui correspondent
à une requête. Les buckets peuvent contenir des sous-agrégations. Utilisez-les
pour des tableaux de bord et de l'analyse au-dessus d'une recherche ; pour de
simples comptages avec filtres de navigation, voir [Facettes](facets.md).

> **Module :** `whoosh_modern.searching.aggregations`

## `aggregate(searcher, query, aggs)`

| Argument | Comportement |
|---|---|
| `searcher` | Un `Searcher` Whoosh |
| `query` | Une chaîne de requête (analysée sur tous les champs `TEXT`) ou une `Query` |
| `aggs` | Dictionnaire nom -> spécification d'agrégation |

La fonction renvoie un dict nom -> résultat. Chaque spécification est une
dataclass figée.

| Spécification | Paramètres | Résultat |
|---|---|---|
| `Metric(field, op)` | `op` dans `METRICS` : `min`, `max`, `avg`, `sum`, `count`, `stats`, `cardinality` | `{"value": ...}` (`None` si aucun document n'a de valeur) |
| `Metric(field, "stats")` | | `{"count", "min", "max", "avg", "sum"}` (`count` vaut 0 et le reste `None` si vide) |
| `Terms(field, size=10, aggs={})` | `size=None` garde tous les buckets | `{"buckets": [...]}`, du plus fréquent au moins fréquent (égalités départagées par la clé en texte) |
| `Range(field, ranges, aggs={})` | `ranges` : tuple de `(from, to)`, `from <= valeur < to`, `None` laisse un côté ouvert | `{"buckets": [...]}` dans l'ordre donné |
| `Histogram(field, interval, aggs={})` | `interval` > 0 | `{"buckets": [...]}` clés = borne inférieure, ordre croissant |
| `DateHistogram(field, interval, aggs={})` | voir ci-dessous | `{"buckets": [...]}` clés = date de début, ordre croissant |

`count` compte les documents qui ont une valeur ; `cardinality` compte les
valeurs distinctes.

```python
import datetime as dt

from whoosh.fields import DATETIME, ID, KEYWORD, NUMERIC, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.searching.aggregations import (
    DateHistogram, Histogram, Metric, Range, Terms, aggregate,
)

schema = Schema(
    sku=ID(stored=True, unique=True),
    name=TEXT(stored=True),
    brand=KEYWORD(stored=True),
    price=NUMERIC(int, sortable=True),
    rating=NUMERIC(float, sortable=True),
    added=DATETIME(sortable=True),
)
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(sku="p1", name="laptop pro", brand="acme", price=900,
                   rating=4.5, added=dt.datetime(2024, 1, 5))
    w.add_document(sku="p2", name="laptop air", brand="acme", price=450,
                   rating=4.0, added=dt.datetime(2024, 1, 20))
    w.add_document(sku="p3", name="laptop gamer", brand="zeta", price=1500,
                   added=dt.datetime(2024, 3, 1))
    w.add_document(sku="p4", name="laptop bag", brand="zeta", price=40,
                   rating=3.0, added=dt.datetime(2025, 6, 1))

with ix.searcher() as s:
    out = aggregate(s, "laptop", {
        "price": Metric("price", "stats"),
        "brands": Terms("brand", aggs={"avg": Metric("price", "avg")}),
        "bands": Range("price", ((None, 100), (100, 1000), (1000, None))),
        "h": Histogram("price", 500),
        "per_year": DateHistogram("added", "year"),
    })

out["price"]   # {"count": 4, "min": 40, "max": 1500, "avg": 722.5, "sum": 2890}
out["brands"]["buckets"][0]
# {"key": "acme", "doc_count": 2, "avg": {"value": 675.0}}
```

## Depuis JSON

`aggregations_from_dict(spec)` construit les specs à partir de données simples,
dans une forme proche d'Elasticsearch : chaque nom désigne un type et ses
paramètres, plus un `aggs` optionnel pour les sous-agrégations d'une agrégation
de buckets.

```python
from whoosh_modern.searching.aggregations import (
    aggregate, aggregations_from_dict, to_json,
)

aggs = aggregations_from_dict({
    "avg_price": {"avg": {"field": "price"}},
    "brands": {"terms": {"field": "brand", "size": 5},
               "aggs": {"top": {"max": {"field": "price"}}}},
    "bands": {"range": {"field": "price", "ranges": [[None, 100], {"from": 100}]}},
    "steps": {"histogram": {"field": "price", "interval": 500}},
    "months": {"date_histogram": {"field": "added", "interval": "month"}},
})
with ix.searcher() as s:
    out = to_json(aggregate(s, "laptop", aggs))
```

| Type | Paramètres |
|---|---|
| `min`, `max`, `avg`, `sum`, `count`, `stats`, `cardinality` | `field` |
| `terms` | `field`, `size` (défaut `10`, `null` garde tout) |
| `range` | `field`, `ranges` : liste de `[from, to]` ou `{"from", "to"}` ; `null` laisse un côté ouvert |
| `histogram` | `field`, `interval` (nombre) |
| `date_histogram` | `field`, `interval` : unité calendaire (`day`, `week`, `month`, `quarter`, `year`) ou nombre de secondes |

- Les bornes de plage données en chaînes de date ISO deviennent des datetimes.
- Seuls `terms`, `range`, `histogram` et `date_histogram` acceptent `aggs`.
- Une entrée mal formée (pas un objet, zéro ou plusieurs types, `field`
  manquant, type inconnu, `size`, `interval` ou `ranges` invalide) lève
  `ValueError` en nommant l'agrégation.

`to_json(value)` convertit un résultat en données prêtes pour JSON : les
datetimes et dates deviennent des chaînes ISO, les tuples des listes, les clés
du texte, et les flottants non finis `None`. `FacetedResults.to_dict()`
l'applique pour vous.

## Résultats des buckets

Chaque bucket est `{"key": ..., "doc_count": n, <nom>: <sous-résultat>, ...}` :
les sous-agrégations données dans `aggs` apparaissent sous leur propre nom, et
sont calculées uniquement sur les documents du bucket. Les sous-agrégations
peuvent elles aussi être des buckets :

```python
aggregate(s, "laptop", {
    "brands": Terms("brand", aggs={"years": DateHistogram("added", "year")}),
})
```

Les buckets de `Range` portent aussi `"from"` et `"to"` (les bornes telles que
données, `None` si ouvertes). Leur clé est `"début..fin"` avec `*` pour un côté
ouvert, par exemple `"*..100"`, `"100..1000"`, `"1000..*"`. Les bornes de dates
sont écrites au format ISO.

Avec `Histogram("price", 500)`, la valeur 900 tombe dans le bucket de clé `500`
(`floor(valeur / interval) * interval`).

## Intervalles de dates

`DateHistogram.interval` vaut l'une de ces valeurs :

| Valeur | Début du bucket |
|---|---|
| `"day"` | Minuit du jour |
| `"week"` | Minuit du lundi de la semaine |
| `"month"` | Premier jour du mois |
| `"quarter"` | Premier jour de janvier, avril, juillet ou octobre |
| `"year"` | 1er janvier |
| `timedelta` | Buckets de largeur fixe comptés depuis le 1970-01-01 (doit être positif) |

## Prérequis sur les champs

- Les nombres et les dates sont lus dans la colonne du champ : déclarez le
  champ avec `sortable=True`. `stored=True` fonctionne aussi, en solution de
  repli plus lente (lecture des champs stockés).
- `Terms` sur un champ texte, mot-clé ou ID lit les postings : tout champ
  indexé convient. Un mot-clé multivalué (`tags="new sale"`) place le document
  dans un bucket par terme. `Terms` sur un champ numérique lit sa colonne.
- Les documents sans valeur sont ignorés, pas comptés comme 0 : ils sont
  absents de `count`, `avg`, `min`, `max`, des buckets et des statistiques.
- `min`, `max`, `count` et `cardinality` fonctionnent aussi sur les dates.
  `sum` et `avg` sur des dates lèvent `ValueError`.

## Erreurs

| Erreur | Cause |
|---|---|
| `ValueError` | Champ inconnu ; champ sans colonne ni `stored=True` alors que des valeurs sont nécessaires ; `sum`/`avg` sur des dates ; spécification invalide (`op` hors de `METRICS`, `interval <= 0`, intervalle calendaire inconnu, `timedelta` non positif) |
| `TypeError` | Une agrégation qui n'est ni `Metric`, `Terms`, `Range`, `Histogram` ni `DateHistogram` (par exemple la chaîne `"min"`) |

## Performances

Sur 100 000 documents, cinq agrégations (stats, avg, terms avec un avg imbriqué,
histogramme, histogramme de dates par mois) ont pris environ 750 ms sur tous
les documents et 350 ms sur une requête correspondant à environ 33 000
documents (une seule machine, valeurs indicatives). Les colonnes sont chargées
une fois par champ et partagées par toutes les agrégations d'un appel.

## Correctif du cœur : champs numériques triables

Les agrégations s'appuient sur les colonnes numériques triables, et deux
défauts y sont corrigés : `NUMERIC(float, sortable=True)` levait
`struct.error` dès le premier document, et une valeur `default` explicite sur
un champ entier triable (par exemple `default=-1`) n'était pas convertie. Les
deux cas fonctionnent désormais.
