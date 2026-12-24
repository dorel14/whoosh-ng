---
title: "Sources de données"
sidebar_position: 253
---

# Sources de données

Whoosh-NG fournit une couche de sources de données flexible pour l'indexation de documents à partir de bases de données SQL, d'API REST, d'API GraphQL, de fichiers et d'autres fournisseurs.

## Protocole DataSource

Toutes les sources implémentent le protocole `DataSource` :

```python
from whoosh_modern.data_sources import DataSource

class DataSource(Protocol):
    @property
    def name(self) -> str: ...

    def discover_schema(self) -> Schema: ...
    def iter_documents(self) -> Iterator[Document]: ...
    def document_count(self) -> int: ...
    def metadata(self) -> Mapping[str, Any]: ...
```

### Protocoles de capacités

| Protocole | Description |
|----------|-------------|
| `DataSource` | Protocole de base : nom, schéma, itération, métadonnées |
| `IncrementalDataSource` | Supporte `iter_changes(since)` |
| `AsyncDataSource` | Diffusion asynchrone via `aiter_documents()` |
| `RefreshableDataSource` | Support de `refresh()` |
| `CountableDataSource` | `document_count()` |
| `MetadataDataSource` | `metadata()` |
| `ObservableDataSource` | Callbacks d'observation pour les changements de documents |

---

## SQLSource

`SQLSource` se connecte aux bases de données SQL et restitue les documents depuis les résultats de requête, avec pooling de connexions automatique.

### Utilisation de base

```python
from whoosh_modern.data_sources.sql import SQLSource
import sqlite3

conn = sqlite3.connect("mydb.db")
source = SQLSource(
    connection=conn,
    query="SELECT * FROM products",
    allow_free_query=True,
)

schema = source.discover_schema()
for doc in source.iter_documents():
    print(doc["title"], doc["price"])

count = source.document_count()
```

### Pooling de connexions

```python
from whoosh_modern.data_sources.sql import SQLSource

source = SQLSource(
    connection="sqlite:///mydb.db",
    query="SELECT * FROM products",
    pool_size=10,
    pool_recycle=3600,
    allow_free_query=True,
)
```

### GROUP BY

```python
source = SQLSource(
    connection=conn,
    query="""
        SELECT category, COUNT(*) as doc_count,
               AVG(price) as avg_price
        FROM products GROUP BY category
    """,
    allow_free_query=True,
)
```

### JOINs avec alias

```python
source = SQLSource(
    connection=conn,
    query="""
        SELECT p.id AS product_id, p.name AS product_name,
               c.name AS category_name
        FROM products p
        JOIN categories c ON p.category_id = c.id
    """,
    allow_free_query=True,
)
```

### Synchronisation incrémentale

```python
from datetime import datetime

source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    allow_free_query=True,
)

for doc in source.iter_changes(since=datetime(2025, 1, 1)):
    print(doc["id"], doc["updated_at"])
```

### Sécurité

- **Les identifiants sont filtrés par liste blanche.** `incremental_field`, `id_field` et
  `deleted_column` doivent respecter `[A-Za-z_][A-Za-z0-9_]*` (lettres ASCII, chiffres,
  tirets bas). Ils sont vérifiés dans le constructeur et quotés partout où du SQL est généré.
  `"id)--"`, `"a;b"`, `"x/**/y"`, `"a b"` et les noms non ASCII lèvent `DataSourceError`.
  Les mots-clés comme `select` restent des noms de colonne valides (ils sont quotés).
- **Les requêtes sont vérifiées.** La `query` doit être un seul `SELECT` en lecture seule
  (validé avec `sqlglot`, extra `sql`), les connexions ouvertes depuis une configuration sont en
  lecture seule, et des délais d'instruction peuvent être fixés. Une `query` libre est
  refusée sauf si vous passez `allow_free_query=True`. Ne la construisez jamais à partir
  d'une saisie utilisateur. Voir [Sécurité SQL](../modern/data-source-manager.md#sécurité-sql).
- **Les secrets sont masqués.** `repr()`, `name`, `metadata()` et les messages de log des
  sources, de `DataSourceConfig` et de `DataSourceConfigModel` remplacent mots de passe,
  jetons, clés d'API et identifiants d'URL par `***` (`postgresql://bob:***@host/db`).
  Utilisez `whoosh_modern.data_sources.secrets.redact()` pour vos propres logs.
- **Chaînes de connexion.** Dans un fichier de configuration, `connection` peut être
  `sqlite:///chemin/base.db` ou un chemin `.db` / `.sqlite` (ouvert avec `sqlite3`), ou toute
  autre URL SQLAlchemy (SQLAlchemy requis, `pip install "whoosh-ng[models]"`).

### SQLAlchemySource

```python
from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
from sqlalchemy import create_engine

engine = create_engine("postgresql://user:pass@localhost/mydb")
source = SQLAlchemySource(
    engine=engine,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    allow_free_query=True,
)
```

### AsyncSQLAlchemySource

`AsyncSQLAlchemySource` lit depuis un `AsyncEngine` SQLAlchemy sans bloquer la
boucle d'événements, pour FastAPI et les autres applications asyncio.
Installez l'extra `sqlalchemy-async` et un pilote async (`aiosqlite`,
`asyncpg`, ...) :

```bash
pip install "whoosh-ng[sqlalchemy-async]" aiosqlite
```

Passez une URL (la source crée le moteur et le ferme avec `aclose()` ou à la
fin du `async with`) ou un `AsyncEngine` existant (vous restez chargé de le
libérer). Les lignes arrivent par paquets de `fetch_size`.

```python
import asyncio
import os

from whoosh.index import create_in
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource


async def build_index() -> None:
    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///data/articles.db",  # ou "postgresql+asyncpg://..."
        "SELECT id, title, body, updated_at FROM articles",
        incremental_field="updated_at",
        id_field="id",
        fetch_size=500,
        allow_free_query=True,
    ) as source:
        schema = await source.adiscover_schema()
        print(await source.adocument_count(), "documents")

        os.makedirs("indexdir", exist_ok=True)
        ix = create_in("indexdir", schema)
        writer = ix.writer()
        async for batch in source.astream_batches(batch_size=500):
            # L'indexation sollicite le CPU : hors de la boucle d'événements.
            await asyncio.to_thread(lambda b=batch: [writer.add_document(**d) for d in b])
        await asyncio.to_thread(writer.commit)


asyncio.run(build_index())
```

Les lectures incrémentales suivent l'ordre keyset sur
`(incremental_field, id_field)`. Après chaque ligne, `source.watermark` vaut
`(updated_at, id)` ; repassez les deux valeurs pour reprendre exactement là où
vous vous êtes arrêté, même si plusieurs lignes partagent un horodatage :

```python
async def sync(source: AsyncSQLAlchemySource, since, since_id=None) -> tuple:
    async for doc in source.aiter_changes(since, since_id):
        ...  # mettre à jour l'index
    return source.watermark  # à conserver pour la prochaine exécution
```

Les paramètres liés vont dans `params` (marqueurs `:nom`) :

```python
source = AsyncSQLAlchemySource(
    engine,
    "SELECT * FROM articles WHERE lang = :lang",
    params={"lang": "fr"},
    allow_free_query=True,
)
```

Voir [Source SQLAlchemy asynchrone](../modern/data-sources-async.md) pour le
streaming et la pagination par clé, la contre-pression et les chiffres du
benchmark.

### Indexer une source async avec `aindex`

`aindex` diffuse une source asynchrone vers un index avec une mémoire bornée :
une tâche productrice lit des lots dans une file de `queue_size` éléments
pendant qu'un thread d'écriture unique les indexe (la boucle d'événements n'est
jamais bloquée). En cas d'erreur ou d'annulation de la tâche, le générateur de
lecture est fermé (les connexions retournent au pool), l'écriture est annulée et
l'index reste valide avec seulement les documents déjà validés (`commit_every`).

```python
import asyncio
import os

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.indexing import aindex


async def main() -> None:
    schema = Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True), body=TEXT)
    os.makedirs("indexdir", exist_ok=True)
    ix = create_in("indexdir", schema)

    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT CAST(id AS TEXT) AS id, title, body FROM articles",
        allow_free_query=True,
    ) as source:
        report = await aindex(
            source,
            ix,
            batch_size=500,
            commit_every=10,  # keep committed batches if the run is interrupted
            queue_size=4,  # at most 4 batches in memory between read and write
            callback=lambda r: print(r.documents, "documents"),
        )
    print(report.documents, report.batches, f"{report.elapsed_seconds:.2f}s")


asyncio.run(main())
```

`AsyncBatchIndexWriter` est la brique de plus bas niveau
(`aadd_batch`, `aupdate_batch`, `adelete_batch`, `aapply_changes`, `aclose`,
`acancel`) ; chaque appel s'exécute sur un thread dédié.

### Utiliser une source async depuis du code bloquant

`SyncSourceAdapter` donne à une source asynchrone l'interface bloquante de
`DataSource` (`discover_schema`, `iter_documents`, `stream_batches`,
`iter_changes`, `document_count`, `health_check`) : elle fonctionne donc avec
`SearchView.build()` synchrone. La source tourne sur une boucle d'événements
privée dans un thread daemon. Sortir d'une boucle `for` avant la fin ferme le
générateur asynchrone.

```python
from whoosh_modern.data_sources import SyncSourceAdapter
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.views import SearchView

# Pass a URL (not an AsyncEngine): the engine is then created on the adapter's loop.
with SyncSourceAdapter(
    AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT * FROM articles",
        incremental_field="updated_at",
        id_field="id",
        allow_free_query=True,
    )
) as source:
    view = SearchView("articles", source, incremental_field="updated_at")
    ix = view.build("indexdir_sync")
    print(ix.doc_count(), "documents")
    for batch in source.stream_batches(4):
        print(len(batch))
```

Deux règles :

- N'appelez pas l'adaptateur (ni `AsyncBridge`) depuis un thread qui exécute une
  boucle d'événements : `RuntimeError`. En code async, utilisez l'API async
  (`aindex`, `SearchView.abuild`).
- Affinité de boucle : un `AsyncEngine` ne doit pas être utilisé sur deux boucles
  en même temps. Donnez une URL à `AsyncSQLAlchemySource` plutôt qu'un moteur que
  vous utilisez ailleurs : le moteur est alors créé sur la boucle de l'adaptateur.

Pour du code entièrement bloquant sans l'adaptateur, `SQLAlchemySource` reste disponible.


### PeeweeSource

```python
from whoosh_modern.data_sources.peewee_ds import PeeweeSource
from peewee import SqliteDatabase

db = SqliteDatabase("mydb.db")
source = PeeweeSource(
    database=db,
    model=MyArticleModel,
    fields=["id", "title", "content"],
)
```

### TortoiseSource (async)

```python
from whoosh_modern.data_sources.tortoise_ds import TortoiseSource

source = TortoiseSource(
    model="myapp.models.Article",
    fields=["id", "title", "content"],
)
```

---

## Sources alimentées par l'application

`IterableSource` et `AsyncIterableSource` indexent les lignes que l'application lit
elle-même. Utilisez-les quand whoosh-ng ne doit pas posséder de connexion à la base,
par exemple dans une API où seule l'API parle à la base, via sa propre `AsyncSession`.

Chaque source garde une *fabrique*, une fonction qui renvoie les lignes. La fabrique
est rappelée à chaque lecture : la source peut donc être lue plusieurs fois, et le
constructeur ne fait aucune entrée-sortie. Quand une lecture s'arrête tôt
(échantillonnage du schéma, tâche annulée), le générateur de l'application est fermé,
ce qui libère sa session.

```python
from whoosh_modern.data_sources.iterable import AsyncIterableSource
from whoosh_modern.indexing import BatchIndexWriter


async def track_rows():
    async with sessionmaker() as session:  # la session propre à l'application
        result = await session.stream(select(Track))
        async for track in result.scalars():
            yield {"id": str(track.id), "title": track.title, "year": track.year}


async def changed_rows(since):
    async with sessionmaker() as session:
        result = await session.stream(select(Track).where(Track.updated_at > since))
        async for track in result.scalars():
            yield {"id": str(track.id), "title": track.title, "updated_at": track.updated_at}


source = AsyncIterableSource(
    track_rows,
    name="tracks",
    changes_factory=changed_rows,
    id_field="id",
    incremental_field="updated_at",
)

with BatchIndexWriter(ix) as writer:
    async for batch in source.astream_batches(500):
        writer.add_batch(batch)
last_sync = source.watermark

# Plus tard : mettre à jour ce qui a changé depuis la dernière synchronisation.
with BatchIndexWriter(ix) as writer:
    writer.update_batch([doc async for doc in source.aiter_changes(last_sync)])
last_sync = source.watermark
```

Options (les deux classes) :

| Option | Description |
|---|---|
| `factory` | Fonction renvoyant un itérable (sync) ou un itérable asynchrone (async) de lignes |
| `changes_factory` | Fonction prenant `since` et renvoyant les lignes modifiées ; active `iter_changes()` / `aiter_changes()` |
| `row_mapper` | Transforme une ligne en document, ou renvoie `None` pour l'ignorer (peut être une coroutine pour la source async) |
| `schema` | Schéma renvoyé par `discover_schema()` au lieu d'en inférer un à partir d'un échantillon |
| `id_field` | Champ d'identifiant unique du document, pour les mises à jour |
| `incremental_field` | Champ dont la dernière valeur devient `source.watermark` pendant un flux de changements |
| `sample_size`, `overrides`, `exclude` | Options d'inférence du schéma, comme pour les autres sources |

`IterableSource` fonctionne de la même façon avec une fonction ou un générateur
classique, par exemple `IterableSource(lambda: rows)`. Les deux peuvent aussi être
créées avec `DataSourceConfig(type="iterable", factory=...)` ou
`type="async_iterable"` ; la fabrique se définit dans le code, pas dans un fichier
de configuration.

## RESTSource

`RESTSource` récupère les documents depuis des API REST avec pagination et authentification.

### Utilisation de base

```python
from whoosh_modern.data_sources.rest import RESTSource

source = RESTSource(
    url="https://api.example.com/v2/products",
    method="GET",
    headers={"Authorization": "Bearer your_token"},
    pagination="page",
    page_size=50,
)

schema = source.discover_schema()
for doc in source.iter_documents():
    print(doc["name"], doc["price"])
```

### Stratégies de pagination

| Stratégie | Paramètres |
|----------|-----------|
| `page` | `?page=N&size=M` |
| `offset` | `?offset=N&limit=M` |
| `cursor` | `?cursor=XYZ&size=M` |

### Authentification

```python
# Bearer token
source = RESTSource(
    url="https://api.example.com/data",
    headers={"Authorization": "Bearer your_token"},
)

# API key
source = RESTSource(
    url="https://api.example.com/data",
    headers={"X-API-Key": "your_api_key"},
)

# Basic auth
import base64
creds = base64.b64encode(b"user:pass").decode()
source = RESTSource(
    url="https://api.example.com/data",
    headers={"Authorization": f"Basic {creds}"},
)
```

### Document Path

Pour les réponses API imbriquées :

```python
source = RESTSource(
    url="https://api.example.com/api/v2/products",
    document_path="data.results",
    pagination="page",
)
```

---

## GraphQLSource

```python
from whoosh_modern.data_sources.graphql import GraphQLSource

source = GraphQLSource(
    url="https://api.example.com/graphql",
    query="""
        query GetProducts($limit: Int!, $offset: Int!) {
            products(limit: $limit, offset: $offset) {
                id
                name
                price
            }
        }
    """,
    pagination="offset",
    page_size=100,
    headers={"Authorization": "Bearer your_token"},
)
```

---

## Sources de fichiers

### FastCSVSource

```python
from whoosh_modern.data_sources.fast_csv import FastCSVSource

source = FastCSVSource(
    file_path="data/products.csv",
    id_field="id",
    incremental_field="updated_at",
)
```

### JSONSource

```python
from whoosh_modern.data_sources.json import JSONSource

source = JSONSource(file_path="data/products.json")
# ou fichier JSONL
source = JSONSource(file_path="data/logs.jsonl", format="jsonl")
```

### ParquetSource

```python
from whoosh_modern.data_sources.parquet_ds import ParquetSource

source = ParquetSource(
    file_path="data/large_dataset.parquet",
    engine="pyarrow",
    batch_size=1000,
)
```

### PandasSource

```python
from whoosh_modern.data_sources.pandas_ds import PandasSource
import pandas as pd

df = pd.read_csv("data/products.csv")
source = PandasSource(dataframe=df)
```

### PolarsSource

```python
from whoosh_modern.data_sources.polars_ds import PolarsSource
import polars as pl

df = pl.read_csv("data/products.csv")
source = PolarsSource(dataframe=df)
```

---

## DataSourceConfig

Pour une configuration programmatique :

```python
from whoosh_modern.data_sources.config import DataSourceConfig

config = DataSourceConfig(
    type="sql",
    connection="sqlite:///mydb.db",
    query="SELECT * FROM products",
    id_field="id",
    incremental_field="updated_at",
    options={"allow_free_query": True},  # requête SQL libre : opt-in depuis la 8.0
)

source = config.create()
```

### Sources de données disponibles

| Classe | Type | Dépendances |
|-------|------|-------------|
| `SQLSource` | Bases SQL | `sqlite3` (stdlib) |
| `SQLAlchemySource` | SQLAlchemy | `sqlalchemy` |
| `AsyncSQLAlchemySource` | Tout pilote SQLAlchemy async (asyncio) | `sqlalchemy[asyncio]` + pilote |
| `RESTSource` | API REST | aucune (stdlib `urllib`) |
| `GraphQLSource` | API GraphQL | aucune (stdlib `urllib`) |
| `FastCSVSource` | Fichiers CSV | aucune |
| `JSONSource` | JSON/JSONL | aucune |
| `ParquetSource` | Parquet | `pyarrow` ou `pandas` |
| `PandasSource` | DataFrames pandas | `pandas` |
| `PolarsSource` | DataFrames Polars | `polars` |
| `PeeweeSource` | ORM Peewee | `peewee` |
| `TortoiseSource` | ORM Tortoise | `tortoise-orm` |
| `PydanticSource` | Modèles Pydantic | `pydantic` |
| `IterableSource` | Lignes produites par l'application | aucune |
| `AsyncIterableSource` | Lignes produites par l'application (asyncio) | aucune |

Pour le contrat commun (capacités, `validate()`, `get()`, `close()`), les codes d'erreur et le registre de connecteurs, dont la publication de votre propre connecteur, voir [Contrat des sources et registre de connecteurs](../modern/data-source-manager.md).

## Voir aussi

- [Source CSV](../modern/csv-source.md) — options, types et points de reprise
- [Intégration des providers](../modern/provider-integration.md) — guide du pipeline pour tous les providers
