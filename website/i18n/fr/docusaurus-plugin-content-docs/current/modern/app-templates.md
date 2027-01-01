---
title: "Modèles d'application"
sidebar_position: 76
---

# Modèles d'application

Un modèle est une `SearchApplication` préconfigurée pour un métier. Il en existe trois : `EcommerceSearchApplication` recherche dans un catalogue de produits, `DocumentationSearchApplication` dans une documentation technique, `LogSearchApplication` dans des logs.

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

`TEMPLATES` associe un nom de modèle à sa classe (`"ecommerce"`, `"documentation"`, `"logs"`).

## Ce que le modèle définit

| Champ | Type | Rôle |
|---|---|---|
| `product_id` | `ID`, stocké, unique | identifiant du document |
| `product_name` | `TEXT`, stocké, `field_boost=3.0` | titre, pèse trois fois un terme de la description |
| `product_description`, `product_features` | `TEXT` | texte recherché |
| `product_class`, `category_hierarchy` | `ID`, stocké | facettes (`FACETS`) |
| `rating_count`, `average_rating`, `review_count` | `NUMERIC`, stocké, triable | tri et intervalles |

Passez `fields={...}` pour ajouter ou remplacer des types (prix, marque...). Passez `vector_provider` (voir [Recherche hybride](hybrid-search.md)) pour utiliser `hybrid_search`. Les cellules vides d'une colonne numérique sont refusées par le champ : retirez-les avant l'indexation (produits non notés).

## Catalogues internationaux

Passez `languages` pour utiliser le schéma produit canonique, fait pour les catalogues en plusieurs langues :

```python
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.apps.products import PRODUCT_FACETS

app = EcommerceSearchApplication(
    source=source, storage=storage, languages=["fr", "en", "de"]
).build()

app.search("creme hydratante")                    # toutes les langues, accents facultatifs
app.search("shampooings", language="fr")          # noms français seulement, racinisation française
app.search("3017620422003")                       # un code-barres entier : ce produit seulement
app.faceted_search("shampoo", facets=PRODUCT_FACETS).facets
```

- **Noms** : `product_name` (nom principal), un `product_name_<code>` par langue avec son stemmer, `product_name_other` pour les autres langues, et les noms d'origine dans `names_by_language`.
- **Facettes** : `brands`, `categories`, `countries`, `languages`, `source`, `labels`, séparées par des virgules. `PRODUCT_FACETS` compte un produit sous chacune de ses valeurs ; un simple nom de champ ne compterait que la première.
- **Codes-barres** : une requête qui est un EAN-8, UPC-A, EAN-13 ou GTIN-14 avec une clé juste cherche dans le champ `gtin`, quels que soient ses zéros initiaux. Un code coupé ou faux ne trouve rien par accident.
- **Prix et disponibilité** : absents du schéma ; ajoutez `COMMERCE_FIELDS` avec `fields=` quand votre source les fournit.
- `language` ne se combine pas avec `fields` ni `filter`.

Sans `languages`, le template garde les champs ci-dessus.

### Catalogue Open Facts

`examples/datasets/open_facts` construit un catalogue de démonstration de 50 000 vrais produits (alimentaire, cosmétique, animaux) depuis l'[export officiel d'Open Food Facts](https://huggingface.co/datasets/openfoodfacts/product-database), à une révision figée et sans conditions à accepter, et l'ouvre dans [Search Studio](studio) :

```bash
python examples/datasets/open_facts/run_open_facts.py --cache open-facts-cache --studio
```

L'échantillon est déterministe et réparti entre sources, langues et catégories ; un produit présent dans deux bases n'est gardé qu'une fois. Un modèle multilingue calcule les vecteurs : « something to wash my dog » trouve « shampooing chien ». La source n'a ni description, ni prix, ni jugement de pertinence : mesurez la pertinence sur WANDS, ci-dessous.

`whoosh_modern.appdata.open_facts` transforme tout fichier Open Facts (Parquet ou JSONL, Open Products Facts compris) en documents canoniques. Il ne lit jamais les noms des contributeurs.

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

## Amazon Video Games et catalogue Shopify

Deux autres jeux de données produits, sous forme de manifestes et de scripts seulement (aucune donnée dans le dépôt). Aucun n'a de jugements de pertinence : les scripts affichent des comptes de facettes et des requêtes de démonstration filtrées (prix, note, catégorie, occasion), pas un nDCG.

### Amazon Reviews 2023, Video Games (conditions non précisées)

> **Conditions.** Les pages du McAuley Lab n'indiquent aucune licence, seulement « Copyright (c) 2024, McAuley Lab », et les données produit viennent d'Amazon. Traitez-les comme des données de recherche ou de démonstration ; l'usage commercial n'est pas accordé. `examples/datasets/amazon_videogames/run_amazon.py` affiche les conditions et la citation, et ne télécharge qu'avec `--accept-amazon-terms`.

Le manifeste fige le fichier `meta_Video_Games.jsonl.gz` (103 Mo) par sha256 (`ced9696b...fc9`, Last-Modified 2025-01-16). `parent_asin` devient `product_id`, `title` le nom, `description` et `features` (listes) sont joints, `store` est `brand`, `main_category` est `product_class`, `categories` est le chemin `category_hierarchy`, plus `average_rating` et `rating_number` (`rating_count`). Le prix peut être absent : seuls 61 972 des 137 269 produits (45,1 %) ont un prix numérique ; les autres n'ont pas de champ `price`, et les 36 prix en texte (« from 29.99 ») sont ignorés.

```bash
python examples/datasets/amazon_videogames/run_amazon.py --cache amazon-cache --accept-amazon-terms --size 20000
```

L'échantillon est déterministe (`sample_documents`, graine 42 ; 20 000 produits par défaut, 45,7 % avec prix). Le script ajoute `brand` et `price` via `fields=` et facette sur des intervalles de prix et de note, par exemple `filters={"price": (0, 25), "average_rating": (4, 5)}`.

### Catalogue Shopify (Apache-2.0)

[Shopify/product-catalogue](https://huggingface.co/datasets/Shopify/product-catalogue) est sous licence Apache-2.0, qui autorise la redistribution ; le dépôt ne stocke tout de même aucune donnée. Les shards parquet contiennent aussi les images (environ 9,5 Go) : `examples/datasets/shopify_catalogue/run_shopify.py` ne lit donc que les cinq colonnes de texte par requêtes HTTP partielles (`pyarrow` et `huggingface_hub`), à la révision figée dans le manifeste (`002ca15536bb015ebc47b99cc2d716d7040bb09e`), et les garde en JSON lines dans le cache (48 289 lignes).

```bash
python examples/datasets/shopify_catalogue/run_shopify.py --cache shopify-cache --size 5000
```

`ground_truth_category` (« Electronics > Computers > Laptops ») est indexé sous forme de tous ses préfixes dans le champ mot-clé `category_path`. Facettez-le avec `FieldFacet("category_path", allow_overlap=True)` : chaque niveau est une valeur, et `filters={"category_path": "Electronics > Computers"}` sélectionne un sous-arbre. `ground_truth_is_secondhand` est une facette `BOOLEAN` et `ground_truth_brand` devient `brand`. Les virgules des noms de catégorie sont remplacées par des espaces.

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

## Recherche de logs

`LogSearchApplication` (`"logs"`) recherche dans des lignes de log. La ligne brute est conservée (`raw`, stocké) ; les champs extraits sont `timestamp` (`DATETIME`), `host`, `service`, `component`, `level` (facettes : `FACETS = ("level", "service", "component", "host")`), `message`, `log_template`, `exception`, `attributes` et `trace_id`. Une ligne que l'analyseur ne comprend pas est quand même indexée, son texte brut servant de `message`.

```python
from datetime import datetime
from whoosh_modern.apps import LogSearchApplication
from whoosh_modern.apps.logs import FACETS, date_range

app = LogSearchApplication.from_lines(lines, "openssh", year=2015).build()
app.search("198.51.100.23")
app.faceted_search("failed", facets=FACETS, filter=date_range(datetime(2015, 12, 10), None))
```

**Analyseurs.** Un `LogFormat` est une regex à groupes nommés (`timestamp` obligatoire ; `level`, `host`, `component`, `message`... facultatifs) et un format `strptime`. `FORMATS` contient `"apache"` (journal d'erreurs Apache) et `"openssh"` (syslog ; la ligne n'a pas de niveau : échecs, utilisateurs invalides et refus sont `warning`, le reste `info`). Un format dont l'horodatage n'a pas d'année prend `year=`. Passez votre propre `LogFormat` à `from_lines` pour un autre format.

**OpenTelemetry.** `LogSearchApplication.from_otlp("logs.json")` lit des lignes OTLP JSON, telles que l'exporteur `file` du collecteur OpenTelemetry les écrit. `service` est `service.name`, `host` est `host.name` (sinon `service.instance.id`), `component` est le nom du scope, `level` vient du numéro de sévérité (de `trace` à `fatal`), `exception` réunit les attributs `exception.*`, et les heures sont en UTC. `attributes` contient les autres attributs, une ligne `clé=valeur` chacun, cherchés comme le message ; les nombres décimaux (durées) sont laissés de côté. Un message envoyé comme un modèle (`user {id}`) reçoit ses valeurs, et `log_template` garde le modèle. `raw` garde l'enregistrement entier en JSON. Une ligne qui n'est pas de l'OTLP lève `ValueError` avec son numéro. `parse_otlp(lines)` donne seulement les documents.

```python
app = LogSearchApplication.from_otlp("logs.json", storage=FileStorage("log-index")).build()
app.search("service:checkout level:error charge")
```

**Tokenisation.** `LOG_ANALYZER` coupe sur les espaces, crochets, guillemets et virgules, puis indexe chaque token entier et par morceaux : `198.51.100.23` est aussi `173 234 31 186`, `/etc/httpd/conf/x.properties` aussi `etc httpd conf x.properties x properties`, `org.apache.Foo` aussi `org apache foo`, `rhost=10.0.0.1` aussi `rhost 10.0.0.1 10 0 0 1`, et un UUID aussi ses blocs. Les hôtes, noms de fichier et codes contenus dans un token plus long restent aussi entiers : `ERR_CONNECTION_REFUSED` trouve `net::ERR_CONNECTION_REFUSED`. La requête passe par le même analyseur : les deux formes trouvent la ligne. Ce n'est pas un moteur de logs structuré : les modèles de log et les exceptions sont des champs que votre propre analyseur remplit.

### Logs de l'OpenTelemetry Demo

`examples/datasets/otel_demo` indexe les logs de l'[OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo), une boutique en ligne faite d'une douzaine de services. La démo ne fournit aucun fichier de logs : son README explique comment la lancer avec Docker et faire écrire les logs par son collecteur dans `logs.json`, avec le fichier `otelcol-logs-to-file.yml` fourni.

```bash
python examples/datasets/otel_demo/index_otel_logs.py --logs logs.json --out otel-index --studio
```

Le script affiche les services, les niveaux et, pour quelques requêtes écrites par nos soins, la précision et le rappel par rapport à une expression régulière. `--studio` ouvre ensuite [Search Studio](studio) sur l'index. Chaque capture est différente : il n'y a donc pas de score de référence.

## Attribution

Données Open Facts : contributeurs d'[Open Food Facts](https://world.openfoodfacts.org), d'Open Beauty Facts et d'Open Pet Food Facts, [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Citez la source, et partagez sous la même licence une base dérivée que vous publiez. Les photos des produits ont leur propre licence.

Données : [Wayfair WANDS](https://github.com/wayfair/WANDS), licence MIT, Copyright (c) 2021 ecir2022. Merci de citer Chen et al., « WANDS: Dataset for Product Search Relevance Assessment », ECIR 2022.

Données de documentation : contenu de [MDN Web Docs](https://developer.mozilla.org/) par les [contributeurs Mozilla](https://github.com/mdn/content/graphs/contributors), texte sous [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/), exemples de code CC0 (MIT avant le 2010-08-20). Un index construit à partir de ces pages est une œuvre dérivée : partagez-le sous CC-BY-SA avec cette mention.

OpenTelemetry Demo : [open-telemetry/opentelemetry-demo](https://github.com/open-telemetry/opentelemetry-demo), Apache-2.0, The OpenTelemetry Authors.

Données Amazon : [Amazon Reviews 2023](https://amazon-reviews-2023.github.io/), Copyright (c) 2024 McAuley Lab, sans licence indiquée (voir plus haut). Citez Hou et al., « Bridging Language and Items for Retrieval and Recommendation », arXiv:2403.03952 (2024).

Données Shopify : [Shopify/product-catalogue](https://huggingface.co/datasets/Shopify/product-catalogue), Apache-2.0, Shopify.
