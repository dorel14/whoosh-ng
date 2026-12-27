---
title: "Recherche hybride"
sidebar_position: 61
---

# Recherche hybride

> **Module :** `whoosh_modern.searching.hybrid`, `whoosh_fastapi`

La recherche hybride lance une recherche par mots-clés (BM25) et une recherche vectorielle, puis fusionne les deux classements en un seul. Les mots-clés trouvent les termes exacts, les noms et les codes ; les vecteurs trouvent les documents qui disent la même chose avec d'autres mots. Ensemble, ils couvrent les deux cas.

```
requête ──► recherche BM25 ───────┐
                                  ├─► fusion (weighted ou rrf) ──► [reranker] ──► résultats
requête ──► embedding ──► recherche vectorielle ┘
```

## Depuis Python

`SearchApplication.hybrid_search()` a besoin d'un fournisseur de vecteurs. Elle calcule l'embedding de la requête si un fournisseur d'embedding est configuré, ou prend votre propre `query_vector`.

```yaml
vector:
  provider: numpy          # rempli avec les embeddings stockés au build()

embedding:
  provider: fastembed
  model: BAAI/bge-small-en-v1.5
  source_field: content
  target_field: embedding
```

```python
from whoosh_modern import SearchApplication

app = SearchApplication(source=source, storage=storage, config=config)
app.build()

results = app.hybrid_search("python search", limit=5, alpha=0.4, method="weighted")
for r in results:
    print(r.rank, r.doc_id, r.score, r.bm25_score, r.vector_score)
```

`bm25_score` et `vector_score` valent `0.0` quand cette recherche n'a pas trouvé le document, ce qui n'est pas un vrai score nul. `r.channels` fait la différence : il associe à chaque étape qui a réellement noté le document un `ChannelScore(score, rank)`. Clés : `lexical`, `vector` et `sparse` quand cette recherche a trouvé le document, `fusion` toujours (score et rang fusionnés), et `rerank` quand le reranker l'a noté (`r.score` est alors le score du reranker ; le score fusionné reste dans `channels["fusion"]`). En HTTP, chaque résultat porte les mêmes données dans `"channels": {"lexical": {"score": 1.82, "rank": 0}, ...}`.

| Option | Rôle |
|---|---|
| `limit` | Nombre de résultats fusionnés. |
| `method` | `"weighted"` (défaut) : `alpha * bm25 + (1 - alpha) * vector` sur des scores normalisés min-max (une liste qui n'a pas renvoyé le document ajoute 0 ; quand tous les scores d'une liste sont égaux, chacun compte 1). `"rrf"` : Reciprocal Rank Fusion, `sum(1 / (k + rang))`, qui ignore l'échelle des scores. |
| `alpha` | Poids du score texte en mode `"weighted"`, de 0 (vecteur seul) à 1 (BM25 seul). |
| `rrf_k` | Constante `k` de RRF (60 par défaut). |
| `fields`, `group` | Champs cherchés par les termes sans préfixe, et combinaison `"and"` / `"or"` des termes. |
| `expand` | Étend la requête texte, si un bloc `query_expansion` est configuré. La recherche vectorielle garde la requête d'origine. |
| `query_vector` | Votre propre vecteur de requête, à la place de l'embedding de la requête. |

`filter` et `mask` restreignent aussi la voie vectorielle. La voie vectorielle renvoie les `vector_k` documents les plus proches parmi ceux que le `filter` accepte et que le `mask` n'exclut pas : un filtre très sélectif (un client, une conversation) ne demande donc pas d'augmenter `vector_k`. Avec une colonne VECTOR, la restriction s'applique avant la sélection des plus proches voisins. Un fournisseur vectoriel externe ne voit pas le filtre : on lui demande plus de résultats jusqu'à ce que `vector_k` d'entre eux passent, ou qu'il n'ait plus de documents.

Pour re-scorer les meilleurs candidats hybrides avec un cross-encoder, construisez un `HybridSearcher` avec un `reranker`, puis utilisez `rerank_top_n` et `rerank_min_score` ; voir [Reranking](./reranking.md). `SearchApplication(reranker=...)` ou un bloc de configuration `reranking:` le fait pour `hybrid_search()` : voir [Reranking](./reranking.md).

Le reranker lit la requête sous forme de texte. Si vous passez à `HybridSearcher.search()` un objet `Query` déjà analysé, passez aussi le texte d'origine de l'utilisateur avec `rerank_query=`. Sinon, le reranker reçoit les termes de la requête séparés par des espaces, sans les mots vides, l'ordre des mots ni les formes non racinisées.

### Expliquer les résultats

`app.hybrid_search_explained(query, **options)` prend les mêmes arguments et renvoie des paires `(HybridResult, SearchExplanation)` en une seule passe de recherche. Chaque `SearchExplanation` contient le score et le rang texte (BM25), l'arbre de score BM25F, le score et le rang vectoriel, la fusion avec la part de chaque liste, et l'étape du reranker s'il y en a eu un. `to_dict()` donne des données JSON simples. Pour expliquer un seul document, utilisez `HybridSearcher.explain()` (voir [Recherche vectorielle](./vector.md)).

### Pagination

`hybrid_search(..., offset=n)` et `hybrid_search_explained(..., offset=n)` sautent les `n` premiers résultats fusionnés. Les rangs restent globaux : le premier résultat de la page 2 a le rang `n`. Pour la recherche vectorielle seule, voir `SearchApplication.vector_search()` dans [SearchApplication](./search-application.md).

Chaque `HybridResult` a aussi `docnum` : le numéro du document dans le searcher qui a fait la recherche, ou `None` quand le document n'est pas dans l'index lexical. Il permet de retrouver le document (champs stockés, termes trouvés) tant que l'index ne change pas.

## Via HTTP

Passez l'application construite à `create_app()` : la route `POST {prefix}/hybrid-search` apparaît. Sans `application=`, la route n'existe pas (404) et rien d'autre ne change.

```python
from whoosh_fastapi import create_app

api = create_app(app.index, application=app, auth=require_token)
```

La route se comporte comme `/search` pour `auth`, `max_limit`, `search_timeout` et `metrics`.

### Requête

| Champ | Type | Défaut | Remarques |
|---|---|---|---|
| `q` | chaîne | obligatoire | Non vide, 1000 caractères au plus. |
| `query_vector` | liste de flottants | aucun | Obligatoire si l'application n'a pas de fournisseur d'embedding. |
| `limit` | entier | 10 | Entre 1 et `max_limit`. |
| `alpha` | flottant | 0.5 | Entre 0 et 1. |
| `method` | `"weighted"` ou `"rrf"` | `"weighted"` | |
| `fields` | liste de chaînes | tous les champs TEXT | Chacun doit être un champ indexé du schéma. |
| `group` | `"and"` ou `"or"` | `"and"` | |
| `expand` | booléen ou null | null | Null suit la valeur par défaut configurée. |
| `explain` | booléen | false | Joint l'explication complète à chaque résultat. |
| `rerank` | booléen ou null | null | Null rerank si l'application a un reranker ; `false` l'ignore ; `true` en exige un. |
| `rerank_top_n` | entier | `top_n` de la config | Supérieur à 0. Candidats fusionnés envoyés au reranker. |
| `offset` | entier | 0 | Au moins 0. Résultats fusionnés à sauter ; la réponse le renvoie. |
| `rerank_min_score` | flottant | `min_score` de la config | Écarte les résultats reranqués dont le score est inférieur. |

```bash
curl -X POST http://localhost:8000/api/v1/hybrid-search \
  -H "Content-Type: application/json" \
  -d '{"q": "python search", "limit": 2, "method": "rrf", "explain": true}'
```

### Réponse

```json
{
  "hits": [
    {
      "id": "doc1",
      "score": 0.0327,
      "rank": 0,
      "bm25_score": 1.82,
      "vector_score": 1.0,
      "channels": {
        "lexical": {"score": 1.82, "rank": 0},
        "vector": {"score": 1.0, "rank": 0},
        "fusion": {"score": 0.0327, "rank": 0}
      },
      "fields": {"id": "doc1", "title": "python search"},
      "explanation": {
        "query": "python search",
        "doc_id": "doc1",
        "score": 0.0327,
        "rank": 0,
        "lexical": {"score": 1.82, "rank": 0},
        "vector": {"score": 1.0, "rank": 0},
        "fusion": {
          "method": "rrf",
          "score": 0.0327,
          "lexical_part": 0.0164,
          "vector_part": 0.0164,
          "params": {"rrf_k": 60}
        },
        "rerank": null,
        "lexical_tree": {"...": "arbre de score BM25F"}
      }
    }
  ],
  "total": 1,
  "limit": 2,
  "offset": 0,
  "method": "rrf"
}
```

`score` est le score fusionné et `rank` commence à 0. Un résultat trouvé par une seule liste a un score de 0 et aucun rang (`null`) dans l'explication de l'autre liste. En mode `"weighted"`, `fusion` donne aussi `lexical_norm`, `vector_norm`, et dans `params` la valeur d'`alpha` et les bornes de normalisation. `rerank` vaut `null` tant qu'aucun reranker n'a tourné ; sinon il indique si le résultat a été reranqué, son rang et son score fusionnés, et le score final du reranker. Voir [Reranking](./reranking.md).

### Erreurs

Les erreurs ont la forme `{"error": {"code": ..., "message": ...}}`, sauf les erreurs de validation (`{"detail": ...}` de FastAPI).

| Statut | Code | Cause |
|---|---|---|
| 422 | (detail) | `q` vide, `method` invalide, `rerank_top_n` inférieur ou égal à 0, `rerank` non booléen, `alpha` hors de `[0, 1]`, `group` invalide, `limit` hors de `1..max_limit`, `query_vector` ou `fields` vide, champ inconnu ou non indexé. |
| 400 | `vector_search_unavailable` | L'application n'a pas de fournisseur de vecteurs. |
| 400 | `rerank_unavailable` | `rerank` vaut true et l'application n'a pas de reranker. |
| 400 | `query_vector_required` | Pas de `query_vector`, et l'application n'a pas de fournisseur d'embedding. |
| 400 | `invalid_request` | La recherche a refusé la requête, par exemple un `query_vector` de mauvaise taille. |
| 400 | `query_too_costly` | `create_app(..., query_limits=QueryLimits())` est défini et la requête dépasse une limite. |
| 503 | `index_unavailable` | L'application n'est pas construite. |
| 504 | `search_timeout` | La recherche a dépassé `search_timeout`. La recherche texte s'arrête à l'échéance (vérifiée aussi après l'embedding de la requête) : le thread ne continue pas inutilement ; la recherche vectorielle et un embedding déjà lancés vont à leur terme. |
| 500 | `internal_error` | Erreur inattendue (journalisée, jamais renvoyée). |

## BM25 ou hybride

L'avantage de l'hybride dépend des données et du modèle d'embedding : mesurez-le sur vos propres requêtes avec l'[évaluation de pertinence](./evaluation.md). Un exemple mesuré se trouve dans `benchmark/results/sparse_scifact.json` : BEIR SciFact, BM25 contre SPLADE et la fusion des deux (un modèle parcimonieux appris, pas un modèle dense ; voir [Recherche parcimonieuse](./sparse-retrieval.md)). Reproduisez-le avec `benchmark/sparse_scifact_benchmark.py`. Le script de comparaison BM25 + vecteurs denses est `benchmark/hybrid_search_benchmark.py`.

## Voir aussi

- [Recherche vectorielle](./vector.md) : fournisseurs de vecteurs et `HybridSearcher`
- [Reranking](./reranking.md) : re-scorer les candidats fusionnés
- [Search Application](./search-application.md) : l'application qui porte les fournisseurs
- [Exemple FastAPI](/examples/fastapi-search) : les autres routes de l'application HTTP
