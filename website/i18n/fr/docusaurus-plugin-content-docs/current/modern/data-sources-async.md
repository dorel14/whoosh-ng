---
title: "Source SQLAlchemy asynchrone"
sidebar_position: 73
---

# Source SQLAlchemy asynchrone

`AsyncSQLAlchemySource` lit des documents depuis un `AsyncEngine` SQLAlchemy
(PostgreSQL via `asyncpg`, SQLite via `aiosqlite`, MySQL via `asyncmy`, ...) sans
bloquer la boucle d'événements. Cette page explique quand l'utiliser, comment la
configurer, et comment elle s'articule avec `aindex` et les méthodes async de
`SearchView`.

## Quand l'utiliser

Utilisez-la quand votre application tourne déjà dans une boucle asyncio (FastAPI,
un worker en arrière-plan, un notebook) et que l'index doit être construit ou
rafraîchi pendant que la boucle continue de servir des requêtes. La boucle reste
libre : les lignes sont lues avec `await`, et chaque écriture d'index s'exécute
sur un thread dédié.

N'en attendez pas une indexation plus rapide. L'indexation Whoosh est liée au CPU,
et le chemin async ajoute une file et des passages de thread (voir
[Benchmark](#benchmark)). Pour un script ponctuel ou un traitement par lots,
`SQLAlchemySource` (bloquante) est plus simple et un peu plus rapide.

## Installation

```bash
pip install "whoosh-ng[sqlalchemy-async]" asyncpg   # ou aiosqlite
```

L'extra fournit `sqlalchemy[asyncio]` ; le pilote reste à votre choix.

## Configuration

Construisez la source directement, ou via `DataSourceConfig` :

```python
from whoosh_modern.data_sources.config import DataSourceConfig

source = DataSourceConfig(
    type="sqlalchemy_async",
    connection="postgresql+asyncpg://user:pass@localhost:5432/shop",
    query="SELECT id, title, body, updated_at FROM articles",
    incremental_field="updated_at",
    id_field="id",
    sample_size=5,
    options={"allow_free_query": True},  # requête SQL libre : opt-in depuis la 8.0
).create()
```

`DataSourceConfig` expose `connection` (une URL ou un `AsyncEngine`), `query`,
`incremental_field`, `id_field` et `sample_size`. La classe accepte aussi
`params`, `fetch_size`, `overrides`, `exclude` et `engine_options` :

```python
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource

source = AsyncSQLAlchemySource(
    "postgresql+asyncpg://user:pass@localhost:5432/shop",
    "SELECT * FROM articles WHERE lang = :lang",
    params={"lang": "fr"},
    fetch_size=2000,
    engine_options={"pool_size": 5},
    allow_free_query=True,
)
```

Une source construite depuis une URL possède son moteur : `aclose()` (ou la sortie
de `async with`) le libère. Un `AsyncEngine` que vous fournissez reste à vous.

La requête passe par `text()` de SQLAlchemy : écrivez `:nom` pour un paramètre lié
et `\:` pour un deux-points littéral (un littéral JSON comme `'{"a":1}'`, par
exemple).

`incremental_field` et `id_field` doivent être de simples noms de colonne. Ils sont
validés car ils sont placés dans le SQL ; les valeurs voyagent toujours en
paramètres liés.

### Découverte du schéma

`await source.adiscover_schema()` échantillonne les `sample_size` premières lignes
et déduit les types Whoosh des valeurs Python renvoyées par le pilote, par
exemple :

| Type PostgreSQL | Valeur Python | Champ Whoosh |
|---|---|---|
| `integer`, `bigint` | `int` | `NUMERIC` (int) |
| `numeric`, `double precision` | `Decimal`, `float` | `NUMERIC` (float) |
| `text`, `varchar`, `uuid` | `str`, `UUID` | `TEXT` |
| `jsonb` | `dict` | `KEYWORD` |
| `boolean` | `bool` | `BOOLEAN` |
| `timestamp`, `timestamptz`, `date` | `datetime`, `date` | `DATETIME` |

Les entiers au-delà de 32 bits (`bigint`) donnent un `NUMERIC` 64 bits, et une
colonne à valeurs décimales (`Decimal`, `float`) donne `NUMERIC(float)` : `1.50`
n'est pas tronqué en `1`. Seules les lignes échantillonnées sont inspectées : si
la première grande valeur ou valeur décimale arrive plus tard, passez un
`overrides`, par exemple
`overrides={"big": NUMERIC(int, bits=64), "price": NUMERIC(float)}`. Un `Decimal`
est indexé comme un `float` : au-delà de 15 chiffres significatifs, stockez la
valeur exacte dans un champ `STORED` ou `TEXT` séparé. Utilisez `exclude=[...]`
pour écarter des colonnes. `SearchView` convertit pour vous les
valeurs `Decimal`, `UUID` et `jsonb` ; `aindex` écrit les valeurs telles quelles,
donc castez-les dans la requête (`price::float8`, `uid::text`, `meta::text`) si
vous l'utilisez directement.

## Streaming et pagination par clé

Deux modes de lecture couvrent deux besoins.

- **Lectures complètes** (`aiter_documents`, `astream_batches`) : la requête
  s'exécute une fois et le résultat est streamé par `AsyncConnection.stream` en
  partitions de `fetch_size` lignes. La mémoire reste bornée à une partition, quelle
  que soit la taille de la table. Gardez un `ORDER BY` dans la requête si vous
  voulez un ordre stable.
- **Lectures incrémentales** (`aiter_changes`) : la requête est enveloppée et lue
  en ordre keyset sur `(incremental_field, id_field)` : lignes avec un horodatage
  supérieur, ou le même horodatage et un id supérieur. Pas d'`OFFSET` : le coût ne
  croît pas avec la position, et les lignes partageant un horodatage ne sont ni
  perdues ni lues deux fois.

## Synchronisation incrémentale avec `aiter_changes`

Après chaque ligne produite, `source.watermark` contient `(valeur incrémentale,
id)`. Stockez-le et repassez les deux parties pour reprendre exactement où vous
vous êtes arrêté :

```python
async def sync(source, since, since_id=None):
    async for doc in source.aiter_changes(since, since_id):
        ...  # mettre à jour l'index
    return source.watermark  # à conserver pour le prochain passage
```

`since_id` exige `id_field` ; `aiter_changes` exige `incremental_field`. Sinon,
`DataSourceError` est levée.

## Indexer avec `aindex`

`aindex` lit une source dans un index avec une mémoire bornée :

```python
from whoosh_modern.indexing import aindex

async with AsyncSQLAlchemySource(url, query, allow_free_query=True) as source:
    schema = await source.adiscover_schema()
    report = await aindex(
        source, ix, batch_size=1000, commit_every=10, queue_size=4
    )
print(report.documents, report.batches, report.elapsed_seconds)
```

Si l'exécution échoue ou si la tâche est annulée, le lecteur est fermé (les
connexions retournent au pool), l'écrivain est annulé, et l'index ne conserve que
les lots validés grâce à `commit_every`.

### Contre-pression

Une tâche productrice lit les lots dans une `asyncio.Queue` de `queue_size`
éléments pendant que le thread d'écriture les consomme. Quand l'indexation est plus
lente que la base, la file se remplit et le producteur attend sur `put`, ce qui
arrête la lecture : au plus `queue_size` lots (plus celui en cours d'écriture) sont
en mémoire. Augmentez `queue_size` pour absorber les pics, diminuez-le pour
plafonner la mémoire.

## Méthodes async de SearchView

`SearchView.abuild`, `arefresh` et `areindex` acceptent la source async et gardent
la validation, la qualité et la détection de dérive de leurs équivalents
bloquants :

```python
from whoosh.fields import ID
from whoosh_modern.views import SearchView

view = SearchView(
    "articles",
    source,
    incremental_field="updated_at",
    fields={"id": ID(stored=True, unique=True)},  # nécessaire pour les mises à jour
)
ix = await view.abuild("indexdir")
changed = await view.arefresh()
```

Déclarez une clé unique, comme ci-dessus, pour qu'une ligne rafraîchie remplace son
ancienne version au lieu d'ajouter un second document. Le premier `arefresh` après
`abuild` relit toute la source ; les suivants ne lisent que ce qui a changé.

## Benchmark

`benchmark/async_sqlalchemy_benchmark.py` indexe la même table générée avec
`SQLAlchemySource` (bloquante) et avec `AsyncSQLAlchemySource` plus `aindex` :

```bash
python benchmark/async_sqlalchemy_benchmark.py --rows 100000 --json result.json
python benchmark/async_sqlalchemy_benchmark.py --rows 50000 \
    --url postgresql+asyncpg://user:pass@localhost:5432/db
```

Avec `--url`, la source bloquante a besoin d'un pilote synchrone
(`psycopg[binary]`, ou `--sync-url`). Mesures sur un portable Windows 11, Python
3.12, PostgreSQL 17 dans un conteneur Docker local, une exécution chacune :

| Backend | Lignes | Source | Docs/s | Pic mémoire Python |
|---|---|---|---|---|
| SQLite (aiosqlite) | 100 000 | sync | 3 565 | 548 Mo |
| SQLite (aiosqlite) | 100 000 | async | 2 764 | 547 Mo |
| PostgreSQL (asyncpg) | 50 000 | sync | 3 076 | 274 Mo |
| PostgreSQL (asyncpg) | 50 000 | async | 2 069 | 274 Mo |

Ces chiffres dépendent du matériel, de la latence de la base et de la taille des
documents : ce sont des ordres de grandeur, pas des garanties. Ils montrent que
(a) le chemin async coûte 20 à 30 % de débit sur une base locale, car l'écrivain
Whoosh est le goulot et le chemin async ajoute une file et des passages de thread ;
et (b) le pic mémoire est identique, car il est dominé par le tampon de l'écrivain
Whoosh (`limitmb`), pas par la source. Ce que vous gagnez, c'est une boucle
d'événements libre. C'est avec la latence réseau d'une base distante que le
recouvrement lecture/écriture aide le plus.

## Voir aussi

- [Sources de données](../examples/data-sources.md) : toutes les sources, dont
  `AsyncSQLAlchemySource` et `SyncSourceAdapter`.
- [SearchView](../examples/search-view.md#sources-asynchrones) : `abuild`, `arefresh`,
  `areindex`.
- [Indexation moderne](modern-indexing.md) : `AsyncBatchIndexWriter`.
- [Contrat des sources et registre de connecteurs](./data-source-manager.md) — contrat des sources
- [Source CSV](./csv-source.md) — options, types et points de reprise
