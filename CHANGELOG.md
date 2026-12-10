# Changelog

All notable changes to Whoosh-NG are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- version list -->

## v6.0.0 (2026-12-10)

### Bug Fixes

- 11 bugs révélés par les tests de couverture
  ([`dd33438`](https://github.com/dorel14/whoosh-ng/commit/dd33438c167e5d2040c9a3afbd533feec39d5a57))

- Ajout ignores pyright sur imports privés dans modern_builder
  ([`856b6df`](https://github.com/dorel14/whoosh-ng/commit/856b6df0c0d53a3deffbfee61b7267fcecbf5229))

- Corriger les erreurs pyright restantes dans whoosh_modern et les tests d'analyse
  ([`5fa9109`](https://github.com/dorel14/whoosh-ng/commit/5fa910971531c37918639ccc09646e75d70d3c43))

- Fix remove() zip length bug; restore download=true to satisfy tests
  ([`d1773bf`](https://github.com/dorel14/whoosh-ng/commit/d1773bfe77c7efb6fc6e31cd119df80ca93b5d86))

- Remove download=true query param in model URLs; use SchemaDiscovery.from_result_set
  ([`cdf9e64`](https://github.com/dorel14/whoosh-ng/commit/cdf9e64e3aafb21701ca0dc5b881d2aa10abe1dd))

- Remove unused sample_rows to satisfy pyright reportUnusedVariable
  ([`937457a`](https://github.com/dorel14/whoosh-ng/commit/937457a1a051c08401a9958725b503d4af5d6da6))

- 🐛 Corriger les références de classe et les chemins d'accès dans les stemmers
  ([`cdfe2b9`](https://github.com/dorel14/whoosh-ng/commit/cdfe2b98735214c2e0fc2e5db6440cbb7835d7af))

- **admin**: Conserver les synonymes entre les requêtes
  ([`862211b`](https://github.com/dorel14/whoosh-ng/commit/862211b1e2b8a75ff30f917decb30206dbd89e99))

- **async**: AsyncWriter ne perd plus les écritures pendant le commit
  ([`f15d931`](https://github.com/dorel14/whoosh-ng/commit/f15d931b42a3d4c764111bc17e89b5cb1c253122))

- **ci**: Ajouter `embeddings` aux dépendances d'installation
  ([`4619712`](https://github.com/dorel14/whoosh-ng/commit/4619712bbcdd824a31147a7b8932543141555351))

- **ci**: Récupérer le diff de PR via l'API GitHub avec l'en-tête diff
  ([`60b0dfc`](https://github.com/dorel14/whoosh-ng/commit/60b0dfcebfdb9159511415433e2fb04b19d0d2d1))

- **concurrency**: Rendre verrous, hooks et registres thread-safe
  ([`be1923e`](https://github.com/dorel14/whoosh-ng/commit/be1923e3522a74e10bffafa891e31359dff0e087))

- **core**: Fiabiliser refresh, lecture du TOC et libération des segments
  ([`fdd3033`](https://github.com/dorel14/whoosh-ng/commit/fdd3033a5f8d36248accbd5d282aef214bed5f8b))

- **core**: Ne plus avaler silencieusement les exceptions
  ([`364af42`](https://github.com/dorel14/whoosh-ng/commit/364af4234fe4c231576af2cd8eea69aba0850ebd))

- **data-sources**: Close async iterators only when they support aclose
  ([`0da5949`](https://github.com/dorel14/whoosh-ng/commit/0da5949cf55bd2b317d6450349c8e8d2e552c99e))

- **data-sources**: Harden AsyncSQLAlchemySource inputs and watermark
  ([`d7620ef`](https://github.com/dorel14/whoosh-ng/commit/d7620ef5d713b46f6bb8d5e2fd6c58b85c275474))

- **data-sources**: Sample astream_batches-only sources and cancel writer on failed commit
  ([`1813434`](https://github.com/dorel14/whoosh-ng/commit/181343460c094a7e52b1f8fbfc8691c3d04aef2f))

- **deps**: Pin opentelemetry-api<1.46 in api extra
  ([`43b4ecd`](https://github.com/dorel14/whoosh-ng/commit/43b4ecd1fe010ca3c237f285e128be5fa905e586))

- **embedding**: Flush partial batch on commit and defer indexing until embedded
  ([`bdd1369`](https://github.com/dorel14/whoosh-ng/commit/bdd1369df0b0d87485b0b3f5bd4919727feaa658))

- **embeddings**: Prevent single chunk failure aborting entire batch
  ([`12407ea`](https://github.com/dorel14/whoosh-ng/commit/12407ea1954507a72c9c0ab20c45608f46967774))

- **embeddings**: Reject non-int workers and cache_size with ValueError
  ([`8aa4f09`](https://github.com/dorel14/whoosh-ng/commit/8aa4f09c0101f0ad29d832a331dc87b8640f28ca))

- **embeddings**: Remove ?download=true suffix from HuggingFace URLs
  ([`1173811`](https://github.com/dorel14/whoosh-ng/commit/1173811ed5b656020dda938b741a84552a0b73a3))

- **formats**: Decode varint positions whose last byte is "."
  ([`9fcb1d0`](https://github.com/dorel14/whoosh-ng/commit/9fcb1d06945db77900a535fa7521fc85dda298da))

- **index**: Reader relit le TOC si un commit concurrent a supprimé un segment
  ([`214279e`](https://github.com/dorel14/whoosh-ng/commit/214279e72728d724b266efe826faf3cbe7ae9fd8))

- **indexing**: Drop colliding document cache in BatchAnalyzer
  ([`2abb016`](https://github.com/dorel14/whoosh-ng/commit/2abb016dff16a338aefc8f2eb37e6cf33fba1ccd))

- **indexing**: Keep BatchIndexWriter commit-on-exit behaviour
  ([`a39e54d`](https://github.com/dorel14/whoosh-ng/commit/a39e54d99145acfe509507c3e8a7434d00cd6c01))

- **lang**: Silent B after UMB in Double Metaphone and ISRI suffix order
  ([`082fb63`](https://github.com/dorel14/whoosh-ng/commit/082fb633b6bc10198171195c30299fda4812ff95))

- **middleware**: Delegate MiddlewareWriter exit to the inner writer
  ([`a0ba3fe`](https://github.com/dorel14/whoosh-ng/commit/a0ba3fe050baf2d8f6eb1bf4f21867f05d248c1c))

- **middleware**: Drop leftovers after commit and report untracked documents
  ([`c2dad0f`](https://github.com/dorel14/whoosh-ng/commit/c2dad0f9ed8650bd8b381bd1a2c9345298596ff2))

- **middleware**: Harden CacheMiddleware keys, eviction and threading
  ([`047e530`](https://github.com/dorel14/whoosh-ng/commit/047e5307036cf995e38ac66c4f05f592974eeac0))

- **middleware**: Keep deferred documents' operation and flush on exit
  ([`5f8b5e2`](https://github.com/dorel14/whoosh-ng/commit/5f8b5e284356dc91c6d80e2c9c8cf396d0a093c0))

- **observability**: LangDetectProvider et PrometheusMiddleware
  ([`ed8563a`](https://github.com/dorel14/whoosh-ng/commit/ed8563a006af1182e6ff8164f09c7b82f3aa5ef7))

- **packaging**: Importer whoosh_modern sans extras et tester la wheel
  ([`ab97f82`](https://github.com/dorel14/whoosh-ng/commit/ab97f82de6e22de9276a81c362aa4d660415ffe1))

- **plugins**: Réparer la découverte des plugins par entry points
  ([`e40b1af`](https://github.com/dorel14/whoosh-ng/commit/e40b1af694329ceae7fdfdc8e4751f311687b4bf))

- **query-expansion**: Reject non-bool expand kwarg and log skipped contexts
  ([`b894fce`](https://github.com/dorel14/whoosh-ng/commit/b894fce25d66a16bf052232cfe3a7ac8e2c37754))

- **reranking**: Guard model indexes and lazy model creation
  ([`275984a`](https://github.com/dorel14/whoosh-ng/commit/275984a39798e589cc07d9e5e9ee3413a11c7f88))

- **reranking**: Type BaseReranker.__enter__ as Self
  ([`161c1ae`](https://github.com/dorel14/whoosh-ng/commit/161c1aeec32b98f6c6ccad7326def8b71bd018d4))

- **schema**: Colonne sans nom refusée dans from_result_set
  ([`27f3b41`](https://github.com/dorel14/whoosh-ng/commit/27f3b4125f8c7155a7a949a99becbf6cdf019391))

- **schema_discovery**: Float numtype for mixed int/float samples
  ([`f0e6ad3`](https://github.com/dorel14/whoosh-ng/commit/f0e6ad39fc1dab63f16e42915efe984edc95064d))

- **security**: Désérialiser schéma et TOC avec un unpickler restreint
  ([`8d2912c`](https://github.com/dorel14/whoosh-ng/commit/8d2912cef0e21b194e9a97f784ffbc005c7692bf))

- **security**: Formats.py et filedb/misc.py via safe_loads
  ([`e8a9c20`](https://github.com/dorel14/whoosh-ng/commit/e8a9c20fe60e1ff154416b379b67661002754a54))

- **security**: Postings et champs stockés lus via l'unpickler restreint
  ([`c9fffab`](https://github.com/dorel14/whoosh-ng/commit/c9fffab0d4cfaea052be8f0b4d2481c70133efd2))

- **security**: Relire les index Whoosh 2.x et bannir pickle de la persistance vectorielle
  ([`21b0880`](https://github.com/dorel14/whoosh-ng/commit/21b088076281507ab71959f0b779c31eb0585324))

- **security**: Use restricted unpickler in StructFile.read_pickle
  ([`6def543`](https://github.com/dorel14/whoosh-ng/commit/6def543da23155be15625e57c8a71eede77e319e))

- **sparse**: Thread-safe encoder loading and clearer input errors
  ([`0f61f73`](https://github.com/dorel14/whoosh-ng/commit/0f61f733b935733ee21be3a9d59e955618666669))

- **test**: Correct default language assertion in test_set_default
  ([`e9f79c1`](https://github.com/dorel14/whoosh-ng/commit/e9f79c1313e3dac3f8a8eb8c38a92f1a94a0d623))

- **tests**: Baseline de pertinence écrite en LF
  ([`e92821e`](https://github.com/dorel14/whoosh-ng/commit/e92821e21c96d627c2f675ffe1c9022a3b956cd3))

- **tests**: Import relatif dans le harnais de pertinence
  ([`b96f435`](https://github.com/dorel14/whoosh-ng/commit/b96f435af1bccdbed9339965b510796878c85b82))

- **types**: Pyright à 0 warning
  ([`378419d`](https://github.com/dorel14/whoosh-ng/commit/378419dd5ea74032eb520cd97bbbd190464c750a))

- **vector**: Borner k et ef dans HnswlibProvider.search
  ([`1196de9`](https://github.com/dorel14/whoosh-ng/commit/1196de9f2a0a32d9026181c726c0c1bb6a23fb77))

- **vector**: Remove duplicated module-level code block causing ruff F821/F706 in numpy_provider
  ([`1b43f11`](https://github.com/dorel14/whoosh-ng/commit/1b43f110769abc11140ebab7f129fa37bc704b10))

### Build System

- **deps**: Exiger libembedding-ng>=1.17.3,<2
  ([`d4980ab`](https://github.com/dorel14/whoosh-ng/commit/d4980ab2fb1480696e82d289fea1b127be60030a))

- **deps**: Require libembedding-ng >=2.0,<3
  ([`2501c93`](https://github.com/dorel14/whoosh-ng/commit/2501c93a398def2209e51aab2664496134d1794a))

### Documentation

- Add API stability and deprecation policy
  ([`2e1090d`](https://github.com/dorel14/whoosh-ng/commit/2e1090de7305db1562d308fd9cef9539b06356b3))

- Add security guide and refresh migration guide
  ([`827395b`](https://github.com/dorel14/whoosh-ng/commit/827395b7560f2940364b7ef2afff764cb9609306))

- Ajouter CLAUDE.md, corriger AGENTS.md et retirer precommit.log
  ([`96355f4`](https://github.com/dorel14/whoosh-ng/commit/96355f49f5c8444554e45495da52d5a78b4498f8))

- Auto-update llms context files [skip ci]
  ([`ef43b89`](https://github.com/dorel14/whoosh-ng/commit/ef43b89733409e6465b400b73c46417f00b8c5c4))

- Auto-update llms context files [skip ci]
  ([`0c8a766`](https://github.com/dorel14/whoosh-ng/commit/0c8a766390408f7c2e3af5c83aa219aa0d3fce02))

- Auto-update llms context files [skip ci]
  ([`21eaa92`](https://github.com/dorel14/whoosh-ng/commit/21eaa92e4ef0b13c4067f6eecd59a454deec2dbd))

- Auto-update llms context files [skip ci]
  ([`d11ee72`](https://github.com/dorel14/whoosh-ng/commit/d11ee7295f6ed01a2df368ecf6e5ce55ad472736))

- Auto-update llms context files [skip ci]
  ([`5edaee1`](https://github.com/dorel14/whoosh-ng/commit/5edaee16c5c1eafe33adb2c3ac3cc13b56242d71))

- Auto-update llms context files [skip ci]
  ([`f028a11`](https://github.com/dorel14/whoosh-ng/commit/f028a1111a83f3750f37ae03c6e53a5531b74013))

- Auto-update llms context files [skip ci]
  ([`e5469e0`](https://github.com/dorel14/whoosh-ng/commit/e5469e05d6b1e30e55e27705280ecf4fb0e513a5))

- Auto-update llms context files [skip ci]
  ([`1dde452`](https://github.com/dorel14/whoosh-ng/commit/1dde45281aae6b81a8376d897c463d62237df7e0))

- Auto-update llms context files [skip ci]
  ([`6059d89`](https://github.com/dorel14/whoosh-ng/commit/6059d896b7bedf7bbafa8f88493798b33ed114ff))

- Auto-update llms context files [skip ci]
  ([`d7c6989`](https://github.com/dorel14/whoosh-ng/commit/d7c698931a8f1bbaac78d74aa2643f8950dec6b2))

- Auto-update llms context files [skip ci]
  ([`6817f11`](https://github.com/dorel14/whoosh-ng/commit/6817f11d39025968cbb7a13a9c21a0a6349061b0))

- Auto-update llms context files [skip ci]
  ([`d39e313`](https://github.com/dorel14/whoosh-ng/commit/d39e3138825c7cdc9585949de5847c9dcad9fc7e))

- Auto-update llms context files [skip ci]
  ([`b212562`](https://github.com/dorel14/whoosh-ng/commit/b2125622e39752c77dc5a83d6eb9eeea2764291f))

- Auto-update llms context files [skip ci]
  ([`3e84d26`](https://github.com/dorel14/whoosh-ng/commit/3e84d2667141f5c25daa5b0a0a360ad342794b91))

- CHANGELOG de la vague compatibilité, schéma et observabilité
  ([`0d63303`](https://github.com/dorel14/whoosh-ng/commit/0d6330306836d23ec80f98b9bee6beb473fe6fd3))

- CHANGELOG des lots robustesse, packaging et embeddings
  ([`88340d9`](https://github.com/dorel14/whoosh-ng/commit/88340d994919b8f924857bf181cbe7ce70bdf984))

- CHANGELOG et pièges CI/EOL dans CLAUDE.md
  ([`593bbe0`](https://github.com/dorel14/whoosh-ng/commit/593bbe0716d13ee8ce3e29ac4239fd200edfbf7f))

- Update changelog and API docs [skip ci]
  ([`d2be205`](https://github.com/dorel14/whoosh-ng/commit/d2be205ac0506de3c288bedd993eb9214cc0f662))

- Update French changelog translation [skip ci]
  ([`2df9baf`](https://github.com/dorel14/whoosh-ng/commit/2df9bafea98e2fc92f98709dffe6ea21cf7ba432))

- Update French changelog translation [skip ci]
  ([`98f16a8`](https://github.com/dorel14/whoosh-ng/commit/98f16a84d62564aa4197cd3aad875d5581160977))

- **claude**: Pièges et gates à jour
  ([`15848fb`](https://github.com/dorel14/whoosh-ng/commit/15848fb59dd57f5812da69ae5e4b3071baf4dd80))

- **install**: Extras réels, postgres documenté
  ([`c332cfd`](https://github.com/dorel14/whoosh-ng/commit/c332cfdf1005f9a9037e47356e560e789989c40f))

- **query-expansion**: Note that added terms bypass the analyzer
  ([`b10ff50`](https://github.com/dorel14/whoosh-ng/commit/b10ff50a94b68f4e08a90bed4b3657c8486527e8))

- **reranking**: Add EN/FR reranking guide
  ([`60345d6`](https://github.com/dorel14/whoosh-ng/commit/60345d654d6c619cc61391c1eb01419fdad8ea18))

- **reranking**: Refer to libembedding-ng in messages and docstrings
  ([`1ce6a60`](https://github.com/dorel14/whoosh-ng/commit/1ce6a60567645ae3cb8ce7c3baf9e6f3dc23f9f9))

### Features

- **api**: Authentification et garde-fous pour FastAPI et l admin
  ([`6bfca10`](https://github.com/dorel14/whoosh-ng/commit/6bfca10fe47ef362385ec36a0d68c793941bb95f))

- **api**: Declare explicit public API with __all__
  ([`7e3707d`](https://github.com/dorel14/whoosh-ng/commit/7e3707dba339b598111cb7fed1880f5ee48bf2f2))

- **config**: Make embeddings opt-in in WhooshNGConfig
  ([`7d2e855`](https://github.com/dorel14/whoosh-ng/commit/7d2e855976e55f6653350f2b624bb66505591586))

- **data-sources**: Async bridge, aindex and SearchView async API
  ([`cdd154a`](https://github.com/dorel14/whoosh-ng/commit/cdd154a0e7102bebd56fe11b529c044fbf036ba2))

- **data-sources**: CDC change events with soft-delete propagation
  ([`f4d2b05`](https://github.com/dorel14/whoosh-ng/commit/f4d2b05420de126faca2afb0f381376e06f2564d))

- **data-sources**: Native async SQLAlchemy source (AsyncSQLAlchemySource)
  ([`07e2362`](https://github.com/dorel14/whoosh-ng/commit/07e236217011c7180d93b04745f3de08175d9e0d))

- **embeddings**: Exposer les options de libembedding-ng 1.17
  ([`a4808ed`](https://github.com/dorel14/whoosh-ng/commit/a4808edb22bddaffe095350d12918f01a6a4582a))

- **embeddings**: Libembedding worker pool, native cache and auto model
  ([`b97321e`](https://github.com/dorel14/whoosh-ng/commit/b97321ef684a4868320f5db94282f88b12506d07))

- **embeddings**: Use libembedding-ng 2.1 pool options and cached auto selection
  ([`6275533`](https://github.com/dorel14/whoosh-ng/commit/6275533ae9762a3ccb98a4903ebc4395077baa62))

- **fastapi**: Timeout de recherche et erreurs JSON stables
  ([`214c516`](https://github.com/dorel14/whoosh-ng/commit/214c5160a9037391187aaff5c5614e375c2ad052))

- **index**: Option recover pour un TOC corrompu
  ([`a101881`](https://github.com/dorel14/whoosh-ng/commit/a1018819785141cdba3081d5cc30b31865f50dfc))

- **indexing**: Upsert et suppression dans BatchIndexWriter
  ([`ebf0840`](https://github.com/dorel14/whoosh-ng/commit/ebf0840bf613279d509ca045599c88380e29a0fb))

- **profiling**: ExpansionProfiler for query expansion (QE-4)
  ([`d6eb988`](https://github.com/dorel14/whoosh-ng/commit/d6eb988c4fb5a47f9b9049e424242740209f4cdb))

- **query-expansion**: Dictionary, PRF and multi-source query expansion
  ([`93cc1d4`](https://github.com/dorel14/whoosh-ng/commit/93cc1d4d7a53a835bf18a5fb5c5d2e77cb4da972))

- **query-expansion**: Expansion middleware and presets (QE-1)
  ([`32ca314`](https://github.com/dorel14/whoosh-ng/commit/32ca314d03a0f1ecc75306a76a2a978588bcd009))

- **reranking**: Add BaseReranker and LibEmbeddingReranker with HybridSearcher hook
  ([`4d08e13`](https://github.com/dorel14/whoosh-ng/commit/4d08e13029ae36031c5fb6c109402147ac485aa0))

- **schema**: Contrat de schéma, conversion des valeurs et détection de dérive
  ([`bb5cc65`](https://github.com/dorel14/whoosh-ng/commit/bb5cc65faf556156b647db89499de9dc029ecd53))

- **schema_discovery**: Field options for from_sample
  ([`d1a5091`](https://github.com/dorel14/whoosh-ng/commit/d1a5091040589766e2b4b519a57f31ab584c62dc))

- **sparse**: SPLADE-style sparse retrieval on the inverted index (VEC-4)
  ([`502e591`](https://github.com/dorel14/whoosh-ng/commit/502e591ff69ec0ee7348df4c7693af054071dd7a))

- **upgrade**: Outil de mise à niveau d'index (UPG-1)
  ([`2c56155`](https://github.com/dorel14/whoosh-ng/commit/2c56155ff7f8fc885400ad324da7ec6ce46af47c))

### Refactoring

- Remove dead Whoosh 1.x storage island and vendored pyparsing
  ([`2f16b46`](https://github.com/dorel14/whoosh-ng/commit/2f16b469983fe98ba8a00ba92d5ea3c14646021f))

### Breaking Changes

- Whoosh.support.pyparsing, whoosh.support.bitvector, whoosh.automata.reg and the Whoosh 1.x filedb
  modules (fileindex, filereading, filewriting, filepostings, pools, gae) are removed. They were
  unused internal modules.


## [5.1.0] - Unreleased

### Added

**[Embeddings]**
- **LibEmbeddingProvider** (`src/whoosh_modern/embeddings/libembedding_provider.py`):
  New embedding provider backed by `libembedding-ng` (CPU-only, zero PyTorch,
  ~2x faster than FastEmbed). Supports `"fast"`, `"balanced"`, `"quality"` presets
  via `TextEmbedding.from_mode()` with automatic model selection.
- **ProviderPool** (`src/whoosh_modern/embeddings/provider_pool.py`):
  Thread-safe pool of embedding provider instances for parallel inference.
  Distributes `embed_batch()` calls round-robin across N instances with
  `ThreadPoolExecutor` for true parallelism (+150% throughput vs single provider).
- **EmbeddingBatchWriter** (`src/whoosh_modern/indexing/embedding_writer.py`):
  High-performance batch writer with provider pooling, thread-safe LRU cache,
  persistent NPZ disk cache, strict error handling, dimension validation,
  and in-place document mutation (-40% memory, -17% dict copy overhead).
- **EmbeddingMiddleware v4** (`src/whoosh_modern/middleware/embedding.py`):
  Batch accumulation mode (+33% throughput via `embed_batch()`), fixed
  document return queue (all batch docs now indexed, not just first),
  strict mode, and `on_commit()` flush.
- **Model preloading** (`src/whoosh_modern/embeddings/model_preload.py`):
  `preload_embedding_model_async()` / `preload_embedding_model()` for
  async/sync warmup at startup; `preload_embedding_provider_pool()` for pools.
- **Persistent embedding cache** (`src/whoosh_modern/embeddings/embedding_cache.py`):
  NPZ-format on-disk cache for cross-run embedding reuse.
- **ONNXEmbeddingProvider enhancements**: CUDAExecutionProvider support with
  correct provider ordering (GPU tried first), configurable intra/inter-op
  threads, graph optimization levels, and quantization presets.
- **FastEmbedProvider enhancements**: `"fast"` preset auto-selects best
  available model (384-dim preferred), native `parallel`/`batch_size`/
  `lazy_load` params, thread count via constructor (no global env mutation).

**[Wiktionary]**
- **Wiktionary synonym provider** (`src/whoosh_modern/linguistics/synonyms/wiktionary_provider.py`):
  `WiktionarySynonymProvider` loads large-scale multilingual synonym dictionaries
  from kaikki.org JSON Lines files, with POS filtering and space-in-word
  exclusion.
- **Wiktionary dictionary update script** (`scripts/update_wiktionary_dictionaries.py`):
  downloads `kaikki.org-dictionary-all.jsonl`, extracts synonyms by language, and
  writes compact per-language JSON Lines files into
  `src/whoosh_modern/linguistics/dictionaries/wiktionary/`.
- **Pre-generated dictionaries**: `fr.json`, `en.json`, `de.json`, `es.json`,
  `it.json` sample dictionaries and `manifest.json` for the Wiktionary provider.
- **SynonymManager.import_wiktionary()**: import synonyms from a Wiktionary
  JSON Lines dictionary file via `SynonymManager.import_wiktionary(path)`.
- **Wiktionary dictionary indexer** (`src/whoosh_modern/linguistics/wiktionary_indexer.py`):
  `WiktionaryIndexer` builds a Whoosh-NG full-text index from any `DataSource`
  (e.g. `JSONSource`), with a fixed schema exposing `word`, `definition`,
  `synonyms`, `antonyms`, `forms`, `pos`, and `language` fields, plus
  `build_index(source, language)` and `search(query, language, limit)`.
- **SynonymManager.import_wiktionary_index**, `SearchApplication` integration:
  `SynonymManager` can now import synonyms from a built `WiktionaryIndexer`,
  and `SearchApplication` exposes a lazily populated `synonym_manager`
  property when a `WiktionaryIndexer` is provided, ready for
  `SynonymExpansionMiddleware` wiring.
- **Extended dictionary format**: `update_wiktionary_dictionaries.py` writes
  `definition`, `n` (antonyms), and `forms` alongside synonyms, producing
  richer JSON Lines dictionaries for the indexer.
- **Updated sample dictionaries**: `fr.json`, `en.json`, `de.json`, `es.json`,
  `it.json` now include definitions, antonyms, and forms.
- **Documentation** (`website/docs/modern/synonyms.md`): dedicated synonyms guide
  covering all providers, the Wiktionary update workflow, and integration examples.
- **Tests** (`tests/linguistics/test_wiktionary_indexer.py`): 5 tests covering
  build+search, language filtering, metadata returned, empty results, and
  all-languages indexing.

**[Langue & Multilingue]**
- **Language Auto-Detection** (`whoosh_modern.linguistics.detection`):
  `StopwordDetector` and `LangDetectProvider` for automatic language detection
  with configurable supported languages.
- **Language Registry** (`whoosh_modern.linguistics.registry`):
  `LanguageRegistry`, `StemmerRegistry`, and `LanguageProfile` for centralized
  language/analyzer/stemmer resolution with `get_default_registry()`.
- **Multi-Language Analyzer** (`whoosh_modern.linguistics.analyzers`):
  `MultiLanguageAnalyzer` applies multiple language analyzers simultaneously
  for multilingual indexing.
- **Analyzer Presets** (`whoosh_modern.analysis.stemmer_presets`):
  `AnalyzerPresets.documentation()`, `.ecommerce()`, `.blog()`, `.multilingual()`
  for common search scenarios.
- **Explain Analyzer** (`whoosh_modern.linguistics.explain`):
  `ExplainAnalyzer`, `AnalysisExplanation`, and `TokenExplanation` expose the
  tokenization/stemming pipeline for Search Studio visualization.
- **Cached Stemming Analyzer** (`whoosh_modern.analysis.cached_stemming_analyzer`):
  `CachedStemmingAnalyzer` wraps language analyzers with LRU caching
  (`cache_size=50000`) for repeated tokens.
- **Dictionary Stem Override** (`whoosh_modern.linguistics.dictionary_stem_override`):
  `DictionaryStemOverride` allows overriding Snowball stemming with business
  dictionaries (JSON/Wiktionary).
- **Stemmer Profiler** (`whoosh_modern.profiling.stemmer_profiler`):
  `StemmerProfiler` and `StemmerProfilerReport` measure vocabulary reduction,
  estimated index size reduction, and average stemming time per token.
- **Multilingual SearchApplication** (`whoosh_modern.application`):
  `SearchApplication` now accepts `language_detector` and
  `dictionary_stem_overrides` parameters; `FieldConfig` supports `language="auto"`
  with detector resolution.
- **Searcher Configuration** (`whoosh_modern.config`):
  `SearchConfig` now includes a `searcher` block with `SearcherConfig(weighting)`,
  `SearcherEngine` builds it from config, and `SearchApplication` accepts a
  `searcher` parameter used in `search()` to open the index with the configured
  weighting model (`BM25F`, `BM25`, `TF_IDF`, `PL2`, `DFree`, `Frequency`).
- **Embedding Performance v4.0** (`whoosh_modern.embeddings`,
  `whoosh_modern.indexing`, `whoosh_modern.vector`):
  - **FastEmbedProvider**: added `"fast"` preset for automatic selection of the
    fastest available model (`bge-small-en-v1.5` or `snowflake-arctic-embed-s`);
    added `threads` parameter to tune ONNX Runtime thread count via
    `OMP_NUM_THREADS`/`ORT_NUM_THREADS`; added model presets for multilingual
    (`paraphrase-multilingual-MiniLM-L12-v2`) and other variants.
  - **ProviderPool** (`whoosh_modern.embeddings.provider_pool`): thread-safe pool
    of embedding provider instances with round-robin distribution and
    `ThreadPoolExecutor`-based parallel `embed_batch()` across provider instances.
  - **EmbeddingBatchWriter v4.0** (`whoosh_modern.indexing.embedding_writer`):
    thread-safe LRU cache (`ThreadSafeLRUCache`), strict error handling
    (`strict_errors=True`), dimension validation, in-place document mutation,
    batch deduplication, and performance metrics via `get_stats()`.
  - **EmbeddingMiddleware v4.0** (`whoosh_modern.middleware.embedding`):
    batch accumulation mode with configurable `batch_size` (default 32) that
    calls `embed_batch()` instead of per-document `embed()` for +33% throughput.
  - **ONNXEmbeddingProvider**: added `use_cuda=True` for automatic CUDA detection
    with CPU fallback; added `intra_op_num_threads`, `inter_op_num_threads`,
    and `graph_optimization_level` for runtime tuning.
  - **NumpyProvider v4.0** (`whoosh_modern.vector.numpy_provider`): vectorized
    cosine similarity via `matrix @ query` with `np.argpartition` for O(N) top-k
    selection; lazy matrix consolidation; float32 storage for -50% memory usage.
  - **Model preloading** (`whoosh_modern.embeddings.model_preload`):
    `preload_embedding_model_async()` and `preload_embedding_model()` for
    async/sync model warmup at startup.

**[Autres]**
- **Documentation** (`website/docs/modern/synonyms.md`): added Wiktionary
  Indexing Integration section covering `import_wiktionary_index()`,
  `SearchApplication` integration, and middleware wiring.

### Breaking Changes

- **Default embedding provider changed**: The default embedding provider in
  `EmbeddingConfig` is now `"libembedding"` (requires `libembedding-ng` extra).
  Previously it was `None` (no embedding by default). To use FastEmbed or
  ONNX instead, explicitly set `provider: "fastembed"` or `provider: "onnx"`
  in your embedding configuration. The `embeddings` extra no longer includes
  `sentence-transformers` (PyTorch dependency); use `embeddings-sentence-transformers`
  extra if needed.

- **Import path change**: The project was renamed from `whoosh-reloaded` to
  `whoosh-ng`. The modern extension modules previously available under
  `whoosh_reloaded` are now importable under `whoosh_modern`. Existing code
  using `whoosh_reloaded` must be updated to `whoosh_modern`. Core Whoosh
  components remain available under the `whoosh` namespace.

### Changed

- **Distribution renamed**: From `whoosh-reloaded` to **`whoosh-ng`**.
- **Configuration Engine** (`src/whoosh_modern/config/engines.py`): added
  sub-engines `SchemaEngine`, `AnalyzerEngine`, `DataSourceEngine`,
  `StorageEngine`, `SearchModelEngine`, `FacetEngine`, `PluginEngine`, and
  `APIEngine` to build concrete Whoosh-NG components from a merged
  `WhooshNGConfig`.
- **Vector Search** (`src/whoosh_modern/vector/`): added `HnswlibProvider` for
  HNSW approximate nearest neighbor search, complementing the existing
  `NumpyProvider`.
- **Embedding Framework** (`src/whoosh_modern/embeddings/`): added
  `EmbeddingProvider` protocol, `SentenceTransformersProvider`,
  `FastEmbedProvider` (default CPU backend via `fastembed`),
  `ONNXEmbeddingProvider` (CPU-friendly, zero PyTorch dependency),
  `EmbeddingModelRegistry` with pre-registered ONNX models,
  `EmbeddingModelManager` for download/cache/checksum verification in
  `~/.whoosh-ng/models/`, the `whoosh-ng-models` CLI
  (`list|install|info|verify|remove|update`), and `EmbeddingEngine`
  (`src/whoosh_modern/config/engines/embedding.py`) for `ConfigEngine`
  integration (`embedding:` YAML/JSON block).
- **Embeddings documentation** (`website/docs/modern/embeddings.md`):
  dedicated guide covering FastEmbed, ONNX, model manager/registry, CLI,
  ConfigEngine integration, protocol, and runnable example.
- **Modern N-Gram Framework** (`src/whoosh_modern/analysis/`): added
  `AutoCompleteAnalyzer`, `EdgeNgramAnalyzer`, `SEARCH_AS_YOU_TYPE` field
  type, and new `AnalyzerPresets` (autocomplete, partial_match, fuzzy,
  code_search, documentation, ecommerce, blog, multilingual).
- **N-Gram Profiler** (`src/whoosh_modern/profiling/ngram_profiler.py`):
  added `NgramProfiler` and `NgramProfilerReport` for measuring n-gram
  generation performance.
- **FastAPI WebSocket autocomplete**: added persistent
  `WS /api/v1/autocomplete/ws` endpoint accepting `{"q":"..."}` messages
  and returning `{"suggestions":[...]}`.
- **CoreStorageAdapter** (`src/whoosh_modern/storage/core_adapter.py`): bridges
  core `whoosh.filedb.filestore.FileStorage` to the modern `SyncStorageProvider`
  interface, exported from `whoosh_modern.storage`.
- **Documentation site** moved to GitHub Pages: https://dorel14.github.io/Whoosh-NG/
- **Required Python version** is now `>=3.11`.
- **Packaging cleaned**: removed redundant `requirements*.txt`; consolidated extras
  (`dev`, `docs`, `metrics`, `vector`, `admin`, `linguistics`).

### Fixed

- **SnapshotStorage regression**: removed duplicated `_safe_local_path()` call
  and redundant S3 read in `SnapshotStorage.read()` that caused path-traversal
  validation to execute twice and the remote object to be fetched twice per read.
- **BatchAnalyzer docstring**: corrected to reflect that the cache stores
  filtered documents, not analysis results.
- **Exception hierarchy**: `DataSourceError` now inherits from `WhooshError`
  (`src/whoosh/__init__.py`), providing a common root for core and modern errors.
- **ModernIndexBuilder**: unused `merge_policy` parameter is now wired to
  `writer.commit(mergetype=...)` in `_build_parallel()`.
- **EmbeddingEngine ONNX model resolution** (`src/whoosh_modern/config/engines/embedding.py`):
  When `provider: onnx` is configured with `model` (a registered model name) but
  no `model_path`, the engine now uses `EmbeddingModelManager` to download and
  cache the model, then derives `model_path` and `tokenizer_dir` from the local
  cache. Previously the model name was incorrectly passed as `model_path`, which
  would fail because `ONNXEmbeddingProvider` expects an actual file path.
  Explicit `model_path` / `tokenizer_dir` still take precedence when provided.
  Added `expected_sha256` field to `EmbeddingConfig` for checksum verification
  during model download.

### Changed

- **Embeddings documentation** (`website/docs/modern/embeddings.md`,
  `website/i18n/fr/docusaurus-plugin-content-docs/current/modern/embeddings.md`):
  - Added `Provider Model Naming` section clarifying that `FastEmbedProvider`
    uses HuggingFace model names auto-downloaded by `fastembed`, while
    `ONNXEmbeddingProvider` uses registered model names downloaded via
    `EmbeddingModelManager` or explicit local file paths.
  - Updated ONNX example to use `EmbeddingModelManager.download()` instead of
    raw file paths.
  - Updated Multi-field vectorization YAML example to omit root-level
    `source_field` / `target_field` when `embedding_fields` is present, with a
    clear precedence note.
  - Moved provider error handling documentation from "Notes" to a dedicated
    `Error Handling` section covering logging configuration and the design
    rationale.
- **Embedding examples** (`website/docs/examples/embeddings-fastembed.md`,
  `website/docs/examples/embeddings-onnx.md`): Updated to reflect the
  `EmbeddingModelManager` workflow for ONNX models and the multi-field
  vectorization precedence rules.
- **EmbeddingMiddleware** (`src/whoosh_modern/middleware/embedding.py`): Improved
  warning log messages to include the source field name and a truncated preview
  of the input text for easier diagnostic. Updated module version to 3.1.0.

### Added

- **LibEmbeddingProvider** (`src/whoosh_modern/embeddings/libembedding_provider.py`):
  new default embedding provider wrapping `libembedding.TextEmbedding` (CPU-only,
  zero PyTorch). Supports presets `"fast"`, `"balanced"`, `"quality"` resolved
  via `TextEmbedding.from_mode()`, plus explicit HF model identifiers.
- **Default provider**: `EmbeddingConfig.provider` now defaults to `"libembedding"`.
- **EmbeddingEngine** (`src/whoosh_modern/config/engines/embedding.py`): added
  `provider_type == "libembedding"` branch with propagation of `model`, `pooling`,
  `batch_size`, `cache_size`.
- **Packaging extras**: added `libembedding = ["libembedding-ng>=1.5"]` and expanded
  `embeddings` extra to include `sentence-transformers` and `libembedding-ng>=1.5`.
- **Examples**: `examples/embeddings_libembedding.py`, `examples/embeddings_onnx.py`.
- **ModelInfo enrichment** (`src/whoosh_modern/embeddings/registry.py`): added
  `size_mb` and `license` fields.

### Changed

- **ONNXEmbeddingProvider** (`src/whoosh_modern/embeddings/onnx_provider.py`):
  `__repr__` now displays `quantization` instead of `pooling`.
- **EmbeddingMiddleware** (`src/whoosh_modern/middleware/embedding.py`): renamed
  `strict_errors` parameter to `strict` to match plan convention.
- **EmbeddingModelManager** (`src/whoosh_modern/embeddings/model_manager.py`):
  direct download URLs now include `?download=true`.

### Fixed

- **EmbeddingEngine ONNX model resolution**: already fixed in 5.1.0.

### In Progress (tracked in `.kilo/plans/1786003980063-whoosh-ng-roadmap.md`)
- Sprint F: Admin Studio (NiceGUI) + Synonym Manager remain.

[5.1.0]: https://github.com/dorel14/whoosh-NG/releases/tag/v5.1.0
