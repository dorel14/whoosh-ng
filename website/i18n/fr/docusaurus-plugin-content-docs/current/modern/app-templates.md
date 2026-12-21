---
title: "Modèles d'application"
sidebar_position: 76
---

# Modèles d'application

Un modèle est une `SearchApplication` préconfigurée pour un métier. Le premier, `EcommerceSearchApplication`, recherche dans un catalogue de produits.

> **Module:** `whoosh_modern.apps`

```python
from whoosh_modern.apps import TEMPLATES, EcommerceSearchApplication
from whoosh_modern.apps.ecommerce import FACETS

app = EcommerceSearchApplication(
    source=source,                       # toute DataSource aux colonnes de type WANDS
    storage=storage,
    synonyms={"sofa": ["couch"]},        # à sens unique, mots simples
).build()

hits = app.search("sofa", group="or")
facets = app.faceted_search("sofa", facets=FACETS).facets
titles = app.suggest("oak")              # autocomplétion sur les titres
```

`TEMPLATES` associe un nom de modèle à sa classe (`"ecommerce"`).

## Ce que le modèle définit

| Champ | Type | Rôle |
|---|---|---|
| `product_id` | `ID`, stocké, unique | identifiant du document |
| `product_name` | `TEXT`, stocké, `field_boost=3.0` | titre, pèse trois fois un terme de la description |
| `product_description`, `product_features` | `TEXT` | texte recherché |
| `product_class`, `category_hierarchy` | `ID`, stocké | facettes (`FACETS`) |
| `rating_count`, `average_rating`, `review_count` | `NUMERIC`, stocké, triable | tri et intervalles |

Passez `fields={...}` pour ajouter ou remplacer des types (prix, marque...). Passez `vector_provider` (voir [Recherche hybride](hybrid-search.md)) pour utiliser `hybrid_search`. Les cellules vides d'une colonne numérique sont refusées par le champ : retirez-les avant l'indexation (produits non notés).

## Référence Wayfair WANDS

Le dépôt contient le manifeste WANDS et un script, pas les données : `examples/datasets/wands/` (`manifest.yaml` fige le commit `3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5`, avec le sha256 de chaque fichier ; les trois fichiers sont séparés par des tabulations, avec un en-tête).

```bash
python examples/datasets/wands/run_wands.py --cache wands-cache --tier full
```

Le script télécharge les fichiers, vérifie leur checksum, indexe le palier, exécute les requêtes et affiche nDCG@10, MRR@10 et Recall@100 avec [`whoosh_modern.evaluation`](evaluation.md). Les étiquettes deviennent des grades : Exact = 2, Partial = 1, Irrelevant = 0.

**Référence de départ, pas un benchmark.** BM25F par défaut, sans réglage, groupe OR, sans synonymes. Exécuté le 2026-12-22 sur la branche `feat/app-ecom` (issue de `dev` à `a15229ca`), Windows 11, Intel Core i7-1065G7 (4 cœurs), 16 Go de RAM, Python 3.12, machine au repos :

| Palier | Documents | Requêtes | nDCG@10 | MRR@10 | Recall@100 |
|---|---|---|---|---|---|
| `full` | 42 994 | 479 | 0.6506 | 0.8512 | 0.3576 |

Une des 480 requêtes n'a aucun produit pertinent et est ignorée. Le Recall@100 est bas parce que de nombreuses requêtes ont des centaines de produits pertinents.

## Attribution

Données : [Wayfair WANDS](https://github.com/wayfair/WANDS), licence MIT, Copyright (c) 2021 ecir2022. Merci de citer Chen et al., « WANDS: Dataset for Product Search Relevance Assessment », ECIR 2022.
