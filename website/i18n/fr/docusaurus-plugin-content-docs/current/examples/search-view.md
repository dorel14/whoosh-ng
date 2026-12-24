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
    allow_free_query=True,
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
    deleted_column="deleted_at",  # non NULL = supprimé,
    allow_free_query=True,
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

## Contrats de schéma et qualité des données

`SearchView` accepte trois valeurs de `schema_mode` :

| Mode | Schéma |
|---|---|
| `"merge"` (défaut) | Schéma découvert, dont les types donnés dans `fields=` remplacent ceux découverts |
| `"discover"` | Schéma découvert uniquement. `fields=` doit être vide (sinon `ValueError`) |
| `"contract"` | `fields=` uniquement (`ValueError` si vide). La découverte vérifie seulement que la source fournit tous les champs requis, avant toute écriture (sinon `ValidationError`) |

`exclude=[...]` retire des champs découverts du schéma (`merge` et `discover`).

Dans `fields=`, un `FieldSpec` déclare le type et le traitement des valeurs qui ne conviennent pas :

| Option | Comportement |
|---|---|
| `field` | Champ Whoosh (instance, classe ou alias) |
| `coerce` | Nom dans `COERCIONS` (`int`, `float`, `bool`, `date`, `datetime`, `str`) ou fonction |
| `on_error` | `"null"` (défaut) : le champ est omis ; `"default"` : utilise `default` ; `"skip_document"` : le document est écarté ; `"raise"` : `ValidationError` |
| `default` | Valeur utilisée quand `on_error="default"` |
| `keep_raw` | Nom d'un champ stocké seul qui reçoit la valeur brute de la source |
| `required` | En mode `contract`, la source doit fournir le champ (défaut `True`) |

Exemple : un catalogue musical dont la colonne `year` est du texte avec des valeurs sales comme `"invalid-year"`.

```python
from whoosh.fields import ID, NUMERIC, TEXT
from whoosh_modern.schema_contract import FieldSpec
from whoosh_modern.views import SearchView

view = SearchView(
    name="albums",
    source=source,  # lignes : (1, "Nevermind", "1991"), (2, "Red", "invalid-year")
    schema_mode="contract",
    fields={
        "id": ID(stored=True, unique=True),
        "title": FieldSpec(TEXT(stored=True)),
        "year": FieldSpec(
            NUMERIC(int, stored=True),
            coerce="int",
            on_error="null",
            keep_raw="year_raw",
        ),
    },
    on_quality_issue=lambda field, raw, exc: print(field, raw, exc),
)
ix = view.build("indexdir")

report = view.quality_report()
print(report.rejected)  # {"year": 1}
print(report.samples)   # {"year": ["invalid-year"]}
```

Les années valides deviennent des nombres (filtres par intervalle et tri
fonctionnent). La valeur sale est omise de `year` et conservée dans `year_raw`.

- `on_quality_issue(field, raw_value, error)` est appelé pour chaque valeur rejetée, quelle que soit la politique `on_error`.
- `quality_report()` renvoie un `QualityReport` (`rejected`, `samples`, `skipped_documents`, `total_rejected`, `to_dict()`). Il est remis à zéro au début de chaque build, refresh et reindex, et `refresh()` applique les mêmes specs.
- Un champ simple (hors `FieldSpec`) lève toujours `ValidationError` sur une valeur qu'il ne peut pas contenir.
- `QualityReport.sample_limit` (défaut 20) plafonne le nombre d'échantillons distincts conservés par champ.

## Dérive de schéma

La source peut changer après la construction de l'index (colonne ajoutée, supprimée ou retypée). `schema_drift()` redécouvre le schéma de la source et renvoie un `SchemaDiff` (`added`, `removed`, `changed` ; faux si les schémas concordent). Les sources qui mettent leur schéma en cache (pandas, polars, SQLAlchemy, Peewee, Tortoise, SQLAlchemy asynchrone) exposent `reset_schema()`, appelé d'abord pour relire la source.

```python
diff = view.schema_drift()
if diff:
    print(diff.summary())  # ex. "added: author"
```

`on_drift` décide ce que font `refresh()` et `arefresh()`, avant toute écriture :

| `on_drift` | Comportement |
|---|---|
| `"warn"` (défaut) | Journalise la dérive et rafraîchit |
| `"raise"` | Lève `SchemaDriftError` (sous-classe de `SchemaMismatchError`, avec `.diff`) ; rien n'est écrit. Reconstruire pour appliquer le nouveau schéma |
| `"ignore"` | Aucune vérification |

Toute autre valeur lève `ValueError`. Les règles `fields`, `exclude` et `schema_mode` sont les mêmes que pour `build()`. En mode `contract`, seuls comptent les champs requis du contrat que la source ne fournit plus, signalés dans `removed`.

`schema_metadata.json`, dans le répertoire de l'index, contient `schema_version`, `schema_fingerprint` et `updated_at`.

## Mode strict

```python
view = SearchView(
    name="strict",
    source=source,
    strict=True,  # Lever ValidationError en cas d'échec
)
```

## Évolution du schéma

Ajouter des champs à un index existant sans réindexation complète :

```python
view = SearchView(name="articles", source=source)
view.build("indexdir")

# Ajouter un champ
view.evolve_schema({
    "new_field": TEXT(stored=True),
})
```

Les champs déjà présents dans l'index ne sont pas touchés. Les champs ajoutés sont enregistrés dans `view.fields` (en `FieldSpec` optionnel en mode `contract`) : les rafraîchissements suivants les remplissent, `schema_drift()` ne les signale pas, et `schema_fingerprint` est mis à jour. Les documents existants restent sans ces champs jusqu'à leur mise à jour ou une réindexation.

### Vérification de la version du schéma

```python
view = SearchView(name="articles", source=source, schema_version="2.1")
view.build("indexdir")

# La version stockée correspond-elle ?
if not view.check_schema_version():
    print("Version de schéma différente, envisager une réindexation")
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
        allow_free_query=True,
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
`SyncSourceAdapter`, et [Source SQLAlchemy asynchrone](../modern/data-sources-async.md)
pour la source elle-même.
