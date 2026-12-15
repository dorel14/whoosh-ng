---
title: "Reranking"
sidebar_position: 61
---

# Reranking

Module: `whoosh_modern.reranking`
Version: 4.0.0

Whoosh-NG peut re-scorer les résultats de recherche avec un reranker. Ce guide explique ce que fait le reranking, comment installer le reranker par défaut et l'intégrer à la recherche hybride. Il montre aussi comment écrire votre propre reranker.

## Qu'est-ce que le reranking ?

Une recherche se déroule en deux étapes :

1. **Première étape (recherche).** La recherche par mots-clés BM25, ou la recherche hybride BM25 + vectorielle, trouve rapidement une liste de documents candidats. Elle est rapide, mais elle examine la requête et chaque document séparément.
2. **Deuxième étape (reranking).** Un reranker lit ensemble la requête et chaque document candidat, et attribue un score de pertinence à chaque paire. Il comprend mieux le sens, donc l'ordre qu'il produit est généralement plus précis.

```
Requête ──► Première étape (BM25 / hybride) ──► N candidats ──► Reranker ──► meilleurs résultats
```

Le reranking est plus lent que la première étape, car le modèle s'exécute une fois par candidat. Utilisez-le sur quelques dizaines de candidats, pas sur tout l'index. Une configuration typique récupère 20 à 50 candidats et renvoie les 5 ou 10 meilleurs.

Utilisez le reranking quand :

- les résultats de la première étape contiennent la bonne réponse, mais pas en tête de liste ;
- les requêtes sont formulées en langage naturel et le vocabulaire des documents diffère de celui de la requête ;
- vous acceptez une latence supplémentaire par requête.

Évitez-le si vous avez besoin d'une latence minimale, ou si le classement de la première étape est déjà suffisant.

## Installation

Le reranker par défaut utilise le paquet `libembedding-ng` (nom d'import `libembedding`). Il fonctionne sur CPU et n'a pas besoin de PyTorch. Installez-le avec l'extra `libembedding` :

```bash
pip install whoosh-ng[libembedding]
```

Le modèle `BAAI/bge-reranker-base` est téléchargé lors du premier usage, puis mis en cache. Rien n'est chargé à l'import.

## Démarrage rapide

`LibEmbeddingReranker` score une liste de chaînes par rapport à une requête. `rerank()` renvoie les meilleurs résultats en premier :

```python
from whoosh_modern.reranking import LibEmbeddingReranker

docs = [
    "Sourdough bread needs a long, slow fermentation to develop flavour.",
    "Quick weeknight pasta with garlic, olive oil and chilli.",
    "How to proof yeast dough in a warm kitchen.",
]

with LibEmbeddingReranker() as reranker:
    results = reranker.rerank("how do I make bread rise", docs, top_k=2)

print(results)
# [(0, -2.3195...), (2, -2.7309...)]   <- (input_index, score), highest score first
for index, score in results:
    print(f"{score:.4f}", docs[index])
# -2.3195 Sourdough bread needs a long, slow fermentation to develop flavour.
# -2.7310 How to proof yeast dough in a warm kitchen.
```

`rerank()` renvoie une liste de tuples `(input_index, score)` :

- `input_index` est la position du document dans la liste que vous avez passée, ce qui permet de relier les résultats à vos propres données.
- `score` est un float. Plus il est élevé, plus le document est pertinent. Les valeurs du modèle par défaut sont des sorties brutes du modèle, elles peuvent donc être négatives ; ne les comparez qu'au sein d'un même appel.
- La liste est triée par score décroissant. En cas d'égalité, l'ordre d'entrée est conservé.
- `top_k` limite la sortie aux `k` meilleurs résultats. `None` (valeur par défaut) les garde tous.
- Une liste de documents vide renvoie `[]` sans charger le modèle.

Le bloc `with` ferme le modèle à la fin. Vous pouvez aussi appeler `reranker.close()` vous-même.

## Reranking des résultats de recherche hybride

Le reranking est particulièrement utile après une recherche hybride. `HybridSearcher` fusionne les résultats BM25 et vectoriels ; le reranker re-score ensuite les meilleurs candidats fusionnés.

Commencez par construire un index. Chaque document a besoin d'un champ `id` et d'un champ TEXT `content` stocké. Le reranker lit le texte dans `content` :

```python
import os

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.vector.numpy_provider import NumpyProvider

os.makedirs("recipes_index", exist_ok=True)
schema = fields.Schema(
    id=fields.ID(stored=True, unique=True),
    content=fields.TEXT(stored=True),
)
ix = create_in("recipes_index", schema)

articles = {
    "a1": "Sourdough bread needs a long, slow fermentation to develop flavour.",
    "a2": "Quick weeknight pasta with garlic, olive oil and chilli.",
    "a3": "How to proof yeast dough in a warm kitchen for a soft bread crumb.",
    "a4": "Baking bread at home: flour, water, salt and patience.",
    "a5": "Ten minute salad dressings for summer lunches.",
}
with ix.writer() as writer:
    for doc_id, text in articles.items():
        writer.add_document(id=doc_id, content=text)

# Les vecteurs viennent de votre modèle d'embeddings ; ces valeurs sont des exemples.
vectors = {
    "a1": [0.9, 0.1, 0.0],
    "a2": [0.0, 0.2, 0.9],
    "a3": [0.8, 0.3, 0.1],
    "a4": [0.7, 0.2, 0.2],
    "a5": [0.1, 0.9, 0.1],
}
provider = NumpyProvider()
provider.add(list(vectors.items()))
```

Créez ensuite le searcher avec un reranker et lancez une recherche :

```python
from whoosh_modern.reranking import LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher

with ix.searcher() as searcher, LibEmbeddingReranker() as reranker:
    hs = HybridSearcher(
        searcher,
        provider,
        id_field="id",
        reranker=reranker,
        rerank_field="content",
    )
    results = hs.search(
        "warm bread kitchen",
        query_vector=[1.0, 0.0, 0.0],  # embedding de la requête
        limit=5,
        rerank_top_n=20,
        vector_k=20,
    )
    for r in results:
        print(r.rank, r.doc_id, round(r.score, 3), r.fields["content"])
```

### Fonctionnement du nombre de candidats

- La fusion récupère `max(limit, rerank_top_n)` candidats depuis BM25. Avec `rerank_top_n=None` (valeur par défaut), le reranker voit `limit` candidats.
- `vector_k` n'est pas élargi automatiquement. Réglez-le au moins à `rerank_top_n` si vous voulez que la partie vectorielle fournisse autant de candidats que le reranker en voit.
- Les candidats sans texte dans `rerank_field` ne sont pas envoyés au reranker. Ils restent après les résultats reclassés, dans leur ordre de fusion.
- La liste finale est tronquée à `limit`.

### Ce qui change dans les résultats

- `score` est remplacé par le score du reranker pour les résultats reclassés. L'échelle est celle du reranker, pas celle du score fusionné.
- `rank` est recalculé : `0` est le meilleur résultat, puis `1`, et ainsi de suite.
- `bm25_score` et `vector_score` gardent leurs valeurs de la première étape. Utilisez-les pour comprendre pourquoi un document a été trouvé.

Réglez `rerank_top_n` au nombre de candidats que le reranker doit lire. Les résultats au-delà ne sont pas reclassés.

### Écarter les candidats faibles

Passez `rerank_min_score=<float>` à `search()` ou `explain()` pour écarter les candidats reclassés dont le score du reranker est inférieur à cette valeur. Les candidats non reclassés (sans texte dans `rerank_field`, ou au-delà de `rerank_top_n`) sont conservés. L'échelle des scores dépend du modèle : choisissez le seuil d'après des scores réels.

```python
results = hybrid.search("bread", vector, limit=10, rerank_top_n=30, rerank_min_score=0.0)
```

`HybridSearcher.search()` et `explain()` acceptent aussi `group="or"` et `fields=[...]` pour les requêtes texte (défaut : `"and"` sur tous les champs `TEXT`).

## Écrire votre propre reranker

Héritez de `BaseReranker` et implémentez `score()`. Cette méthode reçoit la requête et une séquence de textes de documents, et doit renvoyer un float par document, dans le même ordre que l'entrée. Plus la valeur est élevée, plus le document est pertinent.

`rerank()`, `top_k`, le tri et le gestionnaire de contexte viennent de la classe de base. Vous n'écrivez que `score()`.

Ce reranker jouet compte combien de mots distincts de la requête apparaissent dans chaque document :

```python
import re
from collections.abc import Sequence

from whoosh_modern.reranking import BaseReranker


class KeywordOverlapReranker(BaseReranker):
    """Score = number of distinct query words found in the document."""

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        query_words = set(re.findall(r"\w+", query.lower()))
        scores = []
        for doc in documents:
            doc_words = set(re.findall(r"\w+", doc.lower()))
            scores.append(float(len(query_words & doc_words)))
        return scores


with KeywordOverlapReranker() as reranker:
    docs = [
        "Quick weeknight pasta with garlic and chilli.",
        "Sourdough bread needs slow fermentation and a warm kitchen.",
        "Bread flour versus pastry flour: which one for bread?",
    ]
    print(reranker.rerank("warm bread kitchen", docs))
    # [(1, 3.0), (2, 1.0), (0, 0.0)]
    print(reranker.rerank("warm bread kitchen", docs, top_k=1))
    # [(1, 3.0)]
```

Règles pour `score()` :

- Renvoyez exactement `len(documents)` valeurs. `rerank()` lève `ValueError` sinon.
- Renvoyez des floats. Plus la valeur est élevée, plus le document est pertinent.
- Ne modifiez pas l'ordre de l'entrée : la classe de base relie les scores aux index d'entrée.

Si votre reranker détient des ressources, comme un modèle ou une connexion, redéfinissez `close()` pour les libérer. `close()` ne fait rien par défaut. Utiliser le reranker dans un bloc `with` appelle `close()` à la sortie.

Passez votre reranker à `HybridSearcher` exactement comme `LibEmbeddingReranker` :

```python
hs = HybridSearcher(searcher, provider, id_field="id", reranker=KeywordOverlapReranker())
```

## Conseils de performance

- **Gardez `rerank_top_n` petit.** Chaque candidat coûte un passage du modèle. Commencez par 20 à 50 et mesurez avant d'augmenter.
- **Utilisez `cache_size`.** `LibEmbeddingReranker` transmet les arguments nommés supplémentaires à `libembedding.Reranker`, dont `cache_size`. Réglez-le quand les mêmes paires requête/document sont scorées plusieurs fois.
- **Ajustez `threads` et `batch_size`.** `threads` fixe le nombre de threads CPU utilisés pour l'inférence. `batch_size` fixe le nombre de paires traitées par lot. Gardez les valeurs par défaut sauf si une mesure montre un gain.

```python
reranker = LibEmbeddingReranker(threads=4, batch_size=64, cache_size=1000)
```

- **Fonctionnement hors ligne avec un modèle pré-téléchargé.** Sur une machine sans accès internet, téléchargez le modèle une fois, puis utilisez `offline=True`. Pointez `cache_dir` vers le dossier qui contient le modèle :

```python
reranker = LibEmbeddingReranker(cache_dir="/opt/models/libembedding", offline=True)
```

- **Choisissez le modèle en connaissance de cause.** Le modèle par défaut est `BAAI/bge-reranker-base`. Passez un autre nom de modèle en premier argument de `LibEmbeddingReranker` si vous en avez un mieux adapté à votre langue ou à votre budget de latence.

## Voir aussi

- [Recherche vectorielle](./vector.md) — Providers vectoriels et recherche hybride
- [Embeddings](./embeddings.md) — Providers et modèles d'embeddings
- [Évaluation de la pertinence](./evaluation.md) — Mesurer nDCG, MRR et latence avec et sans reranker
