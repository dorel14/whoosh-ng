---
title: "Guide de migration"
sidebar_position: 70
---

# Guide de migration

Ce guide vous aide à migrer depuis Whoosh legacy ou Whoosh-Reloaded 3.x vers Whoosh-NG 8.0.

> **Version cible** : 8.0.0. Voir [Passer à la 8.0](#passer-à-la-80), [Passer à la 7.0](#passer-à-la-70), [Passer à la 6.0](#passer-à-la-60) et le [CHANGELOG](https://github.com/dorel14/whoosh-ng/blob/master/CHANGELOG.md).

## Passer à la 8.0

La 8.0 retire les API que la 7.x avait dépréciées. Chaque point ci-dessous est un changement cassant :

- **Les requêtes SQL libres exigent un opt-in.** `SQLSource`, `SQLAlchemySource` et `AsyncSQLAlchemySource` lèvent `DataSourceSecurityError` pour une `query` libre, sauf si vous passez `allow_free_query=True` (ou si vous le fixez dans les `options` d'un `DataSourceConfig` ou d'un fichier YAML). La requête est maintenant validée à la construction de la source. Le mode table (`type="sql_table"`) n'a pas besoin d'opt-in. `warn_free_query` et l'argument `warn` de `check_query` disparaissent.
- **`whoosh.utils` est supprimé.** Importez `run_sync`, `maybe_await`, `call_maybe_async`, `is_async_callable` et `run_async_from_sync` depuis `whoosh.util` (ou `whoosh.util.async_utils`).
- **`CacheMiddleware` et `SynonymMiddleware` sont supprimés.** Utilisez les backends de cache de `whoosh_modern.cache` (`CacheBackend`, `MemoryCacheBackend`) à la place de `CacheMiddleware`, et `SynonymExpansionMiddleware` (`whoosh_modern.linguistics.synonyms`) à la place de `SynonymMiddleware`.
- **Les anciens groupes d'entry points de plugins ne sont plus lus.** `PluginManager` ne lit que `whoosh_ng.plugins` ; déplacez vers ce groupe les plugins déclarés sous `whoosh.plugins`, `whoosh.datasources`, `whoosh.vector.providers`, `whoosh.middlewares`, `whoosh.embeddings`, `whoosh.language` ou `whoosh.apps`. `LEGACY_GROUPS` est supprimé et `STANDARD_GROUPS` vaut maintenant `("whoosh_ng.plugins",)`.

## Mise à jour depuis la 7.0.x

Corrections de bugs qui changent le comportement sur un index existant :

- **Une reconstruction complète remplace le contenu de l'index.** `SearchView.build()`, `reindex()`, `abuild()`, `areindex()` et `SearchApplication.build()` ajoutaient de nouveau tous les documents de la source à un index existant : un second build dupliquait tous les documents et gardait ceux supprimés de la source. Ils remplacent maintenant le contenu, et les anciens segments sont supprimés au commit. Si vous comptiez sur un second `build()` pour ajouter des documents, utilisez `refresh()` ou le `BatchIndexWriter`.
- **Les colonnes décimales donnent un champ float.** La découverte de schéma donnait un `NUMERIC` entier à une colonne dont les valeurs échantillonnées sont des `float` ou des `Decimal` (par exemple une colonne SQL `numeric(10, 2)`) : `1.50` était indexé `1`. Une telle colonne donne maintenant `NUMERIC(float)`. Un index construit avant à partir d'une telle colonne ne correspond plus au schéma découvert : `build()` lève `SchemaMismatchError` par défaut. Reconstruisez-le avec `on_schema_change="rebuild"`, ou gardez l'ancien type avec une surcharge (`fields={"price": NUMERIC(int)}`).

## Passer à la 7.0

### Changement cassant : requêtes multi-termes classées

`Prefix`, `Wildcard`, `Regex` et `FuzzyTerm` utilisent désormais `constantscore=False` par défaut : les résultats sont classés comme un `OR` des termes développés, sur tous les index. Avant la 7.0, le défaut était `constantscore=True`, mais le score constant ne s'appliquait que sur les petits index (jusqu'à 5000 documents) ou au-delà de 1024 termes développés ; sinon, les résultats étaient quand même classés avec BM25, si bien qu'une même requête se classait différemment selon la taille de l'index.

Pour garder un score constant, passez `constantscore=True`. Il donne maintenant à chaque résultat le boost de la requête, sur tous les index :

```python
from whoosh.query import Prefix

ranked = Prefix("title", "pyth")                        # défaut 7.0 : classé
flat = Prefix("tags", "lang-", constantscore=True)     # chaque résultat vaut le boost
```

Les chaînes analysées par `QueryParser` (`pyth*`, `te?t`, `/regex/`, `word~`) suivent le nouveau défaut. Voir [Langage de requête](query.md).

### Autres changements de comportement à vérifier

Ce sont des corrections de bugs, mais les résultats peuvent changer après la mise à jour :

- **Les chaînes de requête cherchent dans tous les champs `TEXT`.** `SearchApplication.search`, `HybridSearcher.search` et l'endpoint `/search` de `whoosh_fastapi` analysaient une chaîne de requête sur le premier champ du schéma par ordre alphabétique seulement. Ils cherchent maintenant dans tous les champs `TEXT` (tous les champs indexés s'il n'y en a aucun). Passez une `Query` déjà analysée pour limiter les champs.
- **Stemmers Snowball, version 3.** Les nouveaux index utilisent des stemmers alignés sur Snowball 3 (danois, anglais, portugais, hongrois, finnois, espagnol). Les index existants gardent les racines avec lesquelles ils ont été construits : leur schéma enregistre la version du stemmer. Reconstruisez un index pour utiliser les nouvelles racines. Voir [Racinement](stemming.md).
- **Les versions des bibliothèques de stemmers sont enregistrées.** Ouvrir un index construit avec une autre version de PyStemmer ou snowballstemmer émet `StemmerVersionWarning`, car certains mots peuvent avoir une autre racine. Voir [Fournisseurs de racinisation](../modern/stemming-providers.md).

## Passer à la 6.0

Changements cassants depuis la dernière version (pieds de commit `BREAKING CHANGE:`) :

- `WhooshNGConfig.embedding` vaut désormais `None` par défaut au lieu d'un `EmbeddingConfig` utilisant `libembedding`. Les embeddings sont optionnels : une configuration qui comptait sur les embeddings implicites doit ajouter une section `embedding:`. Une section `embedding:` sans fournisseur utilise toujours `libembedding`.

Voir la [politique de stabilité](../stability.md) pour les dépréciations et suppressions, et le [guide de sécurité](../security.md) pour la confiance accordée aux index.

## Depuis Whoosh 1.x/2.x (Legacy)

### Chemins d'import

| Legacy | Whoosh-NG |
|--------|-----------|
| `import whoosh` | `import whoosh` |
| `from whoosh.index import create_in` | `from whoosh.index import create_in` |
| `from whoosh.fields import Schema, TEXT` | `from whoosh.fields import Schema, TEXT` |

L'API core est intentionnellement stable. La plupart du code existant fonctionne sans modification.

## Depuis Whoosh-Reloaded 3.x

Aucun changement cassant. Whoosh-NG est une continuation de Whoosh-Reloaded.

### Migration optionnelle des plugins

```python
# Ancien
from whoosh_modern.vector.numpy_provider import NumpyProvider

# Nouveau (via registre)
from whoosh.vector import NumpyProvider
from whoosh.registry import VectorRegistry

VectorRegistry.register("numpy", NumpyProvider(), "mon_app")
```

### SchemaBuilder (nouveau dans 6.0)

```python
# Ancien
schema = Schema(title=TEXT(stored=True), content=TEXT)

# Nouveau (API fluent)
from whoosh.fields import SchemaBuilder

schema = (
    SchemaBuilder()
    .field("title", TEXT(stored=True))
    .field("content", TEXT)
    .build()
)
```

## Méthode de migration middleware (nouveau dans 6.0)

```python
from whoosh.middleware import Middleware, MiddlewareContext

class LoggingMiddleware(Middleware):
    def before_search(self, context: MiddlewareContext):
        print(f"Query: {context.query}")
        return context

# Envelopper le writer/searcher existant
writer = apply_middleware_to_writer(ix.writer(), [LoggingMiddleware()])
```

## Mettre à niveau un ancien index

`upgrade_index` copie un index écrit par une ancienne version de Whoosh (2.x, Whoosh-NG 5.x) vers un nouveau répertoire au format courant. Seuls les documents vivants sont copiés (les supprimés sont écartés), le résultat est optimisé en un seul segment et, par défaut, comparé à la source (nombre de documents, champs stockés, termes de chaque champ indexé). L'index source n'est jamais modifié.

```python
from whoosh.upgrade import upgrade_index

report = upgrade_index("ancien_index", "nouvel_index")
print(report.doc_count, report.segments_before, "->", report.segments_after)
```

Ou en ligne de commande :

```bash
whoosh-ng-upgrade-index ancien_index nouvel_index [--indexname NOM] [--no-verify]
```

La destination ne doit pas exister ou doit être vide, et doit différer de la source. Un échec de comparaison lève `UpgradeVerificationError` (sous-classe de `whoosh.index.IndexError`) ; la CLI affiche le message et quitte avec le code 1.

## Liste de vérification

1. **Mettre à jour les dépendances**:
   ```bash
   pip install --upgrade whoosh-ng
   ```

2. **Exécuter les tests**:
   ```bash
   uv run pytest tests/ -q
   ```

3. **Mettre à jour les dépendances optionnelles** (si plugins utilisés):
   ```bash
   pip install "whoosh-ng[models,vector,embeddings,api]"
   ```

4. **Revoir le middleware**: Envisagez d'ajouter du middleware pour les préoccupations transverses

## Dépréciations

| Fonctionnalité | Statut | Remplacement |
|----------------|--------|--------------|
| `whoosh_modern.vector` | Déprécié | `whoosh.vector` |
| `whoosh.store` brut | Déprécié | `whoosh.backends` |
| Utilisation directe de `SegmentWriter` | Découragé | Utilisez `IndexWriter` |

## Compatibilité

Whoosh-NG maintient la compatibilité ascendante. Si vous trouvez un changement cassant, signalez-le comme une issue.
