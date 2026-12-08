---
title: "Guide de migration"
sidebar_position: 70
---

# Guide de migration

Ce guide vous aide à migrer depuis Whoosh legacy ou Whoosh-Reloaded 3.x vers Whoosh-NG 6.0.

> **Version cible** : 6.0.0. Voir [Passer à la 6.0](#passer-à-la-60) et le [CHANGELOG](https://github.com/dorel14/whoosh-ng/blob/master/CHANGELOG.md).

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
