---
title: "Migration Guide"
sidebar_position: 70
---

# Migration Guide

This guide helps you migrate from Whoosh legacy or Whoosh-Reloaded 3.x to Whoosh-NG 8.0.

> **Target release**: 8.0.0. See [Upgrading to 8.0](#upgrading-to-80), [Upgrading from 7.0.x](#upgrading-from-70x), [Upgrading to 7.0](#upgrading-to-70), [Upgrading to 6.0](#upgrading-to-60) and the [CHANGELOG](https://github.com/dorel14/whoosh-ng/blob/master/CHANGELOG.md) for details.

## Upgrading to 8.0

8.0 removes the APIs that 7.x deprecated. Each item below is a breaking change:

- **Free SQL queries need an opt-in.** `SQLSource`, `SQLAlchemySource` and `AsyncSQLAlchemySource` raise `DataSourceSecurityError` for a free `query` unless you pass `allow_free_query=True` (or set it in the source `options` of a `DataSourceConfig` or a YAML file). The query is now validated when the source is built. Table mode (`type="sql_table"`) needs no opt-in. `warn_free_query` and the `warn` argument of `check_query` are gone.
- **`whoosh.utils` is removed.** Import `run_sync`, `maybe_await`, `call_maybe_async`, `is_async_callable` and `run_async_from_sync` from `whoosh.util` (or `whoosh.util.async_utils`).
- **`CacheMiddleware` and `SynonymMiddleware` are removed.** Use the cache backends of `whoosh_modern.cache` (`CacheBackend`, `MemoryCacheBackend`) instead of `CacheMiddleware`, and `SynonymExpansionMiddleware` (`whoosh_modern.linguistics.synonyms`) instead of `SynonymMiddleware`.
- **Legacy plugin entry-point groups are no longer scanned.** `PluginManager` reads only `whoosh_ng.plugins`; move plugins declared under `whoosh.plugins`, `whoosh.datasources`, `whoosh.vector.providers`, `whoosh.middlewares`, `whoosh.embeddings`, `whoosh.language` or `whoosh.apps` to that group. `LEGACY_GROUPS` is removed and `STANDARD_GROUPS` is now `("whoosh_ng.plugins",)`.

## Upgrading from 7.0.x

Bug fixes that change behaviour on an existing index:

- **A full rebuild replaces the index content.** `SearchView.build()`, `reindex()`, `abuild()`, `areindex()` and `SearchApplication.build()` used to add every source document again to an existing index, so a second build duplicated all documents and kept those deleted from the source. They now replace the content, and the old segments are removed at commit. If you relied on a second `build()` to append, use `refresh()` or the `BatchIndexWriter` instead.
- **Fractional columns give a float field.** Schema discovery gave an integer `NUMERIC` to a column whose sampled values are `float` or `Decimal` (for example a SQL `numeric(10, 2)` column), so `1.50` was indexed as `1`. Such a column now gives `NUMERIC(float)`. An index built earlier from such a column no longer matches the discovered schema: `build()` raises `SchemaMismatchError` by default. Rebuild it with `on_schema_change="rebuild"`, or keep the old type with an override (`fields={"price": NUMERIC(int)}`).

## Upgrading to 7.0

### Breaking change: ranked multi-term queries

`Prefix`, `Wildcard`, `Regex` and `FuzzyTerm` now default to `constantscore=False`: hits are ranked like an `OR` of the expanded terms, on every index. Before 7.0 the default was `constantscore=True`, but the constant score only applied on small indexes (up to 5000 documents) or past 1024 expanded terms; in other cases hits were ranked with BM25 anyway, so the same query ranked differently depending on index size.

To keep a constant score, pass `constantscore=True`. It now gives every hit the query boost, on every index:

```python
from whoosh.query import Prefix

ranked = Prefix("title", "pyth")                        # 7.0 default: ranked
flat = Prefix("tags", "lang-", constantscore=True)     # every hit scores the boost
```

Query strings parsed by `QueryParser` (`pyth*`, `te?t`, `/regex/`, `word~`) follow the new default. See [Queries](query.md) for details.

### Other behaviour changes to check

These are bug fixes, but search results can differ after the upgrade:

- **Query strings search every `TEXT` field.** `SearchApplication.search`, `HybridSearcher.search` and the `whoosh_fastapi` `/search` endpoint parsed a query string against the alphabetically first schema field only. They now search every `TEXT` field (every indexed field when there is none). Pass a parsed `Query` to restrict the fields.
- **Snowball stemmers, version 3.** New indexes use stemmers aligned with Snowball 3 (Danish, English, Portuguese, Hungarian, Finnish, Spanish). Existing indexes keep the stems they were built with: their schema records the stemmer version. Rebuild an index to use the new stems. See [Stemming](stemming.md).
- **Stemmer library versions are recorded.** Opening an index built with another version of PyStemmer or snowballstemmer emits `StemmerVersionWarning`, since some words may stem differently. See [Stemming providers](../modern/stemming-providers.md).

## Upgrading to 6.0

Breaking changes since the last release (from `BREAKING CHANGE:` commit footers):

- `WhooshNGConfig.embedding` now defaults to `None` instead of an `EmbeddingConfig` using `libembedding`. Embeddings are opt-in: configs that relied on implicit embeddings must add an `embedding:` section. An `embedding:` section without a provider still defaults to `libembedding`.

See the [stability policy](../stability.md) for how deprecations and removals are handled, and the [security guide](../security.md) for index trust rules.

## From Whoosh 1.x/2.x (Legacy)

### Import Paths

| Legacy | Whoosh-NG |
|--------|-----------|
| `import whoosh` | `import whoosh` |
| `from whoosh.index import create_in` | `from whoosh.index import create_in` |
| `from whoosh.fields import Schema, TEXT` | `from whoosh.fields import Schema, TEXT` |
| `from whoosh.qparser import QueryParser` | `from whoosh.qparser import QueryParser` |

The core API is intentionally stable. Most existing code works unchanged.

### Spelling API

```python
# Legacy
from whoosh.spelling import SpellChecker
corrector = SpellChecker(ix.reader(), "content")

# Whoosh-NG
from whoosh.spelling import ReaderCorrector
corrector = ReaderCorrector(ix.searcher().reader(), "content", ix.schema["content"])
suggestions = corrector.suggest("helo", limit=5)
```

### Highlighting

```python
# Legacy API unchanged
results[0].highlights("content")
```

## From Whoosh-Reloaded 3.x

### No Breaking Changes

Whoosh-NG is a continuation of Whoosh-Reloaded. All existing code works as-is.

### Optional: Plugin Migration

If you used `whoosh_modern` directly:

```python
# Old
from whoosh_modern.vector.numpy_provider import NumpyProvider

# New (via registry)
from whoosh.vector import NumpyProvider
from whoosh.registry import VectorRegistry

VectorRegistry.register("numpy", NumpyProvider(), "my_app")
```

### Middleware (New in 6.0)

```python
# Optional migration: add middleware to existing code

from whoosh.middleware import Middleware, MiddlewareContext

class LoggingMiddleware(Middleware):
    def before_search(self, context):
        print(f"Query: {context.query}")
        return context

# Wrap existing writer/searcher
writer = apply_middleware_to_writer(ix.writer(), [LoggingMiddleware()])
```

### SchemaBuilder (New in 6.0)

```python
# Old
schema = Schema(title=TEXT(stored=True), content=TEXT)

# New (fluent API)
from whoosh.fields import SchemaBuilder

schema = (
    SchemaBuilder()
    .field("title", TEXT(stored=True))
    .field("content", TEXT)
    .build()
)
```

## Upgrade an old index

`upgrade_index` copies an index written by an older Whoosh release (2.x, Whoosh-NG 5.x) into a new directory using the current format. Only live documents are copied (deleted ones are dropped), the result is optimized to one segment, and by default it is compared with the source (document count, stored fields, terms of each indexed field). The source index is never modified.

```python
from whoosh.upgrade import upgrade_index

report = upgrade_index("old_index", "new_index")
print(report.doc_count, report.segments_before, "->", report.segments_after)
```

Or from the command line:

```bash
whoosh-ng-upgrade-index old_index new_index [--indexname NAME] [--no-verify]
```

The destination must not exist or must be empty, and must differ from the source. A failed comparison raises `UpgradeVerificationError` (a subclass of `whoosh.index.IndexError`); the CLI prints the message and exits with status 1.

## Upgrade Checklist

1. **Update dependencies**:
   ```bash
   pip install --upgrade whoosh-ng
   ```

2. **Run tests**:
   ```bash
   uv run pytest tests/ -q
   ```

3. **Update optional deps** (if using plugins):
   ```bash
   pip install "whoosh-ng[models,vector,embeddings,api]"
   ```

4. **Review middleware**: Consider adding middleware for cross-cutting concerns

5. **Update config**: If using `whoosh.config`, review new options

## Deprecations

| Feature | Status | Replacement |
|---------|--------|-------------|
| `whoosh_modern.vector` | Deprecated | `whoosh.vector` |
| Raw `whoosh.store` | Deprecated | `whoosh.backends` |
| Direct `SegmentWriter` usage | Discouraged | Use `IndexWriter` |

## Breaking Changes

Whoosh-NG maintains backward compatibility. If you find a breaking change, please report it as an issue.

### Exception Hierarchy

New in 6.0: `MiddlewareError` and `StopOperation` in middleware:

```python
from whoosh.middleware.exceptions import MiddlewareError, StopOperation
```

## Getting Help

- [GitHub Issues](https://github.com/your-org/whoosh-NG/issues)
- [Documentation](/)
- [Migration Examples](https://github.com/dorel14/whoosh-ng/tree/master/docs/archive_jekyll/_en/examples)
