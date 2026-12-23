---
title: "Intégration FastAPI"
sidebar_position: 255
---

# Intégration FastAPI

Un service FastAPI complet exposant la recherche Whoosh-NG via HTTP.

## 1. Installation

```bash
pip install "whoosh-ng[api]" fastapi uvicorn
```

## 2. Créer l'index

```python
# setup_index.py
import json
from whoosh import index
from whoosh.fields import Schema, TEXT, ID

schema = Schema(
    id=ID(stored=True, unique=True),
    title=TEXT(stored=True),
    content=TEXT,
)

ix = index.create_in("docs_index", schema)

with ix.writer() as w:
    for doc in json.load(open("documents.json")):
        w.add_document(
            id=doc["id"],
            title=doc["title"],
            content=doc["content"],
        )
    w.commit()
```

## 3. Service REST

```python
# main.py
from fastapi import FastAPI, Query
from typing import Optional
from whoosh import index
from whoosh.qparser import QueryParser
from whoosh_fastapi import create_app

ix = index.open_dir("docs_index")

# Option A: Utiliser l'aide
app = create_app(ix, prefix="/api/v1")

# Option B: endpoints manuels
# app = FastAPI(title="Document Search API", version="1.0.0")
#
# @app.get("/api/v1/health")
# async def health():
#     return {"status": "ok"}
#
# @app.post("/api/v1/search")
# async def search(q: str = Query(...), limit: int = 10):
#     with ix.searcher() as s:
#         parser = QueryParser("content", ix.schema)
#         results = s.search(parser.parse(q), limit=limit)
#         return {"hits": [dict(h) for h in results], "total": len(results)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

## 4. Démarrer le serveur

```bash
uvicorn main:app --reload --port 8000
```

## 5. Tester l'API

```bash
# Vérification de santé
curl http://localhost:8000/api/v1/health

# Recherche
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "python recherche"}'

# Get document by ID
curl http://localhost:8000/api/v1/documents/doc1

# Autocomplétion
curl "http://localhost:8000/api/v1/autocomplete?q=py"
```

### Pagination et explication du score

`POST /search` accepte aussi `offset` (résultats à ignorer, de `0` à `10000`, sinon HTTP 422 ; `0` par défaut) et `explain` (`false` par défaut). Avec `explain: true`, chaque résultat reçoit une clé `explanation` qui contient `SearchExplanation.to_dict()` : termes de la requête après analyse, arbre de score BM25F et rang. Une page profonde coûte `offset + limit` résultats.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "python recherche", "limit": 5, "offset": 5, "explain": true}'
```

### Combinaison des termes et champs cherchés

`POST /search` accepte aussi `group` (`"and"` par défaut : tous les termes doivent correspondre ; `"or"` : un seul terme suffit, plus de termes correspondants donnent un meilleur score) et `fields` (champs où cherchent les termes sans préfixe ; par défaut tous les champs `TEXT`). Un `group` invalide ou un champ absent du schéma renvoie HTTP 422.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "red shoes", "group": "or", "fields": ["title"]}'
```

## 6. Indexation en lot

```python
# Ajouter à main.py pour l'indexation dynamique
from fastapi import FastAPI
from whoosh.writing import BufferedWriter

@app.post("/api/v1/index")
async def index_docs(docs: list[dict]):
    with BufferedWriter(ix, period=30, limit=50) as w:
        for doc in docs:
            w.add_document(**doc)
    return {"indexed": len(docs)}
```

## 6b. Facettes et agrégations dans le corps de recherche

`POST /search` accepte quatre clés optionnelles. Sans `facets`, `filters` ni
`aggs`, la réponse est la réponse simple, avec `facets` et `aggregations` à
`null`.

| Clé | Comportement |
|---|---|
| `facets` | Liste de noms de facettes à compter : champs du schéma, ou facette découverte selon le type du champ (les champs numériques donnent des plages de 100 de 0 à 1000) |
| `filters` | Nom de facette -> valeur sélectionnée ou liste de valeurs (OU). Une tranche de plage est désignée par sa clé dans la réponse, comme `"0..100"` |
| `disjunctive` | `true` par défaut : une facette filtrée est comptée sans son propre filtre |
| `aggs` | Agrégations en JSON, voir [Agrégations](../modern/aggregations.md#depuis-json). Calculées sur la requête et tous les filtres |

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"q": "laptop", "limit": 2, "facets": ["brand"],
       "filters": {"brand": "acme"},
       "aggs": {"price": {"stats": {"field": "price"}}}}'
```

La réponse ajoute `facets` (nom -> valeur -> compte) et `aggregations`.
`offset` ne concerne que les résultats. Un nom de facette ou de filtre inconnu,
un filtre qui n'est pas une tranche, ou une agrégation invalide répond
`400 {"error": {"code": "invalid_facets", "message": ...}}`. Voir
l'[exemple e-commerce](ecommerce-search.md) pour un cas complet.

## 6c. Tri et limites de requête

`POST /search` accepte `sort`, une liste comme `[{"field": "price", "reverse": false}]`. Seuls les champs triables sont permis (422 sinon). Cela marche aussi avec les facettes.

`create_app(..., query_limits=None)` : désactivé par défaut. Passez `QueryLimits()` (voir [SearchApplication](../modern/search-application.md)) et `/search` (simple et à facettes) ainsi que `/hybrid-search` répondent `400 {"error": {"code": "query_too_costly", ...}}` pour une requête qui dépasse une limite, comme un joker en début de terme.

```python
from whoosh_fastapi import create_app
from whoosh_modern.searching.parsing import QueryLimits

api = create_app(ix, query_limits=QueryLimits())
```

## Points clés

- `create_app()` de `whoosh_fastapi` fournit les endpoints `/health`, `/search` et `/autocomplete`.
- Tous les appels bloquants s'exécutent hors boucle d'événements via `run_sync`.
- Chaque thread de travail garde un searcher ouvert (`whoosh.searching.thread_local.ThreadLocalSearchers`, exposé dans `app.state.searchers`), rafraîchi quand l'index change et fermé à l'arrêt. Un searcher n'est pas thread-safe, il n'est donc jamais partagé entre threads. Sous Windows, appelez `app.state.searchers.close()` avant de supprimer le dossier de l'index si l'application n'est pas arrêtée ; après `close()`, l'application ne peut plus chercher (`RuntimeError`).
- Utilisez `BufferedWriter` pour l'indexation en masse.
- `create_app(index, application=app)` monte aussi `POST /hybrid-search` (fusion BM25 + vecteurs avec explication par résultat) ; voir [Recherche hybride](/modern/hybrid-search).
- `WhooshFastAPI` classe offre une enregistrement par endpoint pour les intégrations personnalisées.

## Sécurité

Ni l'API REST ni l'interface d'administration ne sont authentifiées par défaut.

```python
from fastapi import Header, HTTPException
from whoosh_fastapi import create_app
from whoosh_admin import create_admin_app

def require_token(authorization: str = Header(default="")) -> None:
    if authorization != "Bearer s3cret":
        raise HTTPException(status_code=401)

api = create_app(ix, auth=require_token, max_limit=50)       # /health reste ouvert
admin = create_admin_app(ix, auth=require_token, allow_write=False)
```

- `auth` : dépendance FastAPI appliquée à toutes les routes (sauf `/health` pour l'API). `create_admin_app` émet un `UserWarning` si elle est absente.
- `allow_write` : les endpoints d'administration qui modifient l'état (synonymes) répondent `403` sauf si `allow_write=True`.
- `max_limit` (100 par défaut) : un `limit` hors de `1..max_limit` ou une requête de plus de 1000 caractères renvoie `422`.
- `search_timeout` (`10.0` s par défaut, `None` désactive) : la recherche s'exécute dans un thread sous un `TimeLimitCollector` ; à l'expiration l'API répond `504` (pas de résultats partiels).
- Les erreurs de recherche/suggestion ont la forme `{"error": {"code", "message"}}` : `400 invalid_query`, `503 index_unavailable` / `index_locked`, `504 search_timeout`, `500 internal_error` (détails journalisés, jamais renvoyés).
- Écoutez sur `127.0.0.1` (`uvicorn app:api --host 127.0.0.1`) sauf si un reverse proxy contrôle l'accès.
