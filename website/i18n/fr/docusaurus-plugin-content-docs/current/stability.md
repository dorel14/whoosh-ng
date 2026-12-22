---
title: "Stabilité de l'API et politique de dépréciation"
sidebar_position: 1
---

# Stabilité de l'API et politique de dépréciation

Whoosh-NG suit le [versionnage sémantique](https://semver.org). Les suppressions n'interviennent que dans une version majeure. Chaque nom public appartient à l'un des trois niveaux ci-dessous. Les paquets qui déclarent `__all__` (par exemple `whoosh` et `whoosh_modern.data_sources`) définissent ainsi leurs noms publics.

## Niveaux

### Stable

Protégé par semver : aucun changement cassant hors version majeure.

- Cœur `whoosh` : création et ouverture d'index (`whoosh.index`), champs et schéma (`whoosh.fields`), `whoosh.qparser`, `whoosh.query`, `whoosh.searching`, `whoosh.scoring`, `whoosh.highlight`, `whoosh.sorting` (tri et facettes).
- `whoosh_modern` : `SearchApplication` (`whoosh_modern.application`), `whoosh_modern.config` (`WhooshNGConfig`, `ConfigEngine`), `whoosh_modern.data_sources`, `BatchIndexWriter` (`whoosh_modern.indexing`), `whoosh_modern.models`, `whoosh_modern.views`, `whoosh_modern.facets`, `whoosh_modern.linguistics` (synonymes inclus).

### Expérimental

Peut changer, ou disparaître, dans une version **mineure**. Fixez la version mineure si vous en dépendez.

- `whoosh_modern.vector`, `whoosh_modern.embeddings`, recherche hybride (`whoosh_modern.searching`).
- `whoosh_modern.storage` (S3, stockage hybride).
- Fournisseurs de `whoosh_modern.autocomplete`.
- `whoosh_modern.profiling`.
- Le middleware Prometheus (`whoosh.middleware.metrics`).
- `whoosh_fastapi` et `whoosh_admin`.

### Interne

Aucune garantie, même en version corrective.

- Tout nom commençant par `_`.
- `whoosh.backends` (non branché sur `whoosh.index`).
- `whoosh.util`, `whoosh.utils`, `whoosh.support`.
- Détails internes des codecs (`whoosh.codec`), y compris le format disque.

## Politique de dépréciation

1. Une API publique (Stable ou Expérimentale) est d'abord dépréciée : son appel émet un `DeprecationWarning` qui indique le remplaçant.
2. L'API dépréciée reste disponible pendant **au moins une version mineure**.
3. Les suppressions n'ont lieu que dans une **version majeure**.
4. Chaque suppression ou changement de comportement est annoncé par un pied de commit `BREAKING CHANGE:`. `CHANGELOG.md` est généré depuis ces pieds par python-semantic-release.

### Exemple

`SynonymMiddleware` (`whoosh_modern.middleware.analyzer`) avertit à la construction : « SynonymMiddleware is deprecated, use SynonymExpansionMiddleware instead ». Les groupes d'entry points de plugins autres que `whoosh_ng.plugins` (`whoosh.plugins`, `whoosh.datasources`, etc., voir `LEGACY_GROUPS` dans `whoosh.plugins.manager`) sont encore lus mais émettent un `DeprecationWarning`.

Voir le [guide de migration](core/migration.md) pour les notes de mise à jour.
