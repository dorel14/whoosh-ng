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
        "allow_free_query": True,     # opt-in ; défaut None : autorisé avec un DeprecationWarning
    },
).create()
```

### Les requêtes libres sont dépréciées

Une `query` libre est l'entrée la plus risquée. `allow_free_query` fixe la politique :

- `None` (défaut en usage Python direct) : la requête s'exécute, avec un `DeprecationWarning`
  qui annonce que les requêtes libres exigeront `allow_free_query=True`. La requête est validée
  à la première utilisation et échoue de façon sûre : une requête dangereuse, vide ou illisible
  lève `UnsafeQueryError`. Seule exception : sans `sqlglot`, la requête s'exécute sans
  validation, avec l'avertissement et un message de journal, pour que les installations sans
  l'extra `sql` continuent de fonctionner.
- `True` : autorisée et validée (exige `sqlglot`).
- `False` : refusée avec `DataSourceSecurityError` (`code = "security_violation"`). C'est le
  réglage des chemins Studio et API, où seuls les administrateurs peuvent activer les requêtes
  libres.

Après une version mineure, le défaut deviendra le refus. Le mode table (SQL généré à partir
d'une table et de colonnes) est le chemin normal et arrive au prochain sprint.
