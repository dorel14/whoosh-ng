---
title: "Modèles d'application"
sidebar_position: 76
---

# Modèles d'application

Un modèle est une `SearchApplication` préconfigurée pour un métier. Il en existe deux : `EcommerceSearchApplication` recherche dans un catalogue de produits, `DocumentationSearchApplication` dans une documentation technique.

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

`TEMPLATES` associe un nom de modèle à sa classe (`"ecommerce"`, `"documentation"`).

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

## Recherche dans une documentation

`DocumentationSearchApplication` (`"documentation"`) vise la documentation technique. Champs : `id` (unique), `title` (`field_boost=3.0`), `headings` (`2.0`), `body`, et `section`, `product`, `version`, `language` comme facettes (`FACETS`) ; `url` est stocké.

```python
from whoosh_modern.apps import DocumentationSearchApplication
from whoosh_modern.apps.documentation import FACETS

app = DocumentationSearchApplication(source=source, storage=storage).build()
app.search("getElementById")             # trouve aussi "element by id"
app.faceted_search("map", facets=FACETS, filters={"version": "2.0"})
```

Les champs texte utilisent `CODE_ANALYZER` (un `FancyAnalyzer` avec fusion des mots) : `getElementById` est indexé en `get element by id getelementbyid`, `my_var` en `my var myvar` et `Array.prototype.map` en `array prototype map`. La requête passe par le même analyseur : un identifiant correspond par ses parties ou en entier.

### Référence MDN

`examples/datasets/mdn/` contient un manifeste, un README et `fetch_mdn.py`, pas le contenu. Le script fait un clone git superficiel et partiel de [mdn/content](https://github.com/mdn/content) figé au commit `c67af599f32b9df8bb049572d2b7e58736e15a5f` (la référence JavaScript, 1 311 pages, environ 13 Mo), vérifie l'identifiant d'arbre git, indexe les pages et exécute 36 recherches d'élément connu (requête, page qui la documente) écrites par nous dans `queries/known_items.tsv`. MDN n'a pas de jugements de pertinence : seuls MRR@10 et success@1 sont donnés.

```bash
python examples/datasets/mdn/fetch_mdn.py --cache mdn-cache
```

**Référence de départ, pas un benchmark.** BM25F par défaut, groupe OR, sans réglage. Exécuté le 2026-12-22 sur la branche `feat/app-doc` (issue de `dev` à `67c7775b`), Windows 11, Intel Core i7-1065G7 (4 cœurs), 16 Go de RAM, Python 3.12, machine au repos :

| Pages | Requêtes | MRR@10 | success@1 |
|---|---|---|---|
| 1 311 | 36 | 0.8829 | 0.8333 |

## Attribution

Données : [Wayfair WANDS](https://github.com/wayfair/WANDS), licence MIT, Copyright (c) 2021 ecir2022. Merci de citer Chen et al., « WANDS: Dataset for Product Search Relevance Assessment », ECIR 2022.

Données de documentation : contenu de [MDN Web Docs](https://developer.mozilla.org/) par les [contributeurs Mozilla](https://github.com/mdn/content/graphs/contributors), texte sous [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/), exemples de code CC0 (MIT avant le 2010-08-20). Un index construit à partir de ces pages est une œuvre dérivée : partagez-le sous CC-BY-SA avec cette mention.
