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

## Filtres

`filter` ne garde que les documents qui lui correspondent, et `mask` écarte les documents qui lui correspondent. Chacun accepte soit une seule requête, appliquée à tous les index, soit un dictionnaire nom d'index → requête, pour donner à chaque index son propre filtre :

```python
from whoosh.query import Term

results = searcher.search(
    "iphone",
    filter={"products": Term("in_stock", "yes")},  # docs n'est pas filtré
    mask={"docs": Term("status", "draft")},
)
```

Un index absent du dictionnaire n'est pas filtré. Un nom d'index inconnu lève `KeyError`. Une requête unique est appliquée telle quelle : un index qui n'a pas son champ ne renvoie aucun résultat.

## Résultats

Chaque `MultiHit` a `index`, `docnum`, `score` (fusionné), `raw_score`, `rank` (global, à partir de 0), `index_rank` et `fields` (copie des champs stockés, lisible après fermeture des searchers). `MultiResults` est itérable et a `counts`, `total`, `errors`, `fusion` et `to_dict()` (prêt pour JSON).

## Erreurs et parallélisme

- Par défaut (`on_error="collect"`), un index en échec n'arrête pas la recherche. Son exception est rangée dans `results.errors[nom]`, et les résultats des autres index sont renvoyés. `on_error="raise"` relève l'exception.
- `parallel=True` interroge les index en même temps, un thread chacun. Les résultats sont identiques à une exécution séquentielle.

## Explications et facettes

```python
results = multi.search("iphone", explain=True, facets=["brand"])
print(results[0].explanation)   # comment son index a calculé raw_score
print(results.facets)           # {"brand": {"acme": 3, "zeta": 1}}
```

- `explain=True` attache à chaque résultat l'[explication du score](../core/searching.md#expliquer-un-score) de son score brut, calculée dans son propre index. L'explication porte sur `raw_score`, pas sur le score fusionné. Elle coûte un parcours de matcher de plus par résultat : laissez-la désactivée pour les requêtes de production.
- `facets` compte les valeurs de chaque champ sur **tous** les documents trouvés, pas seulement sur les résultats renvoyés. Les comptes de tous les index sont additionnés. Un index sans ce champ n'entre pas dans ses comptes. Les valeurs sont triées par nombre, puis par valeur.
- `to_dict()` inclut les facettes et, quand elle existe, l'explication de chaque résultat.

## Champs par défaut d'une chaîne de requête

`SearchApplication.search()` et `HybridSearcher.search()` cherchent désormais une chaîne dans tous les champs `TEXT` du schéma, comme `MultiIndexSearcher`. Avant, ils ne cherchaient que dans le premier champ par ordre alphabétique. Les helpers sont dans `whoosh_modern.searching.parsing` :
- `default_search_fields(schema)` renvoie les champs `TEXT`, ou tous les champs indexés s'il n'y en a aucun.
- `parse_query(query, schema, fields=None)` analyse une chaîne sur ces champs et renvoie les objets requête tels quels.

## Search Hub

`SearchHub` (`whoosh_modern.searching.hub`) garde des index sous des noms, chacun avec un poids par défaut, et les regroupe en collections.

```python
from whoosh_modern.searching.hub import SearchHub

hub = SearchHub()
hub.register("products", products_ix, weight=2.0)
hub.register("tickets", tickets_app)
hub.auto_discover("indexes/")          # un index par sous-répertoire, nommé d'après lui
hub.create_collection("crm", ["customers", "orders", "tickets"])

hub.search("john doe", collection="crm")
hub.search("iphone", indexes=["products", "docs"], weights={"docs": 3.0})
hub.search("iphone")                    # tous les index enregistrés
```

- `register(name, target, weight=1.0, replace=False)`, `unregister(name)` (retire aussi l'index de ses collections), `names()`, `get(name)`, `weight(name)`.
- Le hub garde un searcher ouvert par index et par thread, rafraîchi quand l'index change, et un pool de threads pour les recherches `parallel`. `close()` les libère quand vous n'utilisez plus le hub (il reste utilisable : une recherche suivante les rouvre).
- `create_collection(name, members, replace=False)`, `delete_collection(name)`, `collections()`.
- `auto_discover(directory, weight=1.0)` ouvre chaque sous-répertoire contenant un index et l'enregistre sous le nom du sous-répertoire. Les noms déjà enregistrés sont ignorés, tout comme un index qui ne s'ouvre pas (l'erreur est journalisée). Les fichiers d'index utilisent pickle : ne l'utiliser que sur des répertoires de confiance.
- `search()` prend `collection` ou `indexes`, pas les deux ; sans eux, il interroge tous les index. `weights` remplace les poids enregistrés, et les autres arguments (`fusion`, `per_index_limit`, `fields`, `parallel`, `on_error`, `explain`, `facets`) sont transmis à `MultiIndexSearcher.search`.
- Un nom inconnu lève `KeyError`.

## API HTTP

`whoosh_fastapi.create_hub_app` expose un hub en HTTP (extra `api`) :

```python
import uvicorn
from whoosh_fastapi import create_hub_app

app = create_hub_app(hub, auth=require_api_key, max_limit=100, search_timeout=10.0)
uvicorn.run(app)
```

| Route | Description |
|---|---|
| `GET /api/v1/health` | `{"status": "ok"}`, sans authentification. |
| `GET /api/v1/indexes` | `{"indexes": {nom: poids}, "collections": {nom: [membres]}}`. |
| `POST /api/v1/multi-search` | Corps : `q`, `limit`, `fusion`, `indexes` ou `collection`, `weights`, `per_index_limit`, `explain`, `facets`. Réponse : `hits`, `total`, `counts`, `errors`, `facets`, `fusion`. |

```bash
curl -X POST localhost:8000/api/v1/multi-search \
  -H 'Content-Type: application/json' \
  -d '{"q": "iphone", "collection": "catalog", "facets": ["brand"], "limit": 20}'
```

- `auth` est une dépendance FastAPI appliquée à toutes les routes sauf `/health`, comme dans `create_app`.
- `limit` et `per_index_limit` doivent être entre 1 et `max_limit` ; une requête de plus de 1000 caractères, ou une `fusion` inconnue, donne HTTP 422.
- Les erreurs ont la forme `{"error": {"code", "message"}}` : 404 `unknown_index` (index ou collection inconnu), 400 `invalid_request` (`collection` avec `indexes`, poids négatif), 504 `search_timeout`.
- Un index en échec ne fait pas échouer la requête. `errors` donne son code d'erreur (`invalid_query`, `index_unavailable`, `index_locked`, `internal_error`) ; le détail ne va que dans le journal du serveur.
- En cas de dépassement du délai, le thread de recherche n'est pas interrompu : il se termine en arrière-plan.
