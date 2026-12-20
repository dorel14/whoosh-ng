---
title: "API Stability and Deprecation Policy"
sidebar_position: 1
---

# API Stability and Deprecation Policy

Whoosh-NG follows [semantic versioning](https://semver.org). Removals only happen in a major release. Each public name belongs to one of three tiers. Packages that declare `__all__` (for example `whoosh` and `whoosh_modern.data_sources`) define their public names with it.

## Tiers

### Stable

Protected by semver: no breaking change outside a major release.

- `whoosh` core: index creation and opening (`whoosh.index`), fields and schema (`whoosh.fields`), `whoosh.qparser`, `whoosh.query`, `whoosh.searching`, `whoosh.scoring`, `whoosh.highlight`, `whoosh.sorting` (sorting and facets).
- `whoosh_modern`: `SearchApplication` (`whoosh_modern.application`), `whoosh_modern.config` (`WhooshNGConfig`, `ConfigEngine`), `whoosh_modern.data_sources`, `BatchIndexWriter` (`whoosh_modern.indexing`), `whoosh_modern.models`, `whoosh_modern.views`, `whoosh_modern.facets`, `whoosh_modern.linguistics` (including synonyms).

### Experimental

May change, or be removed, in a **minor** release. Pin the minor version if you depend on them.

- `whoosh_modern.vector`, `whoosh_modern.embeddings`, hybrid search (`whoosh_modern.searching`).
- `whoosh_modern.storage` (S3, hybrid storage).
- `whoosh_modern.autocomplete` providers.
- `whoosh_modern.profiling`.
- The Prometheus middleware (`whoosh.middleware.metrics`).
- `whoosh_fastapi` and `whoosh_admin`.

### Internal

No guarantee, even in patch releases.

- Any name starting with `_`.
- `whoosh.backends` (not wired into `whoosh.index`).
- `whoosh.util`, `whoosh.utils`, `whoosh.support`.
- Codec internals (`whoosh.codec`), including the on-disk format details.

## Deprecation policy

1. A public (Stable or Experimental) API is first deprecated: calling it emits a `DeprecationWarning` that names the replacement.
2. The deprecated API stays available for **at least one minor release**.
3. Removals happen **only in a major release**.
4. Every removal or behaviour change is announced with a `BREAKING CHANGE:` footer in its commit. `CHANGELOG.md` is generated from these footers by python-semantic-release.

### Example

`SynonymMiddleware` (`whoosh_modern.middleware.analyzer`) warns on construction: "SynonymMiddleware is deprecated, use SynonymExpansionMiddleware instead". Plugin entry-point groups other than `whoosh_ng.plugins` (`whoosh.plugins`, `whoosh.datasources`, and others, see `LEGACY_GROUPS` in `whoosh.plugins.manager`) are still scanned but emit a `DeprecationWarning`.

See the [Migration Guide](core/migration.md) for upgrade notes.
