---
title: "Recherche multi-index"
sidebar_position: 265
---

# Recherche multi-index

`MultiIndexSearcher` (`whoosh_modern.searching.multi`) exécute une requête sur plusieurs index, chacun avec son schéma et ses analyseurs, et fusionne les résultats en une seule liste classée. Une cible est un `Index` Whoosh ou une [`SearchApplication`](search-application.md).

```python
from whoosh_modern.searching.multi import MultiIndexSearcher

multi = MultiIndexSearcher({"products": products_ix, "docs": docs_ix, "tickets": tickets_app})
results = multi.search("iphone", limit=20, weights={"products": 2.0})

for hit in results:
    print(hit.index, hit.rank, hit.score, hit.raw_score, hit.fields)

results.counts   # {"products": 120, "docs": 45, "tickets": 3} : correspondances par index
results.total    # 168
```

## Requête

- Une **chaîne** est analysée séparément pour chaque index, sur tous ses champs `TEXT`. `fields={"docs": ["title"]}` restreint les champs d'un index.
- Un **objet requête** (`Term("name", "iphone")`) est utilisé tel quel. Un index sans ce champ ne renvoie simplement aucun résultat pour lui ; ce n'est pas une erreur.
- `indexes=["products", "docs"]` limite la recherche à certains index.

## Fusion

Les scores BM25 de deux index ne sont pas comparables : l'idf et la longueur moyenne des champs diffèrent d'un index à l'autre. `fusion=` choisit comment fusionner :

| `fusion` | Score | Quand |
|---|---|---|
| `"rrf"` (défaut) | `poids / (rrf_k + rang)`, le rang étant compté à partir de 1 dans chaque index | Tout mélange d'index, sans réglage |
| `"minmax"` | Scores de chaque index ramenés à `[0, 1]`, multipliés par le poids | Quand les écarts de score comptent |
| `"raw"` | Score brut multiplié par le poids | Seulement pour des index construits à l'identique |

`weights={"products": 2.0}` favorise un index (poids 1.0 par défaut). `rrf_k` (60 par défaut) se règle dans le constructeur. Les égalités sont départagées par le nom de l'index, puis par le rang dans l'index.

`limit` plafonne la liste fusionnée (None pour tout). `per_index_limit` fixe le nombre de résultats pris dans chaque index (par défaut `limit`).

## Résultats

Chaque `MultiHit` a `index`, `docnum`, `score` (fusionné), `raw_score`, `rank` (global, à partir de 0), `index_rank` et `fields` (copie des champs stockés, lisible après fermeture des searchers). `MultiResults` est itérable et a `counts`, `total`, `errors`, `fusion` et `to_dict()` (prêt pour JSON).

## Erreurs et parallélisme

- Par défaut (`on_error="collect"`), un index en échec n'arrête pas la recherche. Son exception est rangée dans `results.errors[nom]`, et les résultats des autres index sont renvoyés. `on_error="raise"` relève l'exception.
- `parallel=True` interroge les index en même temps, un thread chacun. Les résultats sont identiques à une exécution séquentielle.

## Champs par défaut d'une chaîne de requête

`SearchApplication.search()` et `HybridSearcher.search()` cherchent désormais une chaîne dans tous les champs `TEXT` du schéma, comme `MultiIndexSearcher`. Avant, ils ne cherchaient que dans le premier champ par ordre alphabétique. Les helpers sont dans `whoosh_modern.searching.parsing` :
- `default_search_fields(schema)` renvoie les champs `TEXT`, ou tous les champs indexés s'il n'y en a aucun.
- `parse_query(query, schema, fields=None)` analyse une chaîne sur ces champs et renvoie les objets requête tels quels.
