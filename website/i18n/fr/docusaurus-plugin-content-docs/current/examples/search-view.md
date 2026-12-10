---
title: "SearchView"
sidebar_position: 250
---

# SearchView

`SearchView` intègre une source de données avec l'indexation Whoosh.

## Usage basique

```python
from whoosh_modern.views import SearchView
from whoosh_modern.data_sources.sql import SQLSource
import sqlite3

conn = sqlite3.connect("benchmark/benchmark_data.db")
source = SQLSource(
    connection=conn,
    query="SELECT * FROM reuters_articles",
    incremental_field="article_date",
    id_field="id",
)

view = SearchView(
    name="reuters",
    source=source,
)

# Créer l'index
ix = view.build("indexdir")
```

## Rafraîchissement incrémental

```python
# Réindexation complète
count = view.reindex()

# Rafraîchissement incrémental
count = view.refresh()
```

## Propager les suppressions (suppression logique)

`refresh()` ne voit que les lignes dont `incremental_field` a avancé : une
ligne supprimée par `DELETE` n'atteint jamais l'index. Utilisez plutôt une
colonne de suppression logique : renseignez-la (et mettez à jour
`incremental_field`) quand une ligne est supprimée, puis passez-la en
`deleted_column`. `SQLSource` et `SQLAlchemySource` alors :

- ignorent les lignes supprimées dans `iter_documents()`, `stream_batches()`
  et `iter_changes()`, donc une construction complète ne les indexe jamais ;
- les signalent via `iter_change_events(since)` sous forme d'événements
  `Change` de type `"delete"`, identifiés par `id_field` (qui devient
  obligatoire).

`SearchView.refresh()` détecte les sources qui implémentent
`iter_change_events` et retire de l'index les documents supprimés, par
`id_field`. Déclarez `id_field` comme `unique` pour qu'une mise à jour
remplace l'ancien document au lieu de le dupliquer.

```python
import sqlite3

from whoosh.fields import ID
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.views import SearchView

conn = sqlite3.connect("data/articles.db")
# articles(id TEXT, title TEXT, updated_at TEXT, deleted_at TEXT NULL)
source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    incremental_field="updated_at",
    id_field="id",
    deleted_column="deleted_at",  # non NULL = supprimé
)
view = SearchView(
    name="articles",
    source=source,
    fields={"id": ID(stored=True, unique=True)},
    incremental_field="updated_at",
)
view.build("indexdir")

# Plus tard, l'application supprime logiquement une ligne :
conn.execute(
    "UPDATE articles SET deleted_at = datetime('now'), updated_at = datetime('now') "
    "WHERE id = '42'"
)
conn.commit()

view.refresh()  # le document 42 est retiré de l'index
```

Vous pouvez aussi consommer les événements vous-même, par exemple pour
alimenter un autre système :

```python
from datetime import datetime

for change in source.iter_change_events(since=datetime(2024, 1, 1)):
    if change.kind == "delete":
        print("supprimé", change.doc_id)
    else:
        print("ajouté ou modifié", change.document)
```

Toute source peut participer en implémentant le protocole
`ChangeEventDataSource` (`whoosh_modern.data_sources.changes`) : une seule
méthode `iter_change_events(since)` qui produit `Change.upsert(document, doc_id)`
ou `Change.delete(doc_id)`.

## Validation

```python
results = view.validate()
for result in results:
    print(f"Niveau {result.level}: {'PASS' if result.passed else 'FAIL'}")
```

## Mode strict

```python
view = SearchView(
    name="strict",
    source=source,
    strict=True,  # Lever ValidationError en cas d'échec
)
```

## Sources asynchrones

Avec une source qui a `astream_batches` ou `aiter_documents` (par exemple
`AsyncSQLAlchemySource`), utilisez les versions async `abuild`, `arefresh` et
`areindex`. La lecture se fait sur la boucle d'événements ; toutes les écritures
d'index passent par un thread dédié. La validation échantillonne les 100
premiers documents. Les sources sans méthode async exécutent la version
bloquante dans un thread de travail : le même code marche pour toute source.

```python
import asyncio

from whoosh.fields import ID
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
from whoosh_modern.views import SearchView


async def main() -> None:
    async with AsyncSQLAlchemySource(
        "sqlite+aiosqlite:///articles.db",
        "SELECT * FROM articles",
        incremental_field="updated_at",
        id_field="id",
    ) as source:
        view = SearchView(
            "articles",
            source,
            incremental_field="updated_at",
            fields={"id": ID(stored=True, unique=True)},  # needed for updates
        )
        ix = await view.abuild("indexdir_view")
        print(ix.doc_count(), "documents")
        print(await view.arefresh(), "refreshed")  # first refresh re-reads everything
        print(await view.arefresh(), "refreshed")  # nothing new since the watermark


asyncio.run(main())
```

`arefresh` suit la même règle de filigrane que `refresh` : la synchro suivante
démarre après la plus haute valeur de `incremental_field` vue. Une source donnée
sous forme d'`AsyncEngine` ne doit pas être utilisée sur une autre boucle en même
temps ; voir [Sources de données](data-sources.md) pour la voie bloquante
`SyncSourceAdapter`.
