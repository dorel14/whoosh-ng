---
title: "Moteur de Configuration"
sidebar_position: 215
---

# Moteur de Configuration

Whoosh-NG intègre un **Moteur de Configuration** (`ConfigEngine`) qui charge,
valide et fusionne la configuration applicative depuis des fichiers YAML ou
JSON. Il repose sur des modèles Pydantic et prend en charge une organisation
hiérarchique par couches, permettant à des surcharges spécifiques à
l'environnement d'étendre proprement les réglages de base.

## Concepts de base

### Modèles Pydantic

Toute la configuration est exprimée via des modèles Pydantic typés :

- `WhooshNGConfig` — configuration applicative de plus haut niveau
- `FieldConfig` — options d'indexation par champ
- `SearchConfig` / `FuzzyConfig` / `RankingConfig` / `AIConfig`
- `DataSourceConfigModel` — connexion et synchronisation de la source de données
- `StorageConfigModel` — sélection du backend de stockage
- `EmbeddingConfig` — configuration du fournisseur d'embeddings, du modèle et de la vectorisation multi-champs

### Chargeurs (loaders)

Deux chargeurs sont fournis :

- `load_yaml(path)` — analyse un fichier YAML en `dict`
- `load_json(path)` — analyse un fichier JSON en `dict`
- `load_config(path)` — détecte automatiquement le format depuis l'extension et
  renvoie un `WhooshNGConfig` validé

### Fusion hiérarchique

`ConfigEngine.load(path, priority=...)` et `ConfigEngine.merge(overrides, priority=...)`
empilent les sources de configuration selon l'ordre de priorité suivant (le plus
haut l'emporte) :

1. `runtime`
2. `instance`
3. `application`
4. `language`

Une valeur de ``priority`` invalide lève immédiatement ``ValueError``, afin
qu'une couche mal configurée ne puisse pas affecter silencieusement l'ordre de
fusion.

La fusion est profonde : les dictionnaires imbriqués sont fusionnés
récursivement. Les valeurs scalaires et les listes sont **remplacées
entièrement** par les valeurs de surcharge ; les listes ne sont PAS ajoutées ni
combinées. Par exemple, une configuration de base ``{"plugins": ["a", "b"]}``
surchargée par ``{"plugins": ["c"]}`` produit ``{"plugins": ["c"]}``, et non
``{"plugins": ["a", "b", "c"]}``. Si une fusion additive de listes est requise,
traitez-la au niveau applicatif avant d'appeler :meth:`ConfigEngine.merge`.

> [!WARNING]
> **Comportement de remplacement des listes** : lors de la fusion de
> configurations, les listes sont **completement écrasées** par les couches de
> priorité supérieure. Elles ne sont ni ajoutées, ni concaténées, ni
> dédupliquées. Il s'agit d'un choix de conception volontaire qui garantit un
> contrôle explicite du contenu des listes entre les couches et évite des états
> fusionnés imprévisibles. Si vous avez besoin d'un comportement additif (par
> exemple étendre une liste de plugins ou de middlewares), effectuez la logique
> de fusion dans votre code applicatif avant de passer le dictionnaire final à
> :meth:`ConfigEngine.merge`.

## Démarrage rapide

```python
from whoosh_modern.config import ConfigEngine

engine = ConfigEngine()
engine.load("whoosh-ng.yml", priority="application")
engine.load("whoosh-ng.local.yml", priority="instance")
engine.merge({"search": {"fuzzy": {"distance": 5}}}, priority="runtime")

config = engine.get_config()
print(config.index)
print(config.fields["title"].stemming)
print(config.search.fuzzy.distance)
```

## Exemple YAML

```yaml
# whoosh-ng.yml
index: products
languages:
  default: fr
fields:
  title:
    type: text
    language: fr
    stemming: true
    stored: true
  price:
    type: numeric
    sortable: true
search:
  fuzzy:
    enabled: true
    distance: 2
storage:
  type: file
  path: ./index
```

## Exemple JSON

```json
{
  "index": "products",
  "languages": {"default": "en"},
  "fields": {
    "title": {"type": "text", "language": "en", "stemming": true},
    "price": {"type": "numeric", "sortable": true}
  },
  "search": {"fuzzy": {"enabled": true, "distance": 2}},
  "storage": {"type": "file", "path": "./index"}
}
```

## Exemples YAML complets

### Configuration minimale

```yaml
# whoosh-ng.yml
index: my_index
fields:
  title:
    type: text
    stored: true
storage:
  type: file
  path: ./index
```

### Catalogue e-commerce avec source CSV

```yaml
# whoosh-ng.yml
index: products
fields:
  sku:
    type: text
    stored: true
    unique: true
  name:
    type: text
    language: fr
    stemming: true
    stored: true
  description:
    type: text
    language: fr
    stemming: true
  price:
    type: numeric
    sortable: true
    faceted: true
  category:
    type: text
    faceted: true
  published_at:
    type: datetime
    faceted: true
search:
  fuzzy:
    enabled: true
    distance: 2
data_source:
  type: csv
  path: Datas/products.csv
  delimiter: ","
  encoding: utf-8
  id_field: sku
storage:
  type: file
  path: ./index
embedding:
  provider: fastembed
  model: BAAI/bge-small-en-v1.5
  source_field: description
  target_field: description_vector
```

### Configuration par couches (base + instance + runtime)

```yaml
# whoosh-ng.yml  (couche application)
index: app
fields:
  title:
    type: text
    stemming: true
search:
  fuzzy:
    enabled: true
    distance: 2
storage:
  type: file
  path: ./index
```

```yaml
# whoosh-ng.local.yml  (couche instance)
index: app-staging
storage:
  type: file
  path: ./index-staging
```

```python
# surcharge runtime dans le code
engine = ConfigEngine()
engine.load("whoosh-ng.yml", priority="application")
engine.load("whoosh-ng.local.yml", priority="instance")
engine.merge({"search": {"fuzzy": {"distance": 3}}}, priority="runtime")
app = engine.build()
```

## Exemples JSON complets

### Configuration minimale

```json
{
  "index": "my_index",
  "fields": {
    "title": {"type": "text", "stored": true}
  },
  "storage": {"type": "file", "path": "./index"}
}
```

### Configuration full-stack avec source SQL et stockage hybride

```json
{
  "index": "customers",
  "fields": {
    "customer_id": {"type": "numeric", "stored": true, "sortable": true},
    "first_name": {"type": "text", "language": "en", "stemming": true, "stored": true},
    "last_name": {"type": "text", "language": "en", "stemming": true, "stored": true},
    "city": {"type": "text", "language": "en", "stemming": true, "stored": true},
    "country": {"type": "text", "stored": true},
    "signup_date": {"type": "datetime", "faceted": true}
  },
  "search": {
    "fuzzy": {"enabled": true, "distance": 2},
    "highlight": {"enabled": true, "fragment_size": 200}
  },
  "data_source": {
    "type": "sql",
    "connection_string": "sqlite:///benchmark_data.db",
    "query": "SELECT * FROM customers",
    "id_field": "customer_id"
  },
  "storage": {
    "type": "hybrid",
    "local_path": "./index-cache",
    "remote": {
      "type": "s3",
      "bucket": "my-bucket",
      "prefix": "whoosh-indexes/"
    }
  }
}
```

## Configuration sans code avec ConfigEngine.build()

```python
from whoosh_modern.config import ConfigEngine

engine = ConfigEngine()
engine.load("whoosh-ng.yml")
app = engine.build()
app.build()

# Ajouter des documents via l'index writer
writer = app.index.writer()
writer.add_document(title="Premier cours de Python", body="...")
writer.add_document(title="Whoosh-NG avancé", body="...")
writer.commit()

# Ou utiliser la source directement pour un indexage en flux/lot
for doc in app._source.iter_documents():
    with app.index.writer() as writer:
        writer.add_document(**doc)

results = app.search("python")
```

## Ce que `build()` câble

`ConfigEngine.build()` assemble l'application à partir des moteurs. Chaque
élément est effectif, pas seulement construit :

| Bloc de config | Moteur | Effet sur la `SearchApplication` construite |
|---|---|---|
| `data_source`, `storage` | `DataSourceEngine`, `StorageEngine` | source des documents, emplacement de l'index |
| `fields` | `SchemaEngine`, `AnalyzerEngine`, `FacetEngine` | types et analyseurs de champs à l'indexation, facettes (utilisés par l'application elle-même) |
| `embedding` | `EmbeddingEngine` | calcule les embeddings à l'indexation |
| `cache` | `CacheEngine` | le provider d'embeddings est enveloppé dans un `CachingEmbeddingProvider` |
| `vector` | `VectorEngine` | `app.vector_provider`, rempli avec les embeddings stockés au `build()` ; utilisé par `app.hybrid_search()` |
| `search.searcher` | `SearcherEngine` | modèle de pondération de chaque searcher |
| `query_expansion` | `QueryExpansionEngine` | `app.search(..., expand=True)` et `hybrid_search(..., expand=True)` |
| `reranking` | `RerankingEngine` | `app.reranker`, appliqué par `hybrid_search()` (voir plus bas) |
| (aucun) | `PluginEngine` | `app.plugin_manager`, avec les providers vectoriel et d'embedding enregistrés sous `"default"` |
| `language_detection` | `LanguageEngine` | détecteur de langue |

`ConfigEngine.build_api(**options)` construit l'application et son index puis
renvoie une app FastAPI (via `APIEngine`) qui la sert ; `options` va à
`whoosh_fastapi.create_app` (`auth`, `max_limit`, ...). L'application est
disponible dans `api.state.search_application`. Nécessite l'extra `api`.

`SearchModelEngine` n'est pas câblé : il décrit seulement le bloc `fields`
sous forme de dictionnaire, que `SchemaEngine` transforme déjà en vrai schéma.

La recherche hybride exige un champ id stocké (`data_source.id_field`, `id`
par défaut) et un bloc `embedding` :

```python
app = engine.build().build()
results = app.hybrid_search("chat", limit=5, alpha=0.5)
```

## Bloc query_expansion

```yaml
query_expansion:
  enabled: true
  preset: precise        # fast | precise | semantic | aggressive
  field: content         # défaut : le premier champ TEXT
  synonyms:              # optionnel ; requis par "semantic"
    chat: [félin]
  default: false         # true : étendre même sans expand=True
```

```python
app.search("chat", expand=True).expansion   # explication des termes ajoutés
```

Le champ doit être stocké ou vectorisé (le retour de pertinence le lit). Sans
le bloc, `search()` n'accepte pas `expand`.

## Bloc cache

```yaml
cache:
  backend: redis                       # memory (défaut) | redis
  redis_url: redis://localhost:6379/0
  maxsize: 8192                        # memory uniquement
  ttl: 86400                           # secondes ; absent = sans expiration
  namespace: mon-app                   # aussi le préfixe des clés Redis
```

Le cache stocke les vecteurs d'embedding : un texte n'est calculé qu'une fois.
Le backend `redis` nécessite `pip install whoosh-ng[redis]` et lève sinon une
`ImportError` qui nomme cet extra. `embedding.cache` (taille du cache mémoire
propre au provider) reste inchangé et indépendant.

## Bloc reranking

```yaml
reranking:
  provider: libembedding       # seul fournisseur pour l'instant
  model: BAAI/bge-reranker-base
  batch_size: 16               # optionnel
  max_length: 512              # optionnel
  quantization: int8           # optionnel
  threads: 0                   # optionnel
  backend: llamacpp            # optionnel
  field: content               # champ stocké donné au reranker
  top_n: 30                    # rerank_top_n par défaut
  min_score: 0.0               # rerank_min_score par défaut
  cache: true                  # scores en cache dans le backend de `cache:` (mémoire sinon)
  chunk: {max_words: 256, overlap: 32, aggregate: max}
```

Le bloc construit un `LibEmbeddingReranker` (enveloppé par `CachingReranker` et
`ChunkedReranker` si demandé) et le passe à `SearchApplication` ; le modèle
se charge à la première recherche. Il demande `pip install whoosh-ng[libembedding]`
et lève sinon une `ImportError` qui nomme cet extra. Une clé inconnue ou une
valeur invalide lève une erreur de validation. Voir [Reranking](./reranking.md).

## Bloc enrichment

La section `enrichment:` contient les profils d'enrichissement par source (`EnrichmentProfile`). Elle est validée par `WhooshNGConfig` mais pas câblée par `build()`. Voir [Enrichissement asynchrone](./enrichment.md#profils-par-source-enr-6).

## Référence des modules

| Module | Rôle |
|---|---|
| `whoosh_modern.config.models` | Modèles Pydantic de validation |
| `whoosh_modern.config.loader` | Chargeurs de fichiers YAML / JSON |
| `whoosh_modern.config.engine` | `ConfigEngine` avec fusion hiérarchique |
| `whoosh_modern.config.engines.embedding` | `EmbeddingEngine` — construit un `EmbeddingProvider` à partir du bloc de config `embedding` |

## Voir aussi

- [Providers de Stockage](storage-providers.md) — Backends configurables via `StorageConfigModel`
- [Sources de Données](data-sources.md) — `DataSourceConfigModel` et configuration des providers
