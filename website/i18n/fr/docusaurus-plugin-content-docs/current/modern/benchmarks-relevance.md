---
title: "Benchmarks de pertinence"
sidebar_position: 63
---

# Benchmarks de pertinence

La recherche hybride bat-elle BM25 ? Cette page donne des chiffres mesurés sur un jeu de données public, avec la méthode, le matériel et les limites. Tout se reproduit avec une commande.

> **Module :** `whoosh_modern.searching.hybrid` (script : `benchmark/hybrid_scifact_benchmark.py`)

## Résultats

Jeu de données : BEIR SciFact, 5 183 documents (titre + résumé), 300 requêtes de test avec de vrais jugements de pertinence. Les métriques viennent de [`whoosh_modern.evaluation`](evaluation.md). L'intervalle de confiance est un bootstrap apparié (10 000 rééchantillonnages des requêtes) sur la différence de nDCG@10 avec BM25. Gain / égalité / perte compte les requêtes où le nDCG@10 d'une méthode est supérieur, égal ou inférieur à celui de BM25.

| Méthode | nDCG@10 | Écart vs BM25 (IC 95 %) | MRR@10 | Rappel@100 | Gain / égalité / perte | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|---|
| BM25 | 0,650 | référence | 0,617 | 0,876 | référence | 18 / 32 |
| Dense (bge-small-en-v1.5) | 0,708 | +0,058 (+0,022 à +0,095) | 0,677 | 0,947 | 83 / 167 / 50 | 8 / 11 |
| Hybride RRF | 0,696 | +0,047 (+0,024 à +0,070) | 0,663 | 0,965 | 75 / 197 / 28 | 33 / 55 |
| Hybride pondéré | **0,717** | +0,067 (+0,043 à +0,091) | **0,690** | 0,947 | 77 / 204 / 19 | 36 / 57 |
| Hybride pondéré + reranker (bge-reranker-base, top 50) | 0,714 | +0,064 (+0,034 à +0,096) | 0,680 | 0,947 | 78 / 186 / 36 | 26 279 / 35 885 |
| SPLADE++ (ONNX), sparse seul | 0,709 | non calculé | 0,681 | 0,924 | non calculé | 156 / 251 |
| BM25 + SPLADE pondéré (meilleure fusion SPLADE) | 0,703 | non calculé | 0,674 | 0,917 | non calculé | 193 / 318 |

Coût de l'indexation, sur la même machine :

| Étape | Dense (bge-small-en-v1.5) | SPLADE++ (ONNX) |
|---|---|---|
| Encodage des 5 183 documents | 367 s (14 docs/s) | 3 336 s (1,6 docs/s) |
| Écriture de l'index Whoosh | 6 s | 26 s |

Lecture du tableau :

- La fusion hybride pondérée est la meilleure méthode ici : +0,067 de nDCG@10 sur BM25, et elle ne perd que sur 19 requêtes sur 300. L'intervalle exclut zéro.
- Le dense seul est presque aussi bon en nDCG@10 mais perd plus de requêtes (50). L'hybride pondéré garde les correspondances exactes de BM25 et ajoute les correspondances sémantiques.
- RRF a le meilleur rappel@100 (0,965) mais un nDCG@10 inférieur à la fusion pondérée sur ce jeu.
- Le reranker cross-encoder n'apporte rien par rapport à la fusion pondérée sur SciFact (0,714 contre 0,717), et il coûte environ 26 secondes par requête sur ce CPU (autant avec libembedding-ng qu'avec fastembed). Reranker les seuls candidats BM25 aide davantage : sur un échantillon de 20 requêtes, `bge-reranker-base` fait passer le nDCG@10 de BM25 de 0,70 à 0,80. Une fois que la fusion hybride a trouvé les documents pertinents, ce modèle a peu à corriger. Testez un reranker sur vos propres données, et préférez un GPU ou un modèle plus petit si la latence compte.
- Les lignes SPLADE sont recopiées de `benchmark/results/sparse_scifact.json` (une exécution séparée, même machine et mêmes requêtes, BM25 identique au chiffre ci-dessus). Elles n'ont pas de données par requête ici, donc pas d'intervalle. Voir [Recherche sparse](sparse-retrieval.md).

La latence inclut l'encodage de la requête et, pour la dernière méthode, le reranking. Les modèles sont chargés avant le début des mesures.

## Méthode

- Index : un index Whoosh avec un champ `TEXT` stocké (`titre + " " + texte`) et un `NumpyProvider` contenant les vecteurs des documents (recherche cosinus exacte).
- BM25 : OR des termes analysés de la requête, profondeur 100.
- Dense : `BAAI/bge-small-en-v1.5` via `LibEmbeddingProvider` (hors ligne, modèle en cache). Les requêtes portent le préfixe d'instruction BGE, pas les documents.
- Hybride : `HybridSearcher`, `alpha=0.5`, `rrf_k=60`, 100 candidats de chaque côté. Aucun réglage sur ce jeu de données.
- Reranker : `LibEmbeddingReranker` avec `BAAI/bge-reranker-base` sur les 50 meilleurs candidats fusionnés.
- Métriques et latence : `whoosh_modern.evaluation`, coupure à 100, nDCG@10 et MRR@10 calculés à partir des classements.

## Reproduire

```bash
python -m benchmark.hybrid_scifact_benchmark \
    --output benchmark/results/hybrid_scifact.json
```

Nécessite `libembedding-ng`, les modèles en cache et les fichiers SciFact dans `~/.cache/libembedding/datasets/beir-scifact/scifact`. Options : `--limit-docs N` pour un essai rapide, `--no-rerank` pour sauter le cross-encoder lent, `--rerank-top-n`, `--embedding-model`. Les chiffres bruts, avec tous les champs ci-dessus, sont dans `benchmark/results/hybrid_scifact.json`.

## Matériel

Windows 11, Intel64 Family 6 Model 126 (8 CPU logiques), Python 3.12.10, CPU seul (ONNX Runtime), pas de GPU.

## Réserves

- Un seul jeu de données. SciFact est de la vérification d'affirmations sur des résumés scientifiques : les résultats sur de la recherche produit, des tickets de support ou du code seront différents. Le résultat du reranker en particulier ne se généralise pas.
- Petit corpus (5 183 documents). La recherche dense est exacte ici ; avec des millions de documents, utilisez un fournisseur ANN et attendez-vous à une autre latence.
- Anglais uniquement. Rien n'a été mesuré en français ou dans d'autres langues.
- Les latences viennent d'un CPU de portable avec d'autres processus actifs : comparez les méthodes entre elles, pas avec d'autres machines.
- Les paramètres hybrides (`alpha`, `rrf_k`) sont les valeurs par défaut, non réglées. Un réglage sur un jeu de validation améliorerait probablement toutes les méthodes fusionnées.
