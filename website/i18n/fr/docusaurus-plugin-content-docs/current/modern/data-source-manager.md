---
title: "Contrat des sources et registre de connecteurs"
sidebar_position: 74
---

# Contrat des sources et registre de connecteurs

> **Module :** `whoosh_modern.data_sources` (`capabilities`, `contract`, `errors`, `registry`)

Toutes les sources de données suivent le même contrat : quelques méthodes
obligatoires, des méthodes optionnelles, et une liste de *capacités* qui dit
quelles méthodes optionnelles fonctionnent. Les connecteurs (`csv`, `sql`,
`rest`, ...) sont listés dans un registre qui construit les sources à partir
d'un `DataSourceConfig` et permet à des paquets tiers d'ajouter les leurs. Rien
ici ne change le fonctionnement des sources existantes ni de
`DataSourceConfig.create()`.

## Capacités

`capabilities_of(source)` renvoie un `frozenset[Capability]`.

| Capacité | Signification |
|---|---|
| `SCHEMA` | `discover_schema()` / `adiscover_schema()` |
| `SCAN` | `iter_documents()` / `aiter_documents()` |
| `STREAM_BATCHES` | `stream_batches()` |
| `GET_BY_ID` | `get(doc_id)` |
| `INCREMENTAL` | `iter_changes(since)` |
| `CHANGE_EVENTS` | `iter_change_events(since)` (ajouts et suppressions) |
| `COUNT` | `document_count()` |
| `VALIDATE` | `validate()` |
| `HEALTH_CHECK` | `health_check()` |
| `CLOSE` | `close()` / `aclose()` |
| `ASYNC` | `aiter_documents()` |

```python
from whoosh_modern.data_sources.capabilities import Capability, capabilities_of
from whoosh_modern.data_sources.fast_csv import FastCSVSource

caps = capabilities_of(FastCSVSource("articles.csv"))
Capability.INCREMENTAL in caps   # True
Capability.GET_BY_ID in caps     # False
```

Les capacités sont déduites des méthodes de la source : les sources existantes
et personnalisées n'ont rien à changer. Une source qui possède une méthode
qu'elle ne peut pas honorer définit `capabilities()` pour le dire ;
`capabilities_of` utilise alors cette réponse. `derive_capabilities(source)`
donne l'ensemble déduit, point de départ pratique :

```python
from whoosh_modern.data_sources.capabilities import Capability, derive_capabilities

class MySource:
    ...
    def capabilities(self):
        return derive_capabilities(self) - {Capability.INCREMENTAL}
```

`JSONSource` et `IterableSource` (sans `changes_factory`) le font : leur
`iter_changes` existe par compatibilité avec le protocole mais ne renvoie jamais
de changement.

## Méthodes optionnelles

Ces protocoles sont dans `whoosh_modern.data_sources.contract` et sont
`runtime_checkable`.

### `validate()`

`ValidatableDataSource.validate()` vérifie la configuration, la connectivité et
le schéma **sans lire toute la source** et renvoie un `ValidationReport`. Elle ne
lève pas d'exception pour une mauvaise configuration : les échecs vont dans le
rapport.

```python
report = source.validate()
report.ok          # False si une vérification est au niveau "error"
report.errors      # liste de CheckResult(name, level, message, field)
report.warnings
report.to_dict()   # sérialisable en JSON, pour une API ou une interface
report.raise_if_invalid()   # lève SourceValidationError
```

Implémentée pour CSV (fichier, encodage, en-tête, `id_field`,
`incremental_field`), JSON (fichier, syntaxe, champs), SQL (la requête est un
`SELECT`, elle s'exécute avec `LIMIT 0`, colonnes) et REST (URL, méthode,
pagination, tailles ; `validate(check_connection=True)` récupère aussi la
première page).

### `get(doc_id)`

`LookupDataSource.get(doc_id)` renvoie un document ou `None`. Elle exige
`id_field` et compare la valeur stockée et sa forme texte : `get("2")` trouve
l'id `2`. Implémentée là où c'est peu coûteux : `SQLSource` (sous-requête
filtrée), et `JSONSource`, `IterableSource`, `PydanticSource`, `PandasSource`,
`PolarsSource` (parcours de données en mémoire ou petites). Les sources qui ne
peuvent pas le faire à bas coût ne la définissent pas et ne déclarent pas
`GET_BY_ID`.

### `close()`

`ClosableDataSource.close()` libère connexions et handles et peut être appelée
deux fois sans risque. `close_source(source)` l'appelle si elle existe et ne fait
rien sinon ; `await aclose_source(source)` préfère `aclose()`.
`SQLSource.close()` ferme les connexions supplémentaires créées par son pool. La
connexion que vous fournissez reste ouverte : c'est à vous de la fermer. Une
connexion ouverte par la source elle-même (à partir d'une chaîne de connexion
dans une configuration, `owns_connection=True`) est fermée aussi.

## Erreurs

Toutes les erreurs de connecteur héritent de `DataSourceError` : les `except`
existants continuent de fonctionner. Celles que lève `DataSourceConfig.create()`
héritent aussi de `ValueError`, ce qu'elle levait avant. Chacune a un `code`
stable :

| Erreur | `code` | Levée quand |
|---|---|---|
| `ConnectorNotFound` | `connector_not_found` | le type n'est pas enregistré (`.available` liste les types) |
| `ConnectorConfigError` | `connector_config_invalid` | un paramètre obligatoire manque ou est invalide |
| `ConnectorUnavailable` | `connector_unavailable` | une dépendance optionnelle manque (`.extra` nomme l'extra pip) |
| `ConnectionFailed` | `connection_failed` | le backend est injoignable |
| `SourceValidationError` | `source_validation_failed` | `report.raise_if_invalid()` sur un rapport en échec |

```python
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import ConnectorUnavailable

try:
    DataSourceConfig(type="sqlalchemy", connection="sqlite://").create()
except ConnectorUnavailable as exc:
    print(exc.code, exc.extra)   # connector_unavailable models
```

## Le registre de connecteurs

```python
from whoosh_modern.data_sources.registry import get_registry

registry = get_registry()
for info in registry.connectors():
    print(info.id, info.display_name, sorted(c.value for c in info.capabilities))

info = registry.get("sql")
info.required_params     # ('connection', 'query')
info.install_hint()      # '' (stdlib) ; "pip install 'whoosh-ng[models]'" pour sqlalchemy
info.to_dict()           # sérialisable en JSON
```

Un `ConnectorInfo` contient l'id, le nom affiché, la description, la catégorie
(`file`, `database`, `api`, `memory`, `orm`), les `params` (`ParamSpec` avec
`required`), les `capabilities`, l'`extra` pip ou les paquets `requires`, et les
`limitations`. Le registre est pré-rempli avec tous les types intégrés : `csv`,
`json`, `sql`, `sqlalchemy`, `sqlalchemy_async`, `rest`, `graphql`, `parquet`,
`pandas`, `polars`, `pydantic`, `peewee`, `tortoise`, `iterable` et
`async_iterable`.

Lister les connecteurs n'importe aucune dépendance optionnelle : les fabriques
sont résolues par chemin pointé la première fois qu'une source est construite.

`DataSourceConfig.create()` et `DataSourceEngine` (la section `data_source` de
`WhooshNGConfig`) construisent tous deux via le registre : ils gèrent donc les
mêmes types, connecteurs tiers compris. Les paramètres libres des connecteurs
tiers vont dans `options`, sur `DataSourceConfig` et sur
`DataSourceConfigModel`.

## Publier un connecteur tiers

Déclarez un point d'entrée dans le groupe `whoosh_ng.connectors`. Il est séparé
de `whoosh_ng.plugins` (plugins de recherche) et les anciens groupes `whoosh.*`
ne sont pas lus.

```toml
# pyproject.toml de votre paquet
[project.entry-points."whoosh_ng.connectors"]
acme = "acme_whoosh.connector:connector_info"
```

La cible est un `ConnectorInfo`, un appelable qui en renvoie un, ou un appelable
qui en renvoie plusieurs :

```python
# acme_whoosh/connector.py
from whoosh_modern.data_sources.capabilities import Capability
from whoosh_modern.data_sources.registry import (
    ConnectorInfo,
    ParamSpec,
    connector_param_values,
)

PARAMS = (ParamSpec("token", required=True), ParamSpec("region"))


def _factory(config):
    from acme_whoosh.source import AcmeSource   # importez votre SDK ici, pas au niveau du module

    return AcmeSource(**connector_param_values(config, PARAMS))


connector_info = ConnectorInfo(
    id="acme",
    display_name="Acme CRM",
    factory=_factory,                 # ou "acme_whoosh.connector:_factory"
    params=PARAMS,
    capabilities=frozenset({Capability.SCHEMA, Capability.SCAN}),
    extra="acme",
)
```

Les utilisateurs écrivent alors `DataSourceConfig(type="acme", options={"token": "..."})`.
`connector_param_values` lit chaque paramètre dans `options`, puis dans les
champs de la configuration, et lève `ConnectorConfigError` si un paramètre
obligatoire manque.

Le groupe est lu une seule fois, à la première recherche d'un id inconnu ou au
premier listage. Un point d'entrée défaillant est journalisé et ignoré, jamais
levé, et un id tiers ne peut pas remplacer un connecteur intégré. Si la fabrique
lève `ImportError`, l'utilisateur reçoit un `ConnectorUnavailable` avec
l'indication d'installation construite depuis `extra` ou `requires`.

Vous pouvez aussi enregistrer en code : `get_registry().register(info)`.

## Notes de comportement

- `DataSourceEngine` ne construisait que `csv`, `json`, `sql`, `rest` et
  `parquet` et ignorait `id_field`, `incremental_field`, `document_path` et les
  réglages de pagination. Il gère désormais tous les types enregistrés et les
  applique.
- `SQLSource.close()` est nouvelle. Elle ne ferme jamais une connexion que vous
  avez fournie ; elle ferme celle qu'elle a ouverte depuis une chaîne de
  connexion de configuration.

## API REST

```python
from whoosh_modern.data_sources.rest import RESTSource

source = RESTSource(
    "https://shop.example.com/v1/products?active=1",
    auth={"type": "bearer", "token": token},  # ou basic, ou api_key avec un "header" facultatif
    pagination="page",            # page, offset, cursor, next, ou None
    page_param="p",               # les noms que cette API utilise
    size_param="per_page",
    flatten=True,                 # {"brand": {"name": ...}} devient "brand.name"
)
source.probe()                    # listes de documents, pagination et total de la première réponse
```

- `document_path` est trouvé s'il n'est pas donné : la réponse elle-même, `results`, `data`, `items`..., sinon la liste d'objets la plus probable. Une réponse sans aucune liste est une erreur.
- `next` suit le lien de la réponse (`next`, `@odata.nextLink`, l'en-tête `Link`, ou `next_path`).
- Une lecture est complète ou échoue. Elle ne s'arrête pas parce qu'une page est plus courte que demandé, car un serveur peut limiter la taille ; `max_pages` l'arrête volontairement.
- Un serveur occupé (429, 502, 503, 504) est rappelé, après le délai qu'il indique, quatre fois au plus.
- Les redirections et les pages suivantes restent sur le même serveur : les identifiants ne partent nulle part ailleurs. Les réponses sont limitées à 50 Mo. Seul `GET` est pris en charge.

## Sécurité SQL

> **Module :** `whoosh_modern.data_sources.sql_safety` (extra `sql` : `pip install "whoosh-ng[sql]"`)

Une requête SQL saisie dans une interface ou une API est une entrée non fiable. Les sources SQL
ont désormais trois couches de défense.

### Validateur SELECT seul

`validate_select_only(sql, dialect=None)` analyse le texte avec `sqlglot` (jamais une
expression régulière : `'a;b'` et `/* ; DROP TABLE t */` sont traités correctement) et accepte
uniquement :

- une seule instruction ;
- un `SELECT`, un `WITH ... SELECT` ou une opération ensembliste (`UNION`, ...) de selects.

Il refuse tout nœud DML ou DDL, où qu'il soit (CTE modifiantes, `SELECT INTO`,
`INTO OUTFILE`, `COPY`, `ATTACH`, `PRAGMA`, `SET`, `FOR UPDATE`) et tout appel d'une fonction de
`FORBIDDEN_FUNCTIONS` (`pg_read_file`, `lo_import`, `dblink`, `load_extension`, `LOAD_FILE`,
`pg_sleep`, ...). Il lève `UnsafeQueryError` (`code = "unsafe_sql"`, un `DataSourceError`).
Sans `sqlglot`, il lève une `ImportError` qui donne la commande d'installation.

L'ancien contrôle était `query.startswith("SELECT")` : il refusait une requête `WITH` valide et
laissait passer `SELECT 1; DROP TABLE x` avec les pilotes qui acceptent plusieurs instructions.

### Sessions en lecture seule

`SQLSafety(read_only=True)` s'applique à chaque connexion que la source ouvre (une chaîne de
connexion dans une configuration, une URL donnée à `AsyncSQLAlchemySource`, un moteur que vous
passez avec `safety=`) :

| Base | Réglage |
|---|---|
| SQLite | `PRAGMA query_only = ON` |
| PostgreSQL | `SET default_transaction_read_only = on` |
| MySQL / MariaDB | `SET SESSION TRANSACTION READ ONLY` |

Un objet connexion que vous passez vous-même n'est pas modifié, sauf si vous donnez `safety=`.

### Délais et aperçu

| Base | Limite de durée d'une instruction |
|---|---|
| SQLite | `busy_timeout` et un gestionnaire de progression qui interrompt l'instruction |
| PostgreSQL | `statement_timeout` |
| MySQL / MariaDB | `max_execution_time` (`max_statement_time` sur MariaDB) |

`statement_timeout_ms` est un nombre entier de millisecondes, au moins 1 (une fraction est
arrondie au supérieur, donc jamais 0, qui signifie « aucune limite »).

`preview(limit=None)` ne renvoie que les premières lignes, plafonnées par `preview_limit`
(100 par défaut).

Sur les moteurs SQLite asynchrones (`aiosqlite`), la session est en lecture seule et
`busy_timeout` s'applique, mais la limite de durée d'instruction n'est pas appliquée : un
avertissement est journalisé. Utilisez PostgreSQL, MySQL ou une source SQLite synchrone si vous
avez besoin d'une limite stricte.

La limite SQLite ne compte que le temps d'exécution de l'instruction, par thread : un
consommateur lent entre deux lectures n'épuise pas le budget.

### Configuration

Tous les réglages se trouvent dans `DataSourceConfig.options` (ou `options:` dans la
configuration YAML/JSON lue par `ConfigEngine`) :

```python
from whoosh_modern.data_sources.config import DataSourceConfig

source = DataSourceConfig(
    type="sql",
    connection="sqlite:///shop.db",
    query="SELECT * FROM products",
    options={
        "read_only": True,            # défaut
        # "statement_timeout_ms": 30000,  # optionnel, ex. 30000 ; défaut : aucune limite
        "busy_timeout_ms": 5000,      # SQLite seulement
        "preview_limit": 100,
        "allow_free_query": True,     # requis pour une requête libre ; défaut None : refusé
    },
).create()
```

### Les requêtes libres exigent un opt-in explicite

Une `query` libre est l'entrée la plus risquée. `allow_free_query` fixe la politique :

- `None` (défaut) : refusée avec `DataSourceSecurityError`, comme `False`, avec un message qui
  demande `allow_free_query=True`.
- `True` : autorisée et validée (exige `sqlglot`).
- `False` : refusée avec `DataSourceSecurityError` (`code = "security_violation"`). C'est le
  réglage des chemins Studio et API, où seuls les administrateurs peuvent activer les requêtes
  libres.

Depuis la 8.0, le défaut est le refus. Le mode table ci-dessous (SQL généré
à partir d'une table et de colonnes) est le chemin normal.

## Mode table SQL

> **Modules :** `whoosh_modern.data_sources.sql_table`, `sql_introspection`, `secrets`
> (extra `sql` : `pip install "whoosh-ng[sql]"`)

`SQLTableSource` lit une table sans aucun texte SQL fourni par l'utilisateur. Les requêtes sont
construites avec `select()` de SQLAlchemy sur la table réfléchie : les noms sont quotés par le
dialecte, les valeurs sont des paramètres liés, et les noms de table, de schéma et de colonne
doivent aussi respecter `[A-Za-z_][A-Za-z0-9_]*` (tout le reste, comme `a; DROP TABLE x`, est
refusé avant toute connexion). Les sessions sont en lecture seule et utilisent le même délai
d'instruction que le mode requête.

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.sql_table import SQLTableSource

source = SQLTableSource(
    "postgresql://app:${env:DB_PASSWORD}@db/shop",
    table="articles",
    schema="public",                  # optionnel
    columns=["id", "title", "updated_at"],  # sous-ensemble optionnel ; doit contenir la clé
    incremental_field="updated_at",   # optionnel
    batch_size=1000,
)
for doc in source.scan_from(store=FileCheckpointStore(".checkpoints")):
    ...
```

La même source via le registre : `DataSourceConfig(type="sql_table", connection=url,
id_field=..., incremental_field=..., options={"table": "articles", "schema": ..., "columns":
[...], "batch_size": 500, "statement_timeout_ms": 30000}).create()`.

### Pagination par clé (keyset) et clé de la table

Un scan complet n'utilise jamais `OFFSET`. Chaque page est `WHERE clé > dernière ORDER BY clé
LIMIT n` : le coût d'une page reste constant sur les grandes tables. La clé est, dans l'ordre :
`id_field` (clé primaire ou colonne unique non nulle), `key_columns`, la clé primaire (une clé
composite est acceptée), ou la première clé unique sans colonne nulle. Une table sans aucune de
ces clés est refusée avec `NoUsableKeyError` (`code = "no_usable_key"`) : ajoutez une clé, ou
donnez `key_columns=["client", "article"]`. Ces colonnes sont vérifiées sur toute la table avant la
première page, et refusées si une valeur est vide ou répétée. `sample(limit)` lit quelques lignes
sans avoir besoin de clé.

`scan_from(checkpoint=None, store=None, key=None, save_every=1000)` reprend après un
`Checkpoint` (la clé de la dernière ligne terminée). Avec un store, la progression est
enregistrée toutes les `save_every` lignes et à la fin ou à la fermeture du scan : un scan
interrompu repart là où il s'est arrêté (au moins une fois : la ligne en cours est livrée de
nouveau). Un checkpoint écrit pour une autre table ou une autre clé est refusé.

`iter_changes(since)` trie par `(incremental_field, clé)` : les lignes qui partagent la dernière
valeur de l'exécution précédente ne sont ni perdues ni répétées. Les lignes dont la valeur
incrémentale est `NULL` ne sont pas retournées (utilisez un scan complet) ; les suppressions ne
sont pas détectées. `since` vaut `None`, un scalaire, un tuple `(valeur, clé)` ou un
`Checkpoint` ; `source.checkpoint` contient la position à repasser la fois suivante. Les valeurs
sont comparées telles que la base les stocke : les dates SQLite gardées en texte fonctionnent.

`get(id)` exige une clé d'une seule colonne ; `document_count()`, `discover_schema()` (types
Whoosh d'après les types des colonnes), `validate()` et `health_check()` existent comme pour les
autres sources.

### Découvrir les tables et les colonnes

`sql_introspection` interroge le catalogue de la base via `sqlalchemy.inspect`, de la même façon
sur SQLite, PostgreSQL et MySQL :

```python
from sqlalchemy import create_engine
from whoosh_modern.data_sources.sql_introspection import describe_table, list_tables

engine = create_engine("sqlite:///shop.db")
list_tables(engine)                       # ('articles', 'tags')  (vues exclues)
info = describe_table(engine, "articles")
info.primary_key                          # ('id',)
info.columns[1]                           # ColumnInfo(name='slug', type='VARCHAR(40)', nullable=False, ...)
info.unique_keys, info.single_column_keys()
```

`list_schemas`, `list_tables(bind, schema=None)` et `describe_table(bind, table, schema=None)`
renvoient des dataclasses figées (`TableInfo`, `ColumnInfo`, `UniqueKey`) ; `alist_tables`,
`alist_schemas` et `adescribe_table` font de même sur un `AsyncEngine`.

### Références de secrets

whoosh-NG ne stocke jamais de secret. Une chaîne de connexion peut contenir une référence,
résolue seulement à l'ouverture de la première connexion :

| Forme | Signification |
|---|---|
| `env:DB_URL` (valeur entière) | la variable d'environnement `DB_URL` |
| `keyring:whoosh/db` (valeur entière) | l'entrée du trousseau, service `whoosh`, utilisateur `db` |
| `postgresql://u:${env:DB_PASSWORD}@db/app` | en ligne, encodée en pourcentage dans l'URL |

`keyring` est optionnel (`pip install "whoosh-ng[keyring]"`) ; sans lui, une référence
`keyring:` lève `ConnectorUnavailable` qui nomme l'extra. Une variable ou une entrée absente
lève `SecretResolutionError` (`code = "secret_unresolved"`) qui nomme la référence, jamais une
valeur. `repr()`, `metadata()`, `name` et les messages d'erreur montrent la référence ou l'URL
masquée (`user:***@host`), jamais le mot de passe. `SecretRef("env:VAR").resolve()` et
`resolve_secrets(texte)` sont disponibles pour votre propre code.

Le mode table est testé sur SQLite ; PostgreSQL a un test facultatif (`WHOOSH_NG_POSTGRES_URL`
et un pilote synchrone) et MySQL n'est pas testé en CI.

## Rapport de découverte de schéma

`whoosh_modern.discovery.analyze()` lit un échantillon borné de n'importe quel itérable de dicts
ou de n'importe quelle source de données et renvoie un `SchemaReport`, avant tout mapping vers
un index.

```python
from whoosh_modern.discovery import analyze

report = analyze(source, sample_size=500)   # défaut : 1000 lignes
report.id_candidates                        # ("id", "sku", "ext_id")
report.field("price").normalized_type       # "float"
report.to_dict()                            # sérialisable en JSON ; SchemaReport.from_dict() le relit
```

Chaque `FieldReport` contient le `source_type` déclaré, un `normalized_type` dans un vocabulaire
fermé (`string`, `int`, `float`, `bool`, `date`, `datetime`, `json`, `binary`, `null`, `mixed`),
la nullabilité et le taux de null, le nombre de valeurs distinctes (une borne basse si
`distinct_bounded` est vrai), quelques exemples tronqués (les valeurs binaires sont masquées),
les rôles candidats (`id`, `text`, `numeric`, `metadata`, `date`) et un type de champ Whoosh
suggéré. Les chaînes ISO 8601 comptent comme `date` ou `datetime`.

Chaque attribut porte une provenance dans `FieldReport.provenance` :

| Provenance | Sens | Exemple |
|---|---|---|
| `guaranteed` | déclaré par la source | type de colonne SQL, `NOT NULL`, clé primaire ou unique |
| `estimated` | calculé sur l'échantillon | taux de null, champ unique dans l'échantillon |
| `inferred` | heuristique | un nom qui se termine par `id` |

Avec un `SQLTableSource`, les colonnes et clés déclarées sont fusionnées en `guaranteed`, même
pour une table vide. Avec de simples dicts, rien n'est garanti. `id_candidates` liste d'abord les
clés garanties, puis les champs uniques et sans null dans l'échantillon, puis les simples
suppositions sur le nom. La taille d'échantillon vaut par défaut l'option `discovery_sample_size`
de la source si elle existe ; elle ne change pas `DataSourceConfig.sample_size`.

`key_candidates` répond à une autre question : quels champs, ensemble, identifient une ligne. Il
contient les clés déclarées par la source (`is_declared_key(...)`), sinon les plus petits groupes,
de trois champs au plus, uniques dans l'échantillon : `(("commande", "ligne"),)`. `check_key(rows,
columns)` compte les lignes dont l'identifiant est vide ou répété.

## Datasets et mapping de champs

`whoosh_modern.datasets` transforme un rapport de découverte en définition stockée et
réutilisable : un `Dataset` regroupe une référence de source, un champ id, un `MappingSpec` et des
paramètres d'index. Tout est en données JSON simples (ni callables, ni instances Whoosh).

```python
from whoosh_modern.datasets import Dataset, FileDatasetStore, MappingSpec, SourceRef
from whoosh_modern.discovery import analyze

mapping = MappingSpec.from_report(analyze(rows))  # proposition à relire
ds = Dataset(
    name="books",
    source_ref=SourceRef("csv", {"path": "books.csv"}),
    id_field="isbn",
    mapping=mapping,
)
assert ds.validate() == []          # liste de DatasetIssue, vide si utilisable
schema = ds.build_schema()
saved = FileDatasetStore("datasets").save(ds)   # version 1
```

Chaque `FieldMapping` porte `source`, `target` (renommage), `role` (`id`, `text`, `keyword`,
`numeric`, `date`, `boolean`, `metadata`, `stored`, `vector`, `exclude`), `convert` (un nom de
`COERCIONS` ; un nom inconnu est refusé), `on_error`, `required`, un nom d'`analyzer` optionnel et
des `options` JSON. `MappingSpec.compile()` renvoie le contrat `FieldSpec` par champ cible.
Un identifiant peut réunir plusieurs champs : `MappingSpec.from_report(report,
report.key_candidates[0])` ajoute un champ `id` avec `parts=("commande", "ligne")`, de valeur
`1001|2`. Les autres concaténations et l'extraction ne sont pas gérées ; le rôle `vector` enregistre seulement
`dimension` et `model` et ne crée aucun champ d'index.

Un dataset ne contient jamais de secret : les options du connecteur n'acceptent que des références
`env:` / `keyring:`. Un mot de passe en clair, une URL avec identifiants ou une chaîne
`password=...` lève `DatasetError`. `validate()` signale un connecteur inconnu, un champ id absent
ou sans rôle `id`, des cibles en double, etc., avant toute création.

`FileDatasetStore` écrit un fichier `<name>.json` par dataset, de façon atomique. `save()` stocke
`version + 1` ; sauvegarder depuis une version périmée lève `DatasetConflictError` : rechargez et
recommencez.

### D'une source à un dataset

Les connecteurs sont stricts par défaut : un fichier CSV est en UTF-8 et séparé par des virgules,
sauf indication contraire. `whoosh_modern.datasets.propose` contient les réglages qui lisent la
plupart des fichiers réels, et propose un mapping. Search Studio s'en sert, et il fonctionne sans
Studio :

```python
from whoosh_modern.datasets.propose import file_ref, preview_source, propose_dataset

dataset = propose_dataset("commandes", file_ref("commandes.csv"))  # un Dataset, à relire puis indexer
found = preview_source(file_ref("commandes.csv"))                  # rapport, lignes et mapping
```

| Fonction | Résultat |
|---|---|
| `file_ref(path, **settings)` | Séparateur, encodage, virgule décimale et types détectés ; une valeur fausse ne rejette pas sa ligne |
| `table_ref(connection, table, schema)` | Une minute au plus par page de lignes |
| `api_ref(api, path, **settings)` | Un chemin qui ne peut pas sortir de l'URL de l'API |
| `preview_source(ref)` | 1 000 lignes, leurs champs et un mapping avec identifiant |
| `set_role(field, role, kind)` | Le même champ pour un autre usage, avec sa conversion |
| `keep_choices(proposed, kept)` | Les choix d'un dataset appliqués à une source plus récente |

`encoding="auto"` fonctionne aussi sur les connecteurs CSV et JSON seuls : UTF-8, UTF-16, sinon
Windows-1252.

## Synchronisation

`whoosh_modern.sync` exécute la source d'un dataset vers son index et conserve l'historique. Un
`SyncManager` a besoin d'un `DatasetStore`, de l'index (ou d'un callable qui le renvoie pour un
dataset), d'un `JobStore` (`FileJobStore`, fichiers JSON) et d'un `CheckpointStore`
(`FileCheckpointStore`).

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.sync import FileJobStore, SyncManager

manager = SyncManager(
    FileDatasetStore("datasets"), index, FileJobStore("sync"), FileCheckpointStore("checkpoints")
)
run = manager.run("books", "full")          # ou "incremental" (défaut)
run.status, run.counters                    # succeeded / partial / failed, read/created/updated/deleted/errors/unreadable
manager.history("books")                    # dernières exécutions, la plus récente d'abord
manager.delete_dataset("books")             # définition, tâche, historique, checkpoint ; pas l'index
```

- **Modes.** `full` lit toutes les lignes et les upserte. `incremental` lit ce qui a changé depuis
  le checkpoint enregistré, via `iter_changes(since)` de la source (par exemple `sql_table` avec un
  `incremental_field`) ou `iter_change_events(since)` ; une source sans l'un ni l'autre est
  refusée avec une erreur claire, utilisez `full`. De même pour une source dont
  l'`incremental_field` est vide (un dataset CSV ou `sql_table` sans ce champ) : l'exécution est
  enregistrée en `failed` au lieu d'un succès vide.
- **Une absence n'est pas une suppression.** Les documents absents de la source ne sont jamais
  supprimés. Seuls les événements de suppression explicites (un `Change` source de type `delete`,
  par exemple une ligne supprimée logiquement) suppriment.
- **Idempotence et livraison.** Les écritures passent par `BatchIndexWriter.apply_changes` : rejouer
  les mêmes lignes est sans effet. Le checkpoint n'est enregistré qu'après un commit réussi
  (au moins une fois) : une exécution en échec le laisse intact. Une exécution `full` réussie
  l'efface, donc la prochaine incrémentale repart du début des changements.
- **Mapping.** Les lignes passent par le `MappingSpec` du dataset (renommages, `COERCIONS`,
  `on_error`). Une ligne rejetée compte comme une erreur et l'exécution finit `partial` ; un échec
  de la source ou du commit finit `failed`. Les échantillons d'erreurs sont bornés (10) et
  masqués : les secrets (`env:` / `keyring:`) ne sont résolus qu'à la construction de la source et
  masqués dans tous les messages stockés.
- **Une exécution à la fois par dataset.** Un `run()` concurrent lève `SyncError`.
- **Planification.** `manager.schedule("books", 3600, "incremental")` stocke un `SyncJob` ;
  `manager.due()` liste les jobs à lancer et `manager.run_due()` les exécute (déclencheur
  `scheduled`). Le manager ne démarre aucun thread : appelez `run_due()` depuis cron, APScheduler
  ou une simple boucle.

## Voir aussi

- [Source CSV](./csv-source.md) — options, types et points de reprise
- [Source SQLAlchemy asynchrone](./data-sources-async.md) — source base de données asynchrone
- [Intégration des providers](./provider-integration.md) — guide du pipeline pour tous les providers
- [Configuration Engine](./configuration-engine.md) — couche de configuration
- [Sources de données](../examples/data-sources.md) — exemples pour chaque source
