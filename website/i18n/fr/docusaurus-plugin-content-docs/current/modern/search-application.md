---
title: "SearchApplication"
sidebar_position: 21
---

# SearchApplication

Module : `whoosh_modern.application`
Version : 3.2.0

`SearchApplication` est le **point d'entrée unifié** de Whoosh-NG. Il orchestre l'ensemble du pipeline d'indexation et de recherche, depuis une `DataSource` jusqu'à un index Whoosh interrogeable : découverte de schéma, validation, résolution du stockage, composition des middleware, création de l'index et exécution des requêtes.

## Architecture

```text
DataSource (SQL, JSON, REST, CSV, …)
    │
    ▼
SearchApplication
    │
    ├── source.discover_schema() ──► Schéma Whoosh
    │
    ├── storage._resolve_index_path() ──► chemin fichiersystem
    │       │
    │       ├── FileStorageProvider ──► provider.root
    │       └── Autres providers ──► tempfile.mkdtemp()
    │
    ├── SearchView.build(path)
    │       │
    │       ├── MiddlewareChain.before_index()
    │       │   ├── StorageMiddleware
    │       │   ├── EmbeddingMiddleware (optionnel)
    │       │   ├── StemmingMiddleware
    │       │   └── SynonymExpansionMiddleware
    │       │
    │       ├── for doc in source.iter_documents():
    │       │       writer.add_document(**prepared_doc)
    │       │
    │       └── writer.commit()
    │
    ▼
Index Whoosh (segments sur disque / S3 / cache hybride)
```

## Démarrage rapide

```python
from whoosh_modern import SearchApplication, SQLSource
from whoosh_modern.storage import FileStorage
import sqlite3

engine = sqlite3.connect("products.db")
app = SearchApplication(
    source=SQLSource(query="SELECT * FROM products", connection=engine, allow_free_query=True),
    storage=FileStorage("indexdir"),
)
app.build()
results = app.search("laptop")
for hit in results:
    print(hit["title"])
```

## Constructeur

```python
SearchApplication(
    source: DataSource | None = None,
    storage: SyncStorageProvider | None = None,
    wiktionary_indexer: WiktionaryIndexer | None = None,
    language_detector: LanguageDetector | None = None,
    dictionary_stem_overrides: dict[str, str] | None = None,
    embedding_provider: Any | None = None,
    embedding_fields: list[dict[str, str]] | None = None,
    searcher: SearcherConfig | dict[str, Any] | None = None,
)
```

### Paramètres

| Paramètre | Type | Description |
|-----------|------|-------------|
| `source` | `DataSource \| None` | Source de données fournissant les documents à indexer. Requis pour `build()`. |
| `storage` | `SyncStorageProvider \| None` | Backend de stockage pour les fichiers d'index. Si c'est un `FileStorageProvider`, son attribut public `root` est utilisé comme répertoire d'index. Sinon, un répertoire temporaire est créé. |
| `wiktionary_indexer` | `WiktionaryIndexer \| None` | Indexeur Wiktionary dont les synonymes seront chargés dans le middleware d'expansion de synonymes lors du premier accès. |
| `language_detector` | `LanguageDetector \| None` | Détecteur de langue utilisé lorsque `language="auto"` est défini sur les champs. Lorsqu'il est fourni, le détecteur est appelé sur chaque document pour résoudre la langue et injecter un champ stocké `_language`. |
| `dictionary_stem_overrides` | `dict[str, str] \| None` | Mapping mot → forme stemmée pour remplacer le stemmer Snowball par défaut. |
| `embedding_provider` | `Any \| None` | Fournisseur d'embeddings utilisé pour enrichir les documents avec des vecteurs denses avant l'indexation. |
| `embedding_fields` | `list[dict[str, str]] \| None` | Séquence de mappings `{"source_field": "...", "target_field": "..."}` pour l'embedding multi-champs. Lorsque fourni, les valeurs par défaut `source_field` / `target_field` de la configuration d'embedding sont ignorées. |
| `searcher` | `SearcherConfig \| dict[str, Any] \| None` | Configuration optionnelle du searcher. Accepte une instance `SearcherConfig`, un dict qui sera converti en `SearcherConfig`, ou `None` pour revenir à la config passée au constructeur. Lorsque défini, `search()` ouvre l'index avec le modèle de pondération configuré. |

## Propriétés

### `index`

```python
@property
def index(self) -> Index
```

Retourne l'`Index` Whoosh construit.

Lève `RuntimeError` si `build()` n'a pas été appelé.

### `language_detector`

```python
@property
def language_detector(self) -> LanguageDetector | None
```

Retourne le détecteur de langue configuré, ou `None` si aucun n'a été fourni.

### `synonym_manager`

```python
@property
def synonym_manager(self) -> SynonymManager
```

Retourne le `SynonymManager` peuplé à partir de l'index Wiktionary. Si un `wiktionary_indexer` a été fourni lors de la construction, le manager est peuplé paresseusement lors du premier accès, même si `build()` n'a pas été appelé. Si aucun indexer n'a été fourni, un manager vide est retourné.

## Méthodes

### `build()`

```python
def build(self) -> SearchApplication
```

Construit l'index à partir de la source de données.

1. Résout le chemin d'index à partir du provider de stockage.
2. Découvre le schéma depuis la source de données.
3. Crée un `SearchView` et attache optionnellement `EmbeddingMiddleware`.
4. Exécute la validation.
5. Crée ou ouvre l'index Whoosh.
6. Peuple l'index en itérant tous les documents.

Retourne `self` pour permettre le chaînage.

Lève `ValueError` si aucune source de données n'a été fournie.

### `open()`

```python
def open(self) -> SearchApplication
```

Ouvre l'index déjà construit dans `storage`, sans source de données : on interroge ainsi un index construit plus tôt, par cette application ou par un autre processus (un worker, une exécution précédente). Recherche, facettes, explication, recherche hybride et reranking fonctionnent comme après `build()`, et le fournisseur de vecteurs est rempli à partir des vecteurs stockés.

```python
from whoosh_modern import SearchApplication
from whoosh_modern.storage import FileStorage

app = SearchApplication(storage=FileStorage("indexdir")).open()
results = app.search("python")
```

Renvoie `self` pour chaîner les appels. Lève `ValueError` si `storage` n'est pas un `FileStorageProvider`, et `FileNotFoundError` s'il ne contient aucun index. Les fichiers d'index utilisent pickle : n'ouvrez que des dossiers que vous maîtrisez.

### `search()`

```python
def search(self, query: Any, *, fields: Sequence[str] | None = None,
           group: Literal["and", "or"] = "and", **kwargs: Any) -> Any
```

Recherche dans l'index.

- `group` (requêtes texte) : `"and"` (défaut) exige que tous les termes correspondent ; `"or"` accepte n'importe quel terme et classe plus haut les documents qui en contiennent davantage.
- `fields` (requêtes texte) : les champs où cherchent les termes sans préfixe ; par défaut tous les champs `TEXT`.

- Si `query` est une chaîne, elle est analysée en utilisant `QueryParser` avec le premier champ du schéma comme champ par défaut.
- Lorsqu'une configuration `searcher` a été fournie lors de la construction ou via `config`, l'index est ouvert avec le modèle de pondération configuré. Sinon, le searcher Whoosh par défaut est utilisé.
- Délègue à `searcher.search()`.

Retourne les résultats de recherche du searcher Whoosh. L'application garde ce searcher ouvert et le réutilise tant que l'index ne change pas ; quand l'index change, le `search()` suivant le rafraîchit. Les résultats restent lisibles (hits, champs stockés, `len()`, surlignage) jusqu'à ce rafraîchissement ou jusqu'à `close()`, qui ferme aussi le searcher.

Lève `RuntimeError` si `build()` n'a pas été appelé.

### Tolérance aux fautes

`fuzzy=True` trouve aussi les orthographes proches de chaque mot, parmi les mots de l'index :

```python
app.search("nivae")                                      # rien
app.search("nivae", fuzzy=True)                          # les produits nommés « nivea »
app.hybrid_search("nivae soap", fuzzy=True)              # côté textuel seulement
app.search("nivae", fuzzy=FuzzyOptions(min_length=5))    # from whoosh_modern.searching.fuzzy
```

- **Une faute** à partir de 4 lettres, deux à partir de 8 : une lettre oubliée, ajoutée ou remplacée, ou deux voisines inversées. La première lettre doit être juste.
- **Le mot tel que saisi reste devant** : une orthographe proche pèse 0,7 par faute, et une orthographe rare ne gagne rien à être rare.
- **Restent exacts** : les mots avec un chiffre (références, codes-barres), les expressions, les jokers, les mots exclus et les champs qui ne sont pas `TEXT`.
- `search.fuzzy.enabled: true` dans la configuration l'active pour toutes les recherches ; `fuzzy=False` la coupe pour une seule. `distance` est le nombre maximal de fautes par mot, 1 ou 2.

Mesuré sur WANDS (42 994 produits, 457 requêtes jugées, une faute artificielle dans le mot le plus long), nDCG@10 :

| Mots exigés | Requête | Exacte | `fuzzy=True` |
|---|---|---|---|
| au moins un | telle quelle | 0,652 | 0,681 |
| au moins un | avec une faute | 0,469 | 0,662 |
| tous (défaut) | telle quelle | 0,428 | 0,487 |
| tous (défaut) | avec une faute | 0,007 | 0,474 |

Le poids de 0,7 a été choisi sur ces mêmes requêtes. La recherche lit une plus grande part de l'index, elle est donc plus lente, surtout avec beaucoup de champs texte et de longues requêtes : c'est pourquoi elle est désactivée par défaut.

### Compléter et corriger une requête

Deux fonctions lisent les mots de l'index, sans rien à construire :

```python
from whoosh_modern.searching.completion import complete_query, correct_query

with app.index.searcher() as searcher:
    complete_query("nivea cr", searcher, ["title"])   # ["nivea cream", "nivea creme"]
    correct_query("nivae cream", searcher, ["title"])  # "nivea cream"
```

Les deux utilisent les champs `TEXT` sans racinisation, car une racine n'est pas un mot à montrer. `before=` ne garde que les complétions trouvées avec les mots déjà saisis. Pour des phrases ou des n-grammes, voir les [fournisseurs d'autocomplétion](autocomplete-providers).

### `vector_search()`

```python
def vector_search(self, query: str | None = None, *, query_vector=None,
                  limit: int = 10, offset: int = 0) -> list[VectorResult]
```

Recherche vectorielle pure, sans BM25. Passez `query_vector`, ou `query` quand un fournisseur d'embeddings est configuré. Chaque `VectorResult` (`whoosh_modern.searching.hybrid`) contient `doc_id`, `score`, `rank` et `fields`. Le classement du fournisseur est conservé tel quel ; les documents renvoyés par le fournisseur mais absents de l'index sont ignorés, donc une page peut être plus courte que `limit`. `rank` reste global (le premier résultat de la page 2 a le rang `offset`).

Lève `RuntimeError` sans index ni fournisseur vectoriel, et `ValueError` sans `query_vector` ni embedder, ou avec un `limit` ou un `offset` invalide.

### Limites sur les requêtes saisies

`whoosh_modern.searching.parsing` protège les requêtes tapées par des humains (barre de recherche publique, Search Studio). Un motif comme `*ing` lit tous les termes d'un champ : une requête peut être simple à écrire et coûteuse à exécuter.

- `QueryLimits(max_clauses=64, max_depth=8, leading_wildcard=False)` : taille et profondeur maximales, et droit d'un joker en début de terme.
- `check_query(query, limits)` : lève `QueryTooCostlyError` (une `ValueError`) si la requête dépasse une limite.
- `parse_query(..., limits=None)` : avec `limits`, la requête analysée passe par `check_query()`.

### `explain()`

```python
def explain(self, query: Any, docnum: int, *, limit: int | None = 10) -> SearchExplanation
```

Explique comment un document obtient son score et son rang pour une requête. `query` est analysée comme dans `search()`. Le résultat contient les termes de la requête après analyse, l'arbre de score BM25F et le rang de `docnum` parmi les `limit` premiers résultats (`None` classe sur tous les résultats ; `rank` vaut `None` si le document n'est pas renvoyé). Lève `RuntimeError` si `build()` n'a pas été appelé, `ValueError` si `docnum` n'est pas dans l'index.

```python
hit = app.search("python")[0]
print(app.explain("python", hit.docnum))
```

Pour le même rapport sans application, `whoosh_modern.searching.explanation.explain_lexical(searcher, query, docnum)` fonctionne sur tout searcher ouvert. Passez-lui aussi le `filter=` de la recherche (une requête ou un ensemble de docnums), pour que `rank` soit le rang que donne la recherche filtrée. Pour la recherche hybride, voir `HybridSearcher.explain()` ci-dessous.

### Avec configuration du searcher

```python
from whoosh_modern import SearchApplication
from whoosh_modern.config.models import WhooshNGConfig, SearchConfig, SearcherConfig
from whoosh_modern.storage import FileStorage

config = WhooshNGConfig(
    search=SearchConfig(
        searcher=SearcherConfig(weighting="BM25F"),
    ),
)

app = SearchApplication(
    source=source,
    storage=FileStorage("indexdir"),
    config=config,
)
app.build()

# search() utilise automatiquement la pondération BM25F
results = app.search("python search")
```

Vous pouvez également passer la configuration directement :

```python
app = SearchApplication(
    source=source,
    storage=FileStorage("indexdir"),
    searcher={"weighting": "BM25F"},
)
```

Modèles de pondération disponibles : `BM25F`, `BM25`, `TF_IDF`, `PL2`, `DFree`, `Frequency`.

## Exemples d'utilisation

### Avec stockage local

```python
from whoosh_modern import SearchApplication, SQLSource
from whoosh_modern.storage import FileStorage
import sqlite3

engine = sqlite3.connect("products.db")
app = SearchApplication(
    source=SQLSource(query="SELECT * FROM products", connection=engine, allow_free_query=True),
    storage=FileStorage("indexdir"),
)
app.build()
results = app.search("laptop")
```

### Avec stockage hybride S3

```python
from whoosh_modern import SearchApplication, SQLSource
from whoosh_modern.storage import HybridStorage, S3Storage

remote = S3Storage(bucket="my-index-bucket", prefix="segments")
storage = HybridStorage(local_cache="./cache", remote=remote)

app = SearchApplication(
    source=SQLSource(query="SELECT * FROM products", connection=engine, allow_free_query=True),
    storage=storage,
)
app.build()
results = app.search("laptop")
```

### Avec détection de langue

```python
from whoosh_modern import SearchApplication
from whoosh_modern.linguistics.detection import StopwordDetector
from whoosh_modern.data_sources.json import JSONSource

detector = StopwordDetector(["fr", "en", "de"])
source = JSONSource("data/products.json")

app = SearchApplication(
    source=source,
    language_detector=detector,
)
app.build()
```

Lorsque les champs sont configurés avec `language="auto"`, le détecteur résout la langue à partir du contenu du document et injecte un champ stocké `_language`.

### Avec synonymes Wiktionary

```python
from whoosh_modern import SearchApplication
from whoosh_modern.linguistics.wiktionary_indexer import WiktionaryIndexer

indexer = WiktionaryIndexer(language="en")
indexer.build()

app = SearchApplication(
    source=source,
    wiktionary_indexer=indexer,
)
app.build()

# Accéder au synonym_manager peuplé
synonym_manager = app.synonym_manager
```

### Avec remplacements de stemming personnalisés

```python
from whoosh_modern import SearchApplication

app = SearchApplication(
    source=source,
    dictionary_stem_overrides={
        "mice": "mouse",
        "geese": "goose",
    },
)
app.build()
```

Les `fields` de la configuration façonnent désormais l'index : type, `stored`,
`sortable` et, pour les champs texte, `language`, `stopwords`, `stemming` et
`dictionary_stem_overrides` (voir [Linguistique](./linguistics.md)). Les
champs passés avec `fields=` l'emportent sur ceux de la configuration. Les
remplacements ne concernent que les champs configurés avec `stemming: true`.

:::warning Mise à jour d'un index existant

Avant ce changement, les `fields` de la configuration étaient ignorés sans
message lors de la construction du schéma. Si vous avez construit un index à
partir d'une configuration qui contient un bloc `fields`, le schéma diffère
désormais et `build()` lève `SchemaMismatchError` avec la valeur par défaut
`on_schema_change="error"`. Reconstruisez l'index une fois, en supprimant
son répertoire ou avec `SearchApplication(..., on_schema_change="rebuild")`.

:::

## Recherche hybride (BM25 + Vector)

Pour le guide complet, voir [Recherche hybride](./hybrid-search.md).

`SearchApplication` supporte la recherche hybride via `HybridSearcher`, qui fusionne les résultats BM25 par mots-clés avec les résultats de similarité vectorielle.

```python
from whoosh_modern import SearchApplication
from whoosh_modern.embeddings import FastEmbedProvider
from whoosh_modern.vector.numpy_provider import NumpyProvider
from whoosh_modern.searching.hybrid import HybridSearcher

provider = FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5")
vector_provider = NumpyProvider()

app = SearchApplication(
    source=source,
    embedding_provider=provider,
    storage=FileStorage("indexdir"),
)
app.build("indexdir")

with app.index.searcher() as searcher:
    hs = HybridSearcher(searcher, vector_provider, id_field="id")
    query_vector = provider.embed("programmation Python")
    results = hs.search(
        "programmation Python",
        query_vector=query_vector,
        method="weighted",   # ou "rrf" pour Reciprocal Rank Fusion
        alpha=0.5,           # 1.0 = BM25 uniquement, 0.0 = vecteur uniquement
    )
    for r in results:
        print(r.doc_id, r.score, r.bm25_score, r.vector_score)
```

`hs.explain("Python programming", "doc-7", query_vector=query_vector)` prend les mêmes arguments que `search()` et explique un document : scores lexical et vectoriel, fusion et reranking. Voir [Recherche vectorielle](./vector.md).

## Embedding parallèle avec ProviderPool

Voir [Embeddings](./embeddings.md) pour les providers eux-mêmes.

Pour un indexation à haut débit, utilisez `ProviderPool` pour paralléliser l'embedding across plusieurs instances de provider :

```python
from whoosh_modern.embeddings.provider_pool import ProviderPool
from whoosh_modern.embeddings.fastembed_provider import FastEmbedProvider

pool = ProviderPool(
    provider_factory=lambda: FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5"),
    pool_size=4,
)

app = SearchApplication(
    source=source,
    embedding_provider=pool,
    storage=FileStorage("indexdir"),
)
app.build("indexdir")
```

Amélioration attendue : throughput parallèle vs provider unique (à mesurer sur votre matériel).

## SearchApplication vs SearchView

`SearchApplication` est un wrapper simplifié autour de `SearchView`. Utilisez `SearchApplication` pour la plupart des cas de production. Utilisez `SearchView` directement lorsque vous avez besoin d'un contrôle plus fin du cycle de vie d'indexation.

| Fonctionnalité | SearchApplication | SearchView |
|----------------|-------------------|------------|
| Découverte de schéma | ✅ automatique | ✅ automatique |
| Validation | ✅ automatique | ✅ automatique |
| Rafraîchissement incrémental | ❌ | ✅ `refresh()` |
| Réindexation complète | ❌ | ✅ `reindex()` |
| Évolution de schéma | ❌ | ✅ `evolve_schema()` |
| Middleware personnalisé | ❌ | ✅ `middleware=` |
| Facettes | ❌ | ✅ `facets=` |
| Remplacements de champs | ❌ | ✅ `fields=` |
| Intégration du stockage | ✅ automatique | ✅ via `StorageMiddleware` |

## Fonctionnement de l'intégration du stockage

Lorsque `storage` est un `FileStorageProvider` (exposé sous le nom `FileStorage`), `SearchApplication` utilise son attribut public `root` comme répertoire d'index. Pour tous les autres providers (S3, Hybride, Snapshot), il se rabat sur un répertoire temporaire car Whoosh core nécessite un chemin filesystem pour `create_in()`.

Le routage réel des segments, le pointage de commit et la synchronisation du cache sont gérés par `StorageMiddleware` au niveau middleware, et non par le provider de stockage lui-même.

## Voir aussi

- [SearchView](/examples/search-view) — Vue de bas niveau avec rafraîchissement, réindexation et validation
- [Fournisseurs de stockage](/modern/storage-providers) — Backends de stockage enfichables
- [Recherche hybride](./hybrid-search.md) — Options de `hybrid_search()` et route `POST /hybrid-search`
- [Pipeline de middleware](/modern/middleware-pipeline) — Hooks d'indexation et de recherche transverses
- [Linguistique](/modern/linguistics) — Détection de langue et expansion de synonymes
- [Intégration des providers](/modern/provider-integration) — Guide de pipeline de bout en bout
- [Auto-indexation](/modern/auto-indexing) — Découverte de schéma et indexation pilotée par source de données
