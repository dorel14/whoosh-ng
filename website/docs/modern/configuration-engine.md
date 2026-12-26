---
title: "Configuration Engine"
sidebar_position: 215
---

# Configuration Engine

Module: `whoosh_modern.config`
Version: 3.1.0

Whoosh-NG includes a **Configuration Engine** (`ConfigEngine`) that loads,
validates, and merges application configuration from YAML or JSON files. It is
built on Pydantic models and supports hierarchical layering so that environment-
specific overrides can cleanly extend base settings.

## Core concepts

### Pydantic models

All configuration is expressed through typed Pydantic models:

- `WhooshNGConfig` — top-level application config
- `FieldConfig` — per-field indexing options
- `SearchConfig` / `FuzzyConfig` / `RankingConfig` / `AIConfig`
- `DataSourceConfigModel` — data source connection and sync settings
- `StorageConfigModel` — storage backend selection
- `EmbeddingConfig` — embedding provider, model, and multi-field vectorization

### Loaders

Two loaders are provided:

- `load_yaml(path)` — parse a YAML file into a `dict`
- `load_json(path)` — parse a JSON file into a `dict`
- `load_config(path)` — auto-detect format from extension and return a validated
  `WhooshNGConfig`

### Hierarchical merging

`ConfigEngine.load(path, priority=...)` and `ConfigEngine.merge(overrides, priority=...)`
stack configuration sources with the following precedence (highest wins):

1. `runtime`
2. `instance`
3. `application`
4. `language`

Invalid ``priority`` values raise ``ValueError`` immediately, so misconfigured
layers cannot silently affect the merge order.

Merging is deep: nested dictionaries are merged recursively. Scalar values and
lists are **replaced entirely** by the override values; lists are NOT appended
or combined. For example, a base config with ``{"plugins": ["a", "b"]}``
overridden by ``{"plugins": ["c"]}`` produces ``{"plugins": ["c"]}``, not
``{"plugins": ["a", "b", "c"]}``. If additive list merging is required, handle
it at the application level before calling :meth:`ConfigEngine.merge`.

> [!WARNING]
> **List replacement behavior**: When merging configurations, lists are
> **completely overwritten** by higher-priority layers. They are not appended,
> concatenated, or deduplicated. This is an intentional design choice that
> ensures explicit control over list contents across layers and avoids
> unpredictable merged states. If you need additive behavior (e.g., extending
> a list of plugins or middlewares), perform the merge logic in your application
> code before passing the final dictionary to :meth:`ConfigEngine.merge`.

## Quick start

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

## YAML example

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

## JSON example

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

## Complete YAML examples

### Minimal config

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

### E-commerce catalog with CSV source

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

### Layered configuration (base + instance + runtime)

```yaml
# whoosh-ng.yml  (application layer)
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
# whoosh-ng.local.yml  (instance layer)
index: app-staging
storage:
  type: file
  path: ./index-staging
```

```python
# runtime override in code
engine = ConfigEngine()
engine.load("whoosh-ng.yml", priority="application")
engine.load("whoosh-ng.local.yml", priority="instance")
engine.merge({"search": {"fuzzy": {"distance": 3}}}, priority="runtime")
app = engine.build()
```

## Complete JSON examples

### Minimal config

```json
{
  "index": "my_index",
  "fields": {
    "title": {"type": "text", "stored": true}
  },
  "storage": {"type": "file", "path": "./index"}
}
```

### Full-stack config with SQL source and hybrid storage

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

## Using ConfigEngine.build() for zero-code setup

```python
from whoosh_modern.config import ConfigEngine

engine = ConfigEngine()
engine.load("whoosh-ng.yml")
app = engine.build()
app.build()

# Add documents through the index writer
writer = app.index.writer()
writer.add_document(title="Premier cours de Python", body="...")
writer.add_document(title="Whoosh-NG avancé", body="...")
writer.commit()

# Or use the source directly for streaming/batch indexing
for doc in app._source.iter_documents():
    with app.index.writer() as writer:
        writer.add_document(**doc)

results = app.search("python")
```

## What `build()` wires

`ConfigEngine.build()` assembles the application from the engines. Each
piece is effective, not only constructed:

| Config block | Engine | Effect on the built `SearchApplication` |
|---|---|---|
| `data_source`, `storage` | `DataSourceEngine`, `StorageEngine` | source of the documents, index location |
| `fields` | `SchemaEngine`, `AnalyzerEngine`, `FacetEngine` | field types and analyzers at index time, facets (used by the application itself) |
| `embedding` | `EmbeddingEngine` | embeds the documents at index time |
| `cache` | `CacheEngine` | the embedding provider is wrapped in a `CachingEmbeddingProvider` |
| `vector` | `VectorEngine` | `app.vector_provider`, filled with the stored embeddings at `build()`; used by `app.hybrid_search()` |
| `search.searcher` | `SearcherEngine` | weighting model of every searcher |
| `query_expansion` | `QueryExpansionEngine` | `app.search(..., expand=True)` and `hybrid_search(..., expand=True)` |
| `reranking` | `RerankingEngine` | `app.reranker`, applied by `hybrid_search()` (see below) |
| (none) | `PluginEngine` | `app.plugin_manager`, with the vector and embedding providers registered as `"default"` |
| `language_detection` | `LanguageEngine` | language detector |

`ConfigEngine.build_api(**options)` builds the application and its index and
returns a FastAPI app (via `APIEngine`) serving it; `options` go to
`whoosh_fastapi.create_app` (`auth`, `max_limit`, ...). The application is
available as `api.state.search_application`. It needs the `api` extra.

`SearchModelEngine` is not wired: it only describes the `fields` block as a
dictionary, which `SchemaEngine` already turns into the real schema.

Hybrid search needs a stored id field (`data_source.id_field`, default `id`)
and an `embedding` block:

```python
app = engine.build().build()
results = app.hybrid_search("cat", limit=5, alpha=0.5)
```

## Query expansion block

```yaml
query_expansion:
  enabled: true
  preset: precise        # fast | precise | semantic | aggressive
  field: content         # default: the first TEXT field
  synonyms:              # optional; required by "semantic"
    cat: [feline]
  default: false         # true: expand even without expand=True
```

```python
app.search("cat", expand=True).expansion   # explanation of the added terms
```

The field should be stored or vectored (pseudo-relevance feedback reads it).
Without the block, `expand` is not accepted by `search()`.

## Cache block

```yaml
cache:
  backend: redis                       # memory (default) | redis
  redis_url: redis://localhost:6379/0
  maxsize: 8192                        # memory only
  ttl: 86400                           # seconds; omit for no expiry
  namespace: my-app                    # also the Redis key prefix
```

The cache stores the embedding vectors, so a text is embedded once. The
`redis` backend needs `pip install whoosh-ng[redis]` and raises an
`ImportError` naming that extra otherwise. `embedding.cache` (a size for the
provider's own in-memory cache) is unchanged and independent.

## Reranking block

```yaml
reranking:
  provider: libembedding       # only provider for now
  model: BAAI/bge-reranker-base
  batch_size: 16               # optional
  max_length: 512              # optional
  quantization: int8           # optional
  threads: 0                   # optional
  backend: llamacpp            # optional
  field: content               # stored field given to the reranker
  top_n: 30                    # default rerank_top_n
  min_score: 0.0               # default rerank_min_score
  cache: true                  # cache the scores in the `cache:` backend (memory if none)
  chunk: {max_words: 256, overlap: 32, aggregate: max}
```

The block builds a `LibEmbeddingReranker` (wrapped by `CachingReranker` and
`ChunkedReranker` when asked) and passes it to `SearchApplication`; the
model loads on the first search. It needs `pip install whoosh-ng[libembedding]`
and raises an `ImportError` naming that extra otherwise. Unknown keys and bad
values raise a validation error. See [Reranking](./reranking.md).

## Enrichment block

The `enrichment:` section holds per-source enrichment profiles (`EnrichmentProfile`). It is validated by `WhooshNGConfig` but not wired by `build()`. See [Asynchronous Enrichment](./enrichment.md#profiles-per-source-enr-6).

## Module reference

| Module | Purpose |
|---|---|
| `whoosh_modern.config.models` | Pydantic models for validation |
| `whoosh_modern.config.loader` | YAML / JSON file loaders |
| `whoosh_modern.config.engine` | `ConfigEngine` with hierarchical merging |
| `whoosh_modern.config.engines.embedding` | `EmbeddingEngine` — builds an `EmbeddingProvider` from the `embedding` config block |

## See Also

- [Storage Providers](storage-providers.md) — Storage backends configurable via `StorageConfigModel`
- [Data Sources](data-sources.md) — `DataSourceConfigModel` and provider configuration
