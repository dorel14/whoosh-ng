# Changelog

All notable changes to Whoosh-NG are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- version list -->

## v8.2.0 (2026-12-29)

### Documentation

- Auto-update llms context files [skip ci]
  ([`805458b`](https://github.com/dorel14/whoosh-ng/commit/805458b34ccbe5569715fd383c6878f3efe9946f))

- Update changelog and API docs [skip ci]
  ([`bb00328`](https://github.com/dorel14/whoosh-ng/commit/bb00328c09311a756a718777be5dbb3d0444e60b))

### Features

- **sparse**: Encode queries with encode_query() and prune documents
  ([`d8d8fb0`](https://github.com/dorel14/whoosh-ng/commit/d8d8fb0a9e36200ee759216a5fb6ae3d33440607))


## v8.1.1 (2026-12-27)

### Bug Fixes

- **hybrid**: A list without the document adds nothing to the weighted score
  ([`7e0450d`](https://github.com/dorel14/whoosh-ng/commit/7e0450d9a37da33d4d20bbc1137ca9c859dc965d))

### Documentation

- Auto-update llms context files [skip ci]
  ([`5d5b744`](https://github.com/dorel14/whoosh-ng/commit/5d5b7447c5c7ced7df28bb9b57c02a0a39b31964))

- Update changelog and API docs [skip ci]
  ([`0a9cabd`](https://github.com/dorel14/whoosh-ng/commit/0a9cabd97e6dc811f0473aefb72bb8b8ee08d3df))


## v8.1.0 (2026-12-27)

### Bug Fixes

- A segment without any vector made VectorSearcher raise ValueError.
  ([`e762a38`](https://github.com/dorel14/whoosh-ng/commit/e762a3870176ccb14b0a5c34337320ac4500d8f1))

- **codec**: Refuse MemoryCodec in a writer that saves to an index
  ([`f56fa48`](https://github.com/dorel14/whoosh-ng/commit/f56fa485a5dabb076f806d36d99e544f652c8f79))

- **vector**: Release live masks left without their block
  ([`b503862`](https://github.com/dorel14/whoosh-ng/commit/b503862689afd0197edb771c6ed4e5170b99a29f))

- **writing**: Discard everything of a refused document
  ([`443afef`](https://github.com/dorel14/whoosh-ng/commit/443afef53e84f92b914f3e847820114a964ac6d2))

- **writing**: MpWriter no longer hangs on a dead or cancelled sub-process
  ([`7cbf7f2`](https://github.com/dorel14/whoosh-ng/commit/7cbf7f26a246f05eec54b46ccfc2abb743b67401))

- **writing**: Never lose documents silently with MpWriter
  ([`7bcd280`](https://github.com/dorel14/whoosh-ng/commit/7bcd280ebddc9687906012dc838cf4ed605de95f))

- **writing**: Review comments on refused documents and MpWriter
  ([`a52c0fe`](https://github.com/dorel14/whoosh-ng/commit/a52c0feea33173be28787b069c84e4c098e05580))

### Documentation

- Auto-update llms context files [skip ci]
  ([`3593e82`](https://github.com/dorel14/whoosh-ng/commit/3593e820836e2d91e0ac0a5102bb33a4902dea09))

- Auto-update llms context files [skip ci]
  ([`9f0efe3`](https://github.com/dorel14/whoosh-ng/commit/9f0efe3c873250f8102dd945e46c905f4b5a4bd4))

- Auto-update llms context files [skip ci]
  ([`4a0558c`](https://github.com/dorel14/whoosh-ng/commit/4a0558c55105ebae84cc6c8f53eb6ce378ae5d59))

- Auto-update llms context files [skip ci]
  ([`1ab367a`](https://github.com/dorel14/whoosh-ng/commit/1ab367a7b450ea6c1a83a42a013b2cbed0f2fd5c))

- Update changelog and API docs [skip ci]
  ([`ca152bc`](https://github.com/dorel14/whoosh-ng/commit/ca152bcf4cf52f0f1a220aac7c5872327e39b86e))

- **hybrid**: Keep a local reference to the shared VectorSearcher
  ([`2d0ae43`](https://github.com/dorel14/whoosh-ng/commit/2d0ae43c3d2c165711bc4132538bea2f3ab0cc22))

### Features

- **hybrid**: Reuse a VectorSearcher across searchers of an unchanged index
  ([`ea3df2c`](https://github.com/dorel14/whoosh-ng/commit/ea3df2c91b4e2fef578e488e38dd1a66d8c9a91d))

- **sparse**: Record the encoder of a SPARSE field and refuse to mix models
  ([`56c2d56`](https://github.com/dorel14/whoosh-ng/commit/56c2d5665c7a80477889b25cbedd1e91dbe6a867))

### Performance Improvements

- **vector**: Bulk-read vector columns and cheaper filtered search
  ([`e762a38`](https://github.com/dorel14/whoosh-ng/commit/e762a3870176ccb14b0a5c34337320ac4500d8f1))

- **vector**: Cache vectors per segment
  ([`1f92452`](https://github.com/dorel14/whoosh-ng/commit/1f924529b03dcbb62ff9e646661b775fdc6d26c8))


## v8.0.4 (2026-12-27)

### Bug Fixes

- **search**: Reject a set of non-docnums passed as filter or mask
  ([`36ca122`](https://github.com/dorel14/whoosh-ng/commit/36ca1226a5dfd5a6d23765538ddea54382807077))

### Documentation

- Update changelog and API docs [skip ci]
  ([`254aad6`](https://github.com/dorel14/whoosh-ng/commit/254aad64b1d0c23b0accb462f186fade7e1558a1))


## v8.0.3 (2026-12-26)

### Bug Fixes

- Keep ISO datetimes on serialized SQLite connections, refuse non-docnum filter collections
  ([`02755cb`](https://github.com/dorel14/whoosh-ng/commit/02755cb72df839a4f4cbbfe479bf01eda1d80c83))

- **data_sources**: Threads sharing a SQLite source with a statement deadline could freeze
  ([`ec41155`](https://github.com/dorel14/whoosh-ng/commit/ec411553f63402e7db3a2c2bd6a0b7cdb8aae710))

- **search**: An empty filter allows no document instead of being ignored
  ([`0b4db50`](https://github.com/dorel14/whoosh-ng/commit/0b4db50c9ddd556bc8d3f30ab93f776ca15d181a))

- **search**: Collapse was ignored with filter, mask or a time limit
  ([`ef68bf8`](https://github.com/dorel14/whoosh-ng/commit/ef68bf89cca1fd1bc91d27d22554baf93c32dcad))

### Documentation

- Auto-update llms context files [skip ci]
  ([`7ef1d7b`](https://github.com/dorel14/whoosh-ng/commit/7ef1d7b29ef751026dee52b568a29525890795b4))

- Update changelog and API docs [skip ci]
  ([`8209027`](https://github.com/dorel14/whoosh-ng/commit/820902778a3f22d8b02a8b87c79dae2ae400c03c))


## v8.0.2 (2026-12-26)

### Bug Fixes

- **hybrid**: Pre-filter the vector leg so vector_k counts allowed documents
  ([`69f09ac`](https://github.com/dorel14/whoosh-ng/commit/69f09acf214c35a5a10067d84bedb43249f2874b))

### Build System

- **deps**: Require libembedding-ng 2.3
  ([`25d305b`](https://github.com/dorel14/whoosh-ng/commit/25d305b2cf187ea0bcea4ff6d78ab739758d7e8e))

### Documentation

- Auto-update llms context files [skip ci]
  ([`ca41011`](https://github.com/dorel14/whoosh-ng/commit/ca41011a0a91e8b5fce0cfba3c927e1bdbfade46))

- Auto-update llms context files [skip ci]
  ([`29b6af7`](https://github.com/dorel14/whoosh-ng/commit/29b6af7787e2d2b138bafa6c2c368b233db548cd))

- Update changelog and API docs [skip ci]
  ([`062cff0`](https://github.com/dorel14/whoosh-ng/commit/062cff0de2a8504f3fbd6d50c1aa5cb27b256d54))

- **reranking**: Compare the two multilingual rerankers for small CPUs
  ([`ea364de`](https://github.com/dorel14/whoosh-ng/commit/ea364deda755d4993bd73d36bdeb0ad6fc20b631))

### Performance Improvements

- **hybrid**: Stop widening once every allowed document is found
  ([`1147b7e`](https://github.com/dorel14/whoosh-ng/commit/1147b7ef989720ae916be55322fd493b3b0ed2ee))


## v8.0.1 (2026-12-26)

### Bug Fixes

- **hybrid**: Reject a vector_searcher built on another reader or column
  ([`1d679fd`](https://github.com/dorel14/whoosh-ng/commit/1d679fd6cc8617a0fcad7a2644f7f0eab55dd1a2))

- **lang**: Complete the French stop word list, keep "été"
  ([`d56fffb`](https://github.com/dorel14/whoosh-ng/commit/d56fffb3258f7fa2140d3764c8fdec9045fed174))

- **vector**: Give documents without a vector a zero-vector slot
  ([`b01f192`](https://github.com/dorel14/whoosh-ng/commit/b01f1923e2b405dc3f9babd5779dbd260045eba0))

### Documentation

- Auto-update llms context files [skip ci]
  ([`a162768`](https://github.com/dorel14/whoosh-ng/commit/a162768e90ef7984a05d92045fbd89fc9d3146d1))

- Auto-update llms context files [skip ci]
  ([`4651f6e`](https://github.com/dorel14/whoosh-ng/commit/4651f6ed2787ce431bc683b2dc3274a23a462e61))

- Update changelog and API docs [skip ci]
  ([`90d400d`](https://github.com/dorel14/whoosh-ng/commit/90d400d18d9cfdd623e925a37d1bc3df6b276e76))

- **vector**: Documents without a vector, reuse of the vector matrix
  ([`384a583`](https://github.com/dorel14/whoosh-ng/commit/384a583d6df9796622dd0a55b80c48c163230949))

### Performance Improvements

- **hybrid**: Look up ids on demand and accept a prebuilt VectorSearcher
  ([`b869c2f`](https://github.com/dorel14/whoosh-ng/commit/b869c2f73667b7ae59611b8529f01e716ac11a55))

- **reranking**: Require libembedding-ng 2.2, expose threads and backend
  ([`6353e97`](https://github.com/dorel14/whoosh-ng/commit/6353e97a45ade5e89683acfdced0c22cdd958d66))


## v8.0.0 (2026-12-24)

### Bug Fixes

- Address review of the query page PR
  ([`a0d0791`](https://github.com/dorel14/whoosh-ng/commit/a0d079137ed1904d7c9fc5656913f985c2f6fcab))

- **application**: Open() keeps the current index when reopening fails
  ([`1973045`](https://github.com/dorel14/whoosh-ng/commit/19730455d5a63307a434b3bad3dd67dc15f51a1f))

- **docs**: Make the site build pass MDX compilation
  ([`75c82ed`](https://github.com/dorel14/whoosh-ng/commit/75c82edb51854f137e80d131d447dca060df518d))

- **hybrid**: Apply filter and mask to the vector leg
  ([`31836f2`](https://github.com/dorel14/whoosh-ng/commit/31836f2d96118bf4d56c492791f874afd24cd9cd))

- **hybrid**: Clear TypeError for unsupported filter/mask values
  ([`ed5e5cb`](https://github.com/dorel14/whoosh-ng/commit/ed5e5cb9bd1da630739bf3095899fca152cfdacc))

- **hybrid**: Reject str and bytes as filter/mask docnum collections
  ([`dc6c707`](https://github.com/dorel14/whoosh-ng/commit/dc6c707ac8f11509d4ab369cadd9b305dd1359e9))

- **indexing**: Import numpy lazily so indexing and enrichment load without the vector extra
  ([`cb8d215`](https://github.com/dorel14/whoosh-ng/commit/cb8d215335599517542fc24595a2044c4314572e))

- **studio**: Expand the score tree with expand() instead of an unsupported prop
  ([`51d1bc7`](https://github.com/dorel14/whoosh-ng/commit/51d1bc79e0f042bedbe90c3aa0e738818c800cb0))

- **studio**: Review fixes for operations and query pages
  ([`8e1ce5c`](https://github.com/dorel14/whoosh-ng/commit/8e1ce5cab3e109c9abe252aa4ef5ace07e734d39))

- **studio**: Search every indexed text field when none is picked
  ([`6a4fe43`](https://github.com/dorel14/whoosh-ng/commit/6a4fe43d12ed7aac1d3d4be9d97e71220c815c64))

- **studio**: Use Hit.fields(), cap hybrid offset, reject vector sort
  ([`b631e25`](https://github.com/dorel14/whoosh-ng/commit/b631e2573c53cdd9aa1c5e790234b7697e5d2797))

- **sync**: Fail an incremental run when the source has no incremental_field
  ([`6f27101`](https://github.com/dorel14/whoosh-ng/commit/6f27101788ae9ab428fdc80bbd9a8f1f42436453))

- **sync**: Fail incremental check when incremental_field is missing
  ([`d2b2dca`](https://github.com/dorel14/whoosh-ng/commit/d2b2dca91c87071cf6a48b6e9a3be3c8856107b1))

- **vector**: NumpyProvider.add replaces a known id; remove accepts a generator
  ([`d3d77b3`](https://github.com/dorel14/whoosh-ng/commit/d3d77b313379b8debd54a2d8062a9ded5286346b))

### Documentation

- Add the 8.0 upgrade notes to the migration guide (EN, FR)
  ([`a4474c4`](https://github.com/dorel14/whoosh-ng/commit/a4474c432cd87330d760b9e924838b120b038de1))

- Auto-update llms context files [skip ci]
  ([`9af7162`](https://github.com/dorel14/whoosh-ng/commit/9af71625fa23e222b7cdbf0a9ca018edab388795))

- Auto-update llms context files [skip ci]
  ([`f9dc25a`](https://github.com/dorel14/whoosh-ng/commit/f9dc25aa2558136420587cd9fa81616077e083e4))

- Auto-update llms context files [skip ci]
  ([`c17a3b1`](https://github.com/dorel14/whoosh-ng/commit/c17a3b1b23b5cb4ec66b1f7592ecd08541e48c30))

- Auto-update llms context files [skip ci]
  ([`082ee4e`](https://github.com/dorel14/whoosh-ng/commit/082ee4e5cf396b5def768593bec803b750c2ed45))

- Auto-update llms context files [skip ci]
  ([`a7b0336`](https://github.com/dorel14/whoosh-ng/commit/a7b03363d2729a9556f6736c2c53dfb5f9666c9b))

- Auto-update llms context files [skip ci]
  ([`a595218`](https://github.com/dorel14/whoosh-ng/commit/a5952183782481c283dc591602c5248c1327b1d2))

- Auto-update llms context files [skip ci]
  ([`be25475`](https://github.com/dorel14/whoosh-ng/commit/be254753ffa9a08d4bcf3ddd929862baff675ca1))

- Auto-update llms context files [skip ci]
  ([`b0a9006`](https://github.com/dorel14/whoosh-ng/commit/b0a900669cb46358d256c89bdf49ff8817cda557))

- Auto-update llms context files [skip ci]
  ([`fc8d98e`](https://github.com/dorel14/whoosh-ng/commit/fc8d98e85697ebd46aa5faa7dd28e82913f81e79))

- Auto-update llms context files [skip ci]
  ([`fe267b5`](https://github.com/dorel14/whoosh-ng/commit/fe267b53a1a3e4914dc563ad3ab55535198b9c4a))

- Auto-update llms context files [skip ci]
  ([`36b95e2`](https://github.com/dorel14/whoosh-ng/commit/36b95e2c564a2b7c8543db5fba4b9472101cd09f))

- Auto-update llms context files [skip ci]
  ([`cecc5af`](https://github.com/dorel14/whoosh-ng/commit/cecc5af5cce708b27a5af0961a26450554786065))

- Auto-update llms context files [skip ci]
  ([`6b49870`](https://github.com/dorel14/whoosh-ng/commit/6b498707a55f291a32cc6057fb570abd4a4954d7))

- Auto-update llms context files [skip ci]
  ([`bda35bc`](https://github.com/dorel14/whoosh-ng/commit/bda35bc6948b6aae343f79e6f2b56a292a857ebb))

- Document Studio query facets, matched fields and vector-leg filters
  ([`4c2391d`](https://github.com/dorel14/whoosh-ng/commit/4c2391dcfbd74ff27e5fb7736431619b6a1027c0))

- Introduce Search Studio in the README
  ([`2cba232`](https://github.com/dorel14/whoosh-ng/commit/2cba232935646a30500b5ca02ac3cd3f184824f1))

- Opt in to free SQL queries in the config samples
  ([`ea34de2`](https://github.com/dorel14/whoosh-ng/commit/ea34de2810820430902f8788c3dc536735f5f9ea))

- Update changelog and API docs [skip ci]
  ([`acbc73d`](https://github.com/dorel14/whoosh-ng/commit/acbc73dce4203dce61abee2613de8a375e125eb0))

- What's new in 8.0.0 in the README
  ([`5cdb376`](https://github.com/dorel14/whoosh-ng/commit/5cdb376c39eb5015df3ce8a497af094153d96f29))

- **plugins**: Module docstring says only whoosh_ng.plugins is scanned
  ([`adf769e`](https://github.com/dorel14/whoosh-ng/commit/adf769eeaee58780ab6c0316eb1684ca420fdebb))

- **studio**: Hit detail and strategy comparison (STD-4)
  ([`bc791ea`](https://github.com/dorel14/whoosh-ng/commit/bc791ea916db46a03892f0bf8ddfbb65097951f3))

- **studio**: Keep table rows on one line
  ([`2bc5b70`](https://github.com/dorel14/whoosh-ng/commit/2bc5b7077e34018865ca0cae42f6f9a177351344))

- **studio**: Operations page (STD-5)
  ([`4b0727d`](https://github.com/dorel14/whoosh-ng/commit/4b0727de141a909c6d0fd79c40ec557912bc0041))

### Features

- **application**: SearchApplication.open() for an index built earlier
  ([`2417938`](https://github.com/dorel14/whoosh-ng/commit/2417938eb219f430a802a7b96f48bc7c7c9b6a77))

- **data-sources**: Require allow_free_query=True for free SQL queries
  ([`d0c03b8`](https://github.com/dorel14/whoosh-ng/commit/d0c03b87efdef65962c41a324b9e90074577acb5))

- **hybrid**: Per-stage channel scores in HybridResult (STD-4)
  ([`dd0f99b`](https://github.com/dorel14/whoosh-ng/commit/dd0f99b6549698289d20381cc93a05c0fff89844))

- **introspection**: Describe schema, index statistics and paged browsing
  ([`66c91ca`](https://github.com/dorel14/whoosh-ng/commit/66c91cae110e615938d960a6e8a4645f4a422da0))

- **search**: Query limits, vector-only search, hybrid paging, HTTP sort (STD-3)
  ([`e57ba7c`](https://github.com/dorel14/whoosh-ng/commit/e57ba7cabde993bfe835a964cd89bf76379595a4))

- **studio**: Compute frequent terms on demand on the index page
  ([`eaf5c9e`](https://github.com/dorel14/whoosh-ng/commit/eaf5c9ea60f7ca4e36c2218c4574b1fa3298b3bb))

- **studio**: Datasets section and header navigation (STD-2)
  ([`4611e15`](https://github.com/dorel14/whoosh-ng/commit/4611e15eca2dab5eeb11fde6f46594d75542f7aa))

- **studio**: Disjunctive facet counts
  ([`53dc063`](https://github.com/dorel14/whoosh-ng/commit/53dc0638e8446cd43c4d85b6ddc38f1324d45a3e))

- **studio**: Hit detail, explanation and strategy comparison (STD-4)
  ([`b438a04`](https://github.com/dorel14/whoosh-ng/commit/b438a04331bff4ae0f53ad292d6e67702cbd759b))

- **studio**: Index explorer with schema, statistics and documents tabs (STD-2)
  ([`73d370d`](https://github.com/dorel14/whoosh-ng/commit/73d370d804e4fbd9cf6ac28f2daff4a1b76b6184))

- **studio**: Matched fields, facet filters and plain-French explanations on the query page
  ([`d393c02`](https://github.com/dorel14/whoosh-ng/commit/d393c02c9576b8cc2bd944bf5b1f0a4ebf4e4b84))

- **studio**: Operations page for sync, enrichment queues and backups (STD-5)
  ([`e3cbbd0`](https://github.com/dorel14/whoosh-ng/commit/e3cbbd0d183dec9beb429f9d5d78e1b074d24634))

- **studio**: Query Studio page, lexical, vector and hybrid (STD-3)
  ([`22a62fd`](https://github.com/dorel14/whoosh-ng/commit/22a62fd97b93638f2d9c45ff328543e4055550af))

- **studio**: Scrolling facet lists and an expandable score tree
  ([`44b7408`](https://github.com/dorel14/whoosh-ng/commit/44b74088b147cbf65d6567bbec110e1224cf027a))

- **studio**: Search Studio foundation package (STD-1)
  ([`7e234c1`](https://github.com/dorel14/whoosh-ng/commit/7e234c1bd991f2ed49d5d5ab98b54fe1b10c5dde))

- **studio**: Show matched terms for hybrid hits
  ([`4f2c3ec`](https://github.com/dorel14/whoosh-ng/commit/4f2c3ec335d0ca1a2561e71ec3434b654880685a))

### Performance Improvements

- **sorting**: Cache overlapping facet value lists per segment
  ([`8e014ba`](https://github.com/dorel14/whoosh-ng/commit/8e014baaada5c880bb48a153e0de0e01eccee655))

### Refactoring

- Remove CacheMiddleware and SynonymMiddleware
  ([`c7a9a4b`](https://github.com/dorel14/whoosh-ng/commit/c7a9a4b154d78855ae96c4ab462d9f4e2d1f4de9))

- Remove the deprecated whoosh.utils shim package
  ([`8588542`](https://github.com/dorel14/whoosh-ng/commit/85885428bf362d67f407f49f247f88a1c3bc25d3))

- Scan only the whoosh_ng.plugins entry-point group
  ([`e7914f3`](https://github.com/dorel14/whoosh-ng/commit/e7914f3230caff59a13fee1834b338cfb8cdde1f))

### Breaking Changes

- The legacy plugin entry-point groups (whoosh.plugins, whoosh.datasources, whoosh.vector.providers,
  whoosh.middlewares, whoosh.embeddings, whoosh.language, whoosh.apps) are no longer scanned and
  LEGACY_GROUPS was removed; declare plugins under the whoosh_ng.plugins group instead.

- **data-sources**: A free SQL query without allow_free_query=True now raises
  DataSourceSecurityError; pass allow_free_query=True (or set it in the source options) or use table
  mode.


## v7.3.0 (2026-12-23)

### Bug Fixes

- MultiTerm boost, RamStorage run files, soundex, write_tagint
  ([`6bfce77`](https://github.com/dorel14/whoosh-ng/commit/6bfce77067b36971728ea0f3013c0691b943adcb))

- **codec**: Keep sortable column values across BufferedWriter sessions
  ([`df1f295`](https://github.com/dorel14/whoosh-ng/commit/df1f29553b203fa2e7d3a225dc543a26a1bafeba))

- **collectors**: Use the timer path for TimeLimitCollector in worker threads
  ([`6d16736`](https://github.com/dorel14/whoosh-ng/commit/6d16736d753d269b874f024c6a31f86613868d2d))

- **enrichment**: Fail every task of a failed per-document embed call
  ([`9ace4b3`](https://github.com/dorel14/whoosh-ng/commit/9ace4b3e6fc70a91c2910697b262a1616c30c18e))

- **enrichment**: Keep one document's complete() error out of the batch
  ([`8b0719c`](https://github.com/dorel14/whoosh-ng/commit/8b0719ca56e9d001812db5f1e1306b8c8204788f))

- **enrichment**: Skip deleted documents in the reprocess query
  ([`a4ce798`](https://github.com/dorel14/whoosh-ng/commit/a4ce7989b8cf2eb8d4a73dd23d7b64cc8ec0f8f6))

- **enrichment**: Skip the dense dimension check on sparse vectors
  ([`a8e6899`](https://github.com/dorel14/whoosh-ng/commit/a8e68997a5661dcfca5a6f4a645a16ffc7dfe667))

- **enrichment**: Validate profile models and index the reprocess query
  ([`84995b9`](https://github.com/dorel14/whoosh-ng/commit/84995b92b2f66ee40a41f55a2c45ecf90b9d412b))

- **highlight**: PinpointFragmenter token reuse, strict_phrase with mixed case
  ([`e7c36a2`](https://github.com/dorel14/whoosh-ng/commit/e7c36a26c70556cf93c307927bd337c73a0d77b9))

- **integrations**: Declare an empty __all__ in the integrations package
  ([`e5743cf`](https://github.com/dorel14/whoosh-ng/commit/e5743cf79712282d5051d0b12341082ee67c5a1b))

- **matching**: Keep the score of CoordMatcher with a single term
  ([`1ed0f6a`](https://github.com/dorel14/whoosh-ng/commit/1ed0f6a0f652d2d219113e9187add9ae636d5dcb))

- **qparser**: Quoted atomic values, [abc]*, TO in words, ISO dates
  ([`f4a9c9c`](https://github.com/dorel14/whoosh-ng/commit/f4a9c9cd8e05a9c808f22a664bdfc18a8a7ac446))

- **query**: Skip orphan children in NestedParent
  ([`bae03e9`](https://github.com/dorel14/whoosh-ng/commit/bae03e93ec01cf027313322ecaca4bf0cf6a562d))

- **searching**: No spelling correction on numeric fields, field_terms skips shifted terms
  ([`c8c53d4`](https://github.com/dorel14/whoosh-ng/commit/c8c53d44448d957e5331ae06d3730eeb3db2dc56))

- **searching**: Satisfy lint on correct_query field lookup
  ([`a56db39`](https://github.com/dorel14/whoosh-ng/commit/a56db3968c3efb39bbf1ce51a11e973dc85fcc90))

- **spans**: SpanNot IndexError, Span ne, add Hit.get
  ([`fdbbcd5`](https://github.com/dorel14/whoosh-ng/commit/fdbbcd567d664fd2c2d5c59c66f75affd49051dd))

- **spelling**: Fix MultiCorrector tuple order and ListCorrector first word
  ([`daf6e17`](https://github.com/dorel14/whoosh-ng/commit/daf6e17bda2ff89821bbda4a95508828dfb0ab70))

### Build System

- **deps**: Require taskiq-flow 2 for the enrichment-flow extra
  ([`777438d`](https://github.com/dorel14/whoosh-ng/commit/777438db1cd9daf20ab43ad4bb55cbfe372301fd))

### Documentation

- Auto-update llms context files [skip ci]
  ([`9858728`](https://github.com/dorel14/whoosh-ng/commit/98587287ec00dd05617407240719325e116a1bf6))

- Auto-update llms context files [skip ci]
  ([`5678d79`](https://github.com/dorel14/whoosh-ng/commit/5678d79b4e5f8eacaa9819fba02cbf15bf9df4c7))

- Auto-update llms context files [skip ci]
  ([`ffa30cf`](https://github.com/dorel14/whoosh-ng/commit/ffa30cf442567a59e9dd832fb368e5f746abd3b8))

- Auto-update llms context files [skip ci]
  ([`664f385`](https://github.com/dorel14/whoosh-ng/commit/664f385aaa683d8647888a2ffecc2816b37d03e5))

- Auto-update llms context files [skip ci]
  ([`5c8f9b6`](https://github.com/dorel14/whoosh-ng/commit/5c8f9b641692e8e9ef6babe93a1593b5c8c562d2))

- Auto-update llms context files [skip ci]
  ([`632a5ed`](https://github.com/dorel14/whoosh-ng/commit/632a5ed196bb48d6719022ad0b3955fbfda692cf))

- Auto-update llms context files [skip ci]
  ([`fdb9291`](https://github.com/dorel14/whoosh-ng/commit/fdb92914cf3c64686aa552022a626da373cfe6c8))

- Update changelog and API docs [skip ci]
  ([`243f66f`](https://github.com/dorel14/whoosh-ng/commit/243f66f60bde08281c26438d1b65d404e1e0a795))

- **claude**: NiceGUI design-system rules and the macOS CI change
  ([`8d36d56`](https://github.com/dorel14/whoosh-ng/commit/8d36d56ab77ca4e10c75020409ae4e5f98e152e3))

- **claude**: Restore the Search Studio section; keep only the macOS CI line change
  ([`01b2f01`](https://github.com/dorel14/whoosh-ng/commit/01b2f01f10c2292b1e345102be04b51f899395d3))

### Features

- **enrichment**: Declarative per-source profiles and re-enrichment (ENR-6)
  ([`be9f3dc`](https://github.com/dorel14/whoosh-ng/commit/be9f3dc038dc479e89bcbe0fb7296e72aea25c0b))

- **enrichment**: Error categories, backoff, requeue and model reprocess
  ([`77b73ce`](https://github.com/dorel14/whoosh-ng/commit/77b73ce6b2b741448685811a938582df74d856b4))

- **enrichment**: Optional Taskiq dispatcher, worker task and taskiq-flow pipeline
  ([`2f46fe0`](https://github.com/dorel14/whoosh-ng/commit/2f46fe0b4d3228bf4a5a542c4651811eb9a153a7))

- **enrichment**: Queue status, pause/resume, metrics and HTTP routes (ENR-7)
  ([`2ddcc6d`](https://github.com/dorel14/whoosh-ng/commit/2ddcc6dff97b299e68a85df63210b5b9ac4bc152))

- **enrichment**: Sparse channel and dense/sparse taskiq-flow DAG (ENR-5)
  ([`72a8276`](https://github.com/dorel14/whoosh-ng/commit/72a82761bf02c68055c6839164cdedbd6f9e237b))

- **searching**: Per-index filter and mask in MultiIndexSearcher.search
  ([`018debc`](https://github.com/dorel14/whoosh-ng/commit/018debc89dcb1238befc76f36b29c9878e9f1a4f))

### Performance Improvements

- **enrichment**: Faster hash lookup in the post-commit reconciliation
  ([`021c4d2`](https://github.com/dorel14/whoosh-ng/commit/021c4d2950f70153a62d8809390a4a560927a62c))

- **enrichment**: One SQLite transaction per runner batch
  ([`e91cdb8`](https://github.com/dorel14/whoosh-ng/commit/e91cdb80d9d2aba3692fd8363227a5fa9ee20546))


## v7.2.0 (2026-12-22)

### Bug Fixes

- **api**: Report the package version in the OpenAPI schemas
  ([`17d5d9a`](https://github.com/dorel14/whoosh-ng/commit/17d5d9a71523cca36eb373bdeafb968b27955b7b))

- **api**: Run blocking index reads off the event loop
  ([`e1a2128`](https://github.com/dorel14/whoosh-ng/commit/e1a2128543ac1ce52e46d9594a0bcc07706b04e7))

- **api**: Serve mount() routes under the prefix once
  ([`9a28d2c`](https://github.com/dorel14/whoosh-ng/commit/9a28d2c5cad2eef9da53c17255e57f11f5b8a5c3))

- **appdata**: Reject boolean seeds and documents without an id
  ([`446a536`](https://github.com/dorel14/whoosh-ng/commit/446a5361b4c3fbcbba8c11ec2a81001252d8bca9))

- **appdata**: Time out stalled dataset downloads
  ([`14daa8f`](https://github.com/dorel14/whoosh-ng/commit/14daa8f11abb017b408ea53202260f1ace90bcf6))

- **apps**: Per-process cache temp file, accept float rating counts
  ([`1784ed0`](https://github.com/dorel14/whoosh-ng/commit/1784ed013636931247c382f0f640c8c1901fec6e))

- **apps**: Silence pyright on stoplist=None
  ([`a6b4a44`](https://github.com/dorel14/whoosh-ng/commit/a6b4a4420e1232b589a7cdcffcc3623b5a92a304))

- **apps**: Skip empty titles in suggestions and build them once under a lock
  ([`b316ec6`](https://github.com/dorel14/whoosh-ng/commit/b316ec6c793d7b3e87789b252bb1414137e02b4f))

- **backup**: Make application restore all-or-nothing across index and stores
  ([`9ed1383`](https://github.com/dorel14/whoosh-ng/commit/9ed1383a01ee5e3f92cc32a7548bfd02dd956d8d))

- **backup**: Never let index reopen mask a failed restore
  ([`cbd107c`](https://github.com/dorel14/whoosh-ng/commit/cbd107c3f6129498f795deeb057bdc8c6768b945))

- **backup**: Wrap config, target and hmac key errors in RestoreError/BackupError
  ([`a2088fd`](https://github.com/dorel14/whoosh-ng/commit/a2088fd6248bdd8256c439cde62a7232b4d785c9))

- **backup**: Wrap S3 delete errors and always clean the real-S3 test prefix
  ([`3b336c8`](https://github.com/dorel14/whoosh-ng/commit/3b336c875dd087aa43f2680b38f1e5b1d3ff2030))

- **bench**: Clean usage error for a non-integer document count
  ([`0eb55d6`](https://github.com/dorel14/whoosh-ng/commit/0eb55d63e761751666c32bf41d687513ddfce88e))

- **data_sources**: Resolve secret references in SQL connection strings and accept URL engines
  ([`e264291`](https://github.com/dorel14/whoosh-ng/commit/e264291788602c69a063fbf7249a533f40c3ebd5))

- **data_sources**: Substitute secrets in SQLite paths without percent-encoding
  ([`1995780`](https://github.com/dorel14/whoosh-ng/commit/1995780ab18c778b6eb5baa376d8b07e762aac60))

- **datasets**: Take the dataset lock in FileDatasetStore.delete
  ([`bba2cf5`](https://github.com/dorel14/whoosh-ng/commit/bba2cf5742774858fda9c1a367ca5afa00c7b9d5))

- **enrichment**: A failed vector delete is replayed by the next refresh
  ([`614389e`](https://github.com/dorel14/whoosh-ng/commit/614389ee7051f25e39a8fd55e7f4f54b3d55f7ce))

- **enrichment**: Discard missing docs, keep jobs on reconcile failure, per-kind orphan check
  ([`3f19ed8`](https://github.com/dorel14/whoosh-ng/commit/3f19ed816199547ae169b384e5ad0c9e1c557b3a))

- **enrichment**: Never fail a committed write on outbox errors; clear missing-id error
  ([`0efd220`](https://github.com/dorel14/whoosh-ng/commit/0efd2200f1948560d5492c75cd5830e8aec758d8))

- **enrichment**: Reconcile only the writer's own index; FR page in UTF-8
  ([`2c84913`](https://github.com/dorel14/whoosh-ng/commit/2c8491317ab7f5aebe010f56b6c5324d48f9e5a9))

- **enrichment**: Refuse a vector delete older than the stored generation
  ([`9043b45`](https://github.com/dorel14/whoosh-ng/commit/9043b45ae900bb868e15cb35b6c1deb3c2444f7f))

- **enrichment**: Stale leased jobs end DISCARDED, not DONE
  ([`d28b6c5`](https://github.com/dorel14/whoosh-ng/commit/d28b6c507cb6e84b659742103abbee9cccdbc61f))

- **enrichment**: Vector watermark advances only past applied events
  ([`7b0de9a`](https://github.com/dorel14/whoosh-ng/commit/7b0de9a0b0f4651c94d2fb3bafedbf1c66379122))

- **indexing**: Merge small segments when BatchIndexWriter commits or closes
  ([`6b68621`](https://github.com/dorel14/whoosh-ng/commit/6b686213b78e79c2d8aab9eb5d6e02ff20c0c439))

- **sources**: Follow the driver paramstyle in SQLSource changes and count
  ([`adf21fc`](https://github.com/dorel14/whoosh-ng/commit/adf21fc4a3ceb979c772d2ece234f9689373a41e))

- **sources**: Stream async documents instead of loading them all
  ([`d12754f`](https://github.com/dorel14/whoosh-ng/commit/d12754fb409a8bedb876400048c9c16debb3d8ac))

### Documentation

- Auto-update llms context files [skip ci]
  ([`fbb01b4`](https://github.com/dorel14/whoosh-ng/commit/fbb01b4a516e56e97187b3730364763175d33443))

- Auto-update llms context files [skip ci]
  ([`f490a78`](https://github.com/dorel14/whoosh-ng/commit/f490a78d37c7577ea5988af46368056053f4967b))

- Auto-update llms context files [skip ci]
  ([`e9c8756`](https://github.com/dorel14/whoosh-ng/commit/e9c87561045551db8eb529f8e293d4c93f65846c))

- Auto-update llms context files [skip ci]
  ([`d4ae329`](https://github.com/dorel14/whoosh-ng/commit/d4ae32916f4dee55031317f23c69cf16ff75a95a))

- Auto-update llms context files [skip ci]
  ([`f0656c4`](https://github.com/dorel14/whoosh-ng/commit/f0656c49bc2f915432751f8cff79f820fc925c41))

- Auto-update llms context files [skip ci]
  ([`abc3b90`](https://github.com/dorel14/whoosh-ng/commit/abc3b90bf9543bba96b69119f1150de98af86b01))

- Auto-update llms context files [skip ci]
  ([`9069499`](https://github.com/dorel14/whoosh-ng/commit/9069499e5cfc23a0455f9541eaf3ee61a09dc636))

- Auto-update llms context files [skip ci]
  ([`73b62e5`](https://github.com/dorel14/whoosh-ng/commit/73b62e535d9f025494220b3cc2fa81171492a7fc))

- Auto-update llms context files [skip ci]
  ([`a15229c`](https://github.com/dorel14/whoosh-ng/commit/a15229cad709fd3a5b974898a764d1e0c33bcb7b))

- Auto-update llms context files [skip ci]
  ([`4ac79b6`](https://github.com/dorel14/whoosh-ng/commit/4ac79b61d4386c77316975a691666234314b962c))

- Auto-update llms context files [skip ci]
  ([`cdbf889`](https://github.com/dorel14/whoosh-ng/commit/cdbf88907bb5418966f970894e362ecbc5024a93))

- Auto-update llms context files [skip ci]
  ([`eeedc05`](https://github.com/dorel14/whoosh-ng/commit/eeedc0597872b3e520e1809f910134616e75cd1f))

- Auto-update llms context files [skip ci]
  ([`ac9287b`](https://github.com/dorel14/whoosh-ng/commit/ac9287b40a6df1d4d3c2a353fcf89b91e05dc1ee))

- Auto-update llms context files [skip ci]
  ([`cf27e26`](https://github.com/dorel14/whoosh-ng/commit/cf27e2600fa55878e746bbcb9cce7bd991379dcf))

- Auto-update llms context files [skip ci]
  ([`6e72885`](https://github.com/dorel14/whoosh-ng/commit/6e72885031a05257046c690d198c854dd0842835))

- Auto-update llms context files [skip ci]
  ([`9c787ac`](https://github.com/dorel14/whoosh-ng/commit/9c787ac50293bfd7d4208d2815362df4a3c4215f))

- Auto-update llms context files [skip ci]
  ([`87c5085`](https://github.com/dorel14/whoosh-ng/commit/87c50850a48a22168c42a4db28ed62caf02a4de3))

- Auto-update llms context files [skip ci]
  ([`79d8807`](https://github.com/dorel14/whoosh-ng/commit/79d88073a67c0152645f8206dacce6e3f3a42d8e))

- Auto-update llms context files [skip ci]
  ([`1f2ba44`](https://github.com/dorel14/whoosh-ng/commit/1f2ba440e720aab94dc47700ce073e641e16072d))

- Correct stale claims in backends, plugins, install and stability pages
  ([`864fb07`](https://github.com/dorel14/whoosh-ng/commit/864fb07cf0cc8ed44261f27ed1b9e0832aeb8fec))

- Cross-link overlapping middleware, plugin, autocomplete and data source pages
  ([`eda4828`](https://github.com/dorel14/whoosh-ng/commit/eda482845d5097f8c8014491f564fc0f1dacb874))

- English sidebar labels with French translations in current.json
  ([`e67c7c3`](https://github.com/dorel14/whoosh-ng/commit/e67c7c361ecf05a5c5817e445678a86f95cd25fa))

- Group the sidebar by topic and drop orphan pages
  ([`98268ed`](https://github.com/dorel14/whoosh-ng/commit/98268edbdbe7cfb3fc27990e10ddd38cfff25438))

- Update changelog and API docs [skip ci]
  ([`b184277`](https://github.com/dorel14/whoosh-ng/commit/b1842775f46e3ce9ad322ae362463be49c586b32))

- **api**: Say the auth dependency must take HTTPConnection
  ([`3a3aedb`](https://github.com/dorel14/whoosh-ng/commit/3a3aedb2229e02e3cf73223241875a5b1701e5e3))

- **backends**: Describe the real backends API
  ([`e2dde98`](https://github.com/dorel14/whoosh-ng/commit/e2dde98c59a17423a9dafd6da67ce475f3f96f10))

- **benchmarks**: Explain indexing peak memory and the limitmb knob
  ([`5123dd2`](https://github.com/dorel14/whoosh-ng/commit/5123dd25e3b829142c7a2be1f4d6fa2c73018dc4))

- **benchmarks**: Publish idle-machine results vs Whoosh 2.7 and backup timings
  ([`abca3aa`](https://github.com/dorel14/whoosh-ng/commit/abca3aa74ba973f7f8cd3b06237c2a6dcb831801))

- **enrichment**: Record the 32 % outbox cost as a provisional ENR-1 baseline
  ([`5db5d87`](https://github.com/dorel14/whoosh-ng/commit/5db5d877c89604c9bbd3369e057d1188d9d7d6b4))

- **plugins**: Align API reference and plugin example with the real plugin manager
  ([`e4ecd85`](https://github.com/dorel14/whoosh-ng/commit/e4ecd85dc2c27d655558f2bb6a8de71824ee1303))

### Features

- **appdata**: Dataset manifest format, checksum fetch and deterministic sampling (APPDATA-0)
  ([`a7d2e40`](https://github.com/dorel14/whoosh-ng/commit/a7d2e40f5eb8b926612ee28bb4fe7a8a60e12794))

- **apps**: Add Amazon Video Games and Shopify catalogue dataset manifests
  ([`e69f325`](https://github.com/dorel14/whoosh-ng/commit/e69f32519843c805c5cf5c853072cd62f9bd0c09))

- **apps**: DocumentationSearchApplication template with MDN manifest (APP-DOC)
  ([`e8a4327`](https://github.com/dorel14/whoosh-ng/commit/e8a4327e45bbf70b6d0674fffc02df280e8b09e1))

- **apps**: EcommerceSearchApplication template with WANDS manifest (APP-ECOM)
  ([`1445058`](https://github.com/dorel14/whoosh-ng/commit/1445058a572ca8e96fdad9911e284bb3e3bf42ea))

- **apps**: LogSearchApplication template with LogHub manifest (APP-LOG)
  ([`e143201`](https://github.com/dorel14/whoosh-ng/commit/e143201f19888ee6724b1b0651438abd8eea805d))

- **backup**: Back up and restore the whole application state
  ([`0aaca8b`](https://github.com/dorel14/whoosh-ng/commit/0aaca8b80ab2aea2fd00aa1c0f45cd1ebbbaa549))

- **backup**: CLI, authenticated admin routes and benchmark (BKP-5)
  ([`2a4ce22`](https://github.com/dorel14/whoosh-ng/commit/2a4ce221e69cc47c56911877f1c63ca4ab2536bf))

- **backup**: Incremental content-addressed backups and retention (BKP-3)
  ([`12c070a`](https://github.com/dorel14/whoosh-ng/commit/12c070ae02640a587e61e800d0b7fb15a4eeaa3e))

- **backup**: S3 backup destination (BKP-4)
  ([`b97b7ec`](https://github.com/dorel14/whoosh-ng/commit/b97b7ecf652ce6b3562a6604f5822a3dbf14113c))

- **enrichment**: Enriching batch writer with outbox and reconciliation (ENR-1b)
  ([`9b4b36d`](https://github.com/dorel14/whoosh-ng/commit/9b4b36d1944b539eff94ca25e3fbe036e756a3a3))

- **enrichment**: Job model, outbox and vector side stores (ENR-1a)
  ([`67a3c41`](https://github.com/dorel14/whoosh-ng/commit/67a3c41977e039885e12b6b32b0a011890fb7fcd))

- **enrichment**: Local runner and SearchApplication.refresh_vectors (ENR-2)
  ([`322d7db`](https://github.com/dorel14/whoosh-ng/commit/322d7db636dda7fb137ba78de0f737a424039de7))

### Performance Improvements

- **enrichment**: Bulk enqueue and bulk reconcile in the outbox writer
  ([`c9be607`](https://github.com/dorel14/whoosh-ng/commit/c9be6072620a97a4320d7d47f82616a3f75bf77c))

- **search**: Reuse searchers and one thread pool in SearchHub
  ([`585a4a6`](https://github.com/dorel14/whoosh-ng/commit/585a4a64dc2e4b7efa3320756209ba9b7791ce19))


## v7.1.0 (2026-12-20)

### Bug Fixes

- Blank lines no longer yield empty documents.
  ([`38d51da`](https://github.com/dorel14/whoosh-ng/commit/38d51dab0330be9355983a3d0c30c6c088276173))

- **api**: Bound faceted searches by the timeout and harden aggregation input
  ([`2a60eb1`](https://github.com/dorel14/whoosh-ng/commit/2a60eb1be50330752cd4bb5bfebc32111681b57b))

- **api**: Reject non-object aggs and infinite histogram intervals
  ([`300c4de`](https://github.com/dorel14/whoosh-ng/commit/300c4defd601f948a15dbbcc1be34291eba54f92))

- **benchmark**: Guard empty SPLADE results and judgment-less queries; sync indexing costs
  ([`246a1d6`](https://github.com/dorel14/whoosh-ng/commit/246a1d6acaf3c210e6e8254be31c5e7ac06c6c81))

- **columns**: Keep every invalid sparse value a SparseVectorError
  ([`92ded9e`](https://github.com/dorel14/whoosh-ng/commit/92ded9ea3e897cf3b59913667a3c25f4fc6fd740))

- **config**: Address review findings on engine wiring
  ([`8bbdf7e`](https://github.com/dorel14/whoosh-ng/commit/8bbdf7e7d923cb3e7bba58ee813bf5128183d5b4))

- **config**: Apply the configured fields and dictionary stem overrides
  ([`7720cc3`](https://github.com/dorel14/whoosh-ng/commit/7720cc36a51aad5c7e5993786d49d454c8d1dcf5))

- **config**: Open SQL connection strings and mask config secrets
  ([`8f438bf`](https://github.com/dorel14/whoosh-ng/commit/8f438bfc11dbb4429770b60af1a6b2c599893ee3))

- **data_sources**: Allowlist SQL identifiers and mask secrets
  ([`46babce`](https://github.com/dorel14/whoosh-ng/commit/46babce879b347c6d5dd7c7fbca1fc87eb4a2076))

- **data_sources**: Close only the connections a SQLSource opened
  ([`e67a306`](https://github.com/dorel14/whoosh-ng/commit/e67a306452b29be7ab001b2b8b863f51e6ef39ab))

- **data_sources**: Name the right parameter and wrap factory import errors
  ([`565cebc`](https://github.com/dorel14/whoosh-ng/commit/565cebc3b351f32c88441b7ab412827c02ac0772))

- **evaluation**: Load_qrels now reads BEIR 3-column qrels files and skips
  ([`afb42ae`](https://github.com/dorel14/whoosh-ng/commit/afb42ae3f0c8c7f433fc5d8d32e2bd7afc3f0781))

- **evaluation**: Only skip a recognised BEIR header line in load_qrels
  ([`7927774`](https://github.com/dorel14/whoosh-ng/commit/79277748c87964fdcac0571f4204460c71f2494e))

- **facets**: Address review of faceted search
  ([`32accbe`](https://github.com/dorel14/whoosh-ng/commit/32accbe8bd13a82253858b441e07c9f094c048af))

- **facets**: JSON scores, QueryFacet errors and facet maptypes
  ([`3501c8d`](https://github.com/dorel14/whoosh-ng/commit/3501c8d1bfb2c0431b091961fde756cef9870cdf))

- **fastapi**: Stop timed-out hybrid searches and keep stale vector hits
  ([`c81d2f3`](https://github.com/dorel14/whoosh-ng/commit/c81d2f308041a46daeff08559cd8f62afb2d1819))

- **hybrid**: Give the reranker the query text, not the query syntax
  ([`e764394`](https://github.com/dorel14/whoosh-ng/commit/e76439485e1bf54f0089223c45557a1ad31c0152))

- **index**: Re-read the TOC when a concurrent commit deleted it
  ([`e8cf62b`](https://github.com/dorel14/whoosh-ng/commit/e8cf62b09d6f8346c792f37a146b9820b2350610))

- **query-expansion**: Harden LLMExpander prompt, parsing and timeouts
  ([`e27da11`](https://github.com/dorel14/whoosh-ng/commit/e27da11ac129b8795d85c7f1a8dc6cdaa5a97145))

- **query-expansion**: Keep the finalizer annotation valid on older pyright
  ([`b30f716`](https://github.com/dorel14/whoosh-ng/commit/b30f7168c4bda57fbdc342b027032dba230acf55))

- **query-expansion**: Let calls in flight finish when LLMExpander closes
  ([`bcb53db`](https://github.com/dorel14/whoosh-ng/commit/bcb53dbcb670df7b776fc950be65dc975193aeef))

- **query-expansion**: Shut down the LLMExpander worker pool
  ([`b6de94c`](https://github.com/dorel14/whoosh-ng/commit/b6de94c1ff4b4c9ce66a2c1dbfa8fef2b73ae5a7))

- **reranking**: Collision-free cache keys and tolerant cache reads
  ([`7769e88`](https://github.com/dorel14/whoosh-ng/commit/7769e88e2af7c2b8ab17ced71b4fd1ed9cbfbbc3))

- **reranking**: Narrow optional backend methods without callable()
  ([`62e7f17`](https://github.com/dorel14/whoosh-ng/commit/62e7f17e79c7ce2f09f7965c47afbc2180feb159))

- **reranking**: Silence pyright warning in CachingReranker
  ([`010383e`](https://github.com/dorel14/whoosh-ng/commit/010383eedc9b5d16e18ad4bf4e33c0857223ccc7))

- **reranking**: Type the cached values in CachingReranker
  ([`0dba94a`](https://github.com/dorel14/whoosh-ng/commit/0dba94a591c91a9080a8354a3bb96c846473ef61))

- **schema**: Compare more analyzer settings that change indexed terms
  ([`fd7d001`](https://github.com/dorel14/whoosh-ng/commit/fd7d001da714109b16882a4881c54b7fb2accc5e))

- **schema**: Detect analyzer-only changes when comparing schemas
  ([`6167378`](https://github.com/dorel14/whoosh-ng/commit/61673785eeb0fca2ecec6e01a77696b593990baf))

- **schema**: Infer float NUMERIC for columns with fractional values
  ([`af2f6ed`](https://github.com/dorel14/whoosh-ng/commit/af2f6ed75c272eb4b7382dcbbcf5a14a19a2388e))

- **schema**: Silence the numtype type warning on float NUMERIC fields
  ([`14d43a5`](https://github.com/dorel14/whoosh-ng/commit/14d43a5ac522e5ce6c7f17f1790ff336d6366755))

- **search**: Reject non-searchable and empty search fields
  ([`8680a1b`](https://github.com/dorel14/whoosh-ng/commit/8680a1bbbbc074bf08d6a08331e21783eefb2d6e))

- **search**: Render a reranked document cut by the limit
  ([`1fe758b`](https://github.com/dorel14/whoosh-ng/commit/1fe758b41e4a6ea1004a2d2505fc3ce303b1d6db))

- **studio**: Escape-safe aria labels, combobox ARIA and keyboard fixes
  ([`809cdf5`](https://github.com/dorel14/whoosh-ng/commit/809cdf5eae0b97c63ef5d6aa394d1248d19271c6))

- **vector**: Refuse an unknown dtype when unpickling a VectorColumn
  ([`4067708`](https://github.com/dorel14/whoosh-ng/commit/4067708c9db19ced425630345a241fabf340937a))

- **vector**: Reopen indexes with a VECTOR field under the safe unpickler
  ([`20df4a7`](https://github.com/dorel14/whoosh-ng/commit/20df4a783ea584d4d1b3e9d7a79a382b029f3fa8))

- **views**: Drop old segments on rebuild and serialise application builds
  ([`54de495`](https://github.com/dorel14/whoosh-ng/commit/54de4954341dc764519c2ddb0c4b4d726e593a91))

- **views**: Replace the index content on a full build or reindex
  ([`d3c3851`](https://github.com/dorel14/whoosh-ng/commit/d3c3851821ec4ce38d06b9929a9b432c9ac4b5b8))

### Documentation

- Add the async SQLAlchemy source page (EN and FR)
  ([`4827dda`](https://github.com/dorel14/whoosh-ng/commit/4827ddaaf2f46bd6989e2855843025065ccd6d83))

- Auto-update llms context files [skip ci]
  ([`1a56652`](https://github.com/dorel14/whoosh-ng/commit/1a566520ba5ade36e3f782231c444cca879ab2cc))

- Auto-update llms context files [skip ci]
  ([`077343a`](https://github.com/dorel14/whoosh-ng/commit/077343a0b6969a78251965ed02ff07718d9ac026))

- Auto-update llms context files [skip ci]
  ([`b800b02`](https://github.com/dorel14/whoosh-ng/commit/b800b02e8f237d063af78db3a9b537831a5405e8))

- Auto-update llms context files [skip ci]
  ([`ff327c4`](https://github.com/dorel14/whoosh-ng/commit/ff327c4b150d47c66643abd1c63a702dd8c7d299))

- Auto-update llms context files [skip ci]
  ([`a16cf2d`](https://github.com/dorel14/whoosh-ng/commit/a16cf2d01429ad1e7e6617c6b4a5b5343d8c2492))

- Auto-update llms context files [skip ci]
  ([`a1fb9e4`](https://github.com/dorel14/whoosh-ng/commit/a1fb9e491aee2ff2817e60c2d1452a2f830a4898))

- Auto-update llms context files [skip ci]
  ([`48406c5`](https://github.com/dorel14/whoosh-ng/commit/48406c5eae45e509a251e79c3abead5e86038326))

- Auto-update llms context files [skip ci]
  ([`6aedc6f`](https://github.com/dorel14/whoosh-ng/commit/6aedc6f332c9d7a91011504ff70fe8fa6f171b80))

- Auto-update llms context files [skip ci]
  ([`0d44823`](https://github.com/dorel14/whoosh-ng/commit/0d448234a57eacd10d4355075bb1e2bdd4611e3f))

- Auto-update llms context files [skip ci]
  ([`e648d0d`](https://github.com/dorel14/whoosh-ng/commit/e648d0dff3732eee2eb923c32fd5181ef9c98b4e))

- Auto-update llms context files [skip ci]
  ([`9fa07b1`](https://github.com/dorel14/whoosh-ng/commit/9fa07b1b51936f792e3c1183f44789c69cb57e98))

- Auto-update llms context files [skip ci]
  ([`19fedff`](https://github.com/dorel14/whoosh-ng/commit/19fedff2da2eb2e7f7a628b0ae7ce7e79e6bf7a5))

- Auto-update llms context files [skip ci]
  ([`211ad06`](https://github.com/dorel14/whoosh-ng/commit/211ad06d093119de4f7b2c2e7de7c6123e9fd3a9))

- Auto-update llms context files [skip ci]
  ([`e3875d1`](https://github.com/dorel14/whoosh-ng/commit/e3875d1c3cc0ffd4c0239ad13b718db23c768540))

- Auto-update llms context files [skip ci]
  ([`286fe57`](https://github.com/dorel14/whoosh-ng/commit/286fe5769d1472ce0863d2a0aa88cd7b1b12a4ed))

- Auto-update llms context files [skip ci]
  ([`1ea706a`](https://github.com/dorel14/whoosh-ng/commit/1ea706a971cc0ab060262e67f19d660adf4bd878))

- Auto-update llms context files [skip ci]
  ([`34b55c3`](https://github.com/dorel14/whoosh-ng/commit/34b55c355deb32632a1c10eb216d658a4b0a9774))

- Auto-update llms context files [skip ci]
  ([`eaa997d`](https://github.com/dorel14/whoosh-ng/commit/eaa997d3620b5859f2cc3f1cebdd8c622c060d94))

- Auto-update llms context files [skip ci]
  ([`60b46eb`](https://github.com/dorel14/whoosh-ng/commit/60b46ebd6cc810124d9d93b40e6eda0b83e9a0e3))

- Auto-update llms context files [skip ci]
  ([`9da907f`](https://github.com/dorel14/whoosh-ng/commit/9da907f4b7c141a61dea3b53321d43f4a0ff5634))

- Auto-update llms context files [skip ci]
  ([`f92029e`](https://github.com/dorel14/whoosh-ng/commit/f92029ebe7a4f60452d46ed782b71bc422a864f8))

- Auto-update llms context files [skip ci]
  ([`c5774b8`](https://github.com/dorel14/whoosh-ng/commit/c5774b8bdd67475b8c14185b109f7df943ea4a88))

- Fix alpha meaning in the French hybrid example
  ([`d8e1ed1`](https://github.com/dorel14/whoosh-ng/commit/d8e1ed1fbbe2f91f1a75b90abb81c815e29f2613))

- Update changelog and API docs [skip ci]
  ([`926de50`](https://github.com/dorel14/whoosh-ng/commit/926de505facec64e62317a4176616453783f8fd4))

- **config**: Add migration note for indexes built from config fields
  ([`32db175`](https://github.com/dorel14/whoosh-ng/commit/32db1754bf12c3cfaa7502afff4f2e120dd72881))

- **config**: Document build() wiring, query_expansion and cache blocks (EN/FR)
  ([`1e64e3c`](https://github.com/dorel14/whoosh-ng/commit/1e64e3cba644b99f3fb8d346a466a068865cc27e))

- **csv**: Describe extra cells kept by lenient on_bad_line
  ([`dc1b116`](https://github.com/dorel14/whoosh-ng/commit/dc1b116f133668a857b8f89b91caec9ed4d79e76))

- **csv**: Document CSV options, separators, types and checkpoints (EN/FR)
  ([`79e4602`](https://github.com/dorel14/whoosh-ng/commit/79e4602ece79976c5cea8ee9dd67878280858b49))

- **data_sources**: Add SQL security notes (EN, FR)
  ([`700c56a`](https://github.com/dorel14/whoosh-ng/commit/700c56a3cdf49e88f08bb0c01d042b84d5eaa084))

- **data_sources**: Document the source contract and the connector registry
  ([`997669d`](https://github.com/dorel14/whoosh-ng/commit/997669d1504e2a7eb2f21d85a98b07ab1b0201a8))

- **embeddings**: Note thread safety of AsyncEmbeddingAdapter
  ([`db9376e`](https://github.com/dorel14/whoosh-ng/commit/db9376e96d7c88c45df26be781e6912584a8d728))

- **migration**: Note the rebuild and float inference fixes
  ([`30c0465`](https://github.com/dorel14/whoosh-ng/commit/30c046542881bac2a02a6afd7187986bca15b890))

- **modern**: Add hybrid search page and /hybrid-search endpoint (EN+FR)
  ([`0ba6965`](https://github.com/dorel14/whoosh-ng/commit/0ba6965e8e3109341a501bcfdb3ce13421620894))

- **query-expansion**: Note that the LLM generator path runs code
  ([`e7b2e70`](https://github.com/dorel14/whoosh-ng/commit/e7b2e706ce0a092b862f0f0fa9403a320c535fc4))

- **reranking**: Document application reranker, reranking block and HTTP fields
  ([`4e65cf5`](https://github.com/dorel14/whoosh-ng/commit/4e65cf5f4daf000ba91d26347ea59685b0536875))

- **reranking**: Document batching, CachingReranker, ChunkedReranker and thread-pool decision
  ([`eb9c57e`](https://github.com/dorel14/whoosh-ng/commit/eb9c57eb6d14603903f0fdec8e6d2571037eeb6e))

- **studio**: Add the Search Studio design system
  ([`1351fa0`](https://github.com/dorel14/whoosh-ng/commit/1351fa026c40916134b3c8e1a3d09126ae9585e1))

### Features

- **analysis**: Add optional dictionary segmenters for Chinese, Japanese and Korean
  ([`4d98a20`](https://github.com/dorel14/whoosh-ng/commit/4d98a20c6a9dba0bfe415171dcab3ea5a3138747))

- **api**: Facets and aggregations in the FastAPI search endpoint
  ([`e6aea13`](https://github.com/dorel14/whoosh-ng/commit/e6aea13244daaaa166c735c59e46debb204858fc))

- **application**: Rerank hybrid search from SearchApplication, config and HTTP
  ([`f7dcd25`](https://github.com/dorel14/whoosh-ng/commit/f7dcd25a80cab4c3d77c4b876a6e1640a2783d7a))

- **benchmark**: SPLADE vs BM25 benchmark on BEIR SciFact
  ([`afb42ae`](https://github.com/dorel14/whoosh-ng/commit/afb42ae3f0c8c7f433fc5d8d32e2bd7afc3f0781))

- **columns**: Add SparseVectorColumn for sparse embeddings
  ([`e6e4503`](https://github.com/dorel14/whoosh-ng/commit/e6e45037a91f93e247cee6da16e7dd05c93384e7))

- **config**: Add cache config block for the embedding cache
  ([`3fef2c9`](https://github.com/dorel14/whoosh-ng/commit/3fef2c9dd10caf374fd574dd27fbb27f8bad3f61))

- **config**: Add ConfigEngine.build_api() using APIEngine
  ([`fad02dd`](https://github.com/dorel14/whoosh-ng/commit/fad02dd338479b559fa4933535e3ed18ad268108))

- **config**: Add query_expansion config block
  ([`00f9dba`](https://github.com/dorel14/whoosh-ng/commit/00f9dba1dc70ee0e34bcc6e3b1ad631577528cb1))

- **config**: Pass SearcherEngine output to SearchApplication from build()
  ([`a334809`](https://github.com/dorel14/whoosh-ng/commit/a334809ee01d186c1158c4a67703518ca3cae60d))

- **config**: Wire PluginEngine into ConfigEngine.build()
  ([`f9beae3`](https://github.com/dorel14/whoosh-ng/commit/f9beae36173808252559a72598350da451cb4782))

- **config**: Wire VectorEngine provider into SearchApplication and add hybrid_search
  ([`48390c3`](https://github.com/dorel14/whoosh-ng/commit/48390c3e38f32022187bdbabe9b42f64e10e8f24))

- **csv**: CSV options, type discovery, checkpoints, separators and get(id)
  ([`38d51da`](https://github.com/dorel14/whoosh-ng/commit/38d51dab0330be9355983a3d0c30c6c088276173))

- **data_sources**: Add capabilities, validate/get/close contract and error codes
  ([`672c418`](https://github.com/dorel14/whoosh-ng/commit/672c418f690798b949fa403f9bcce3552f5cd8ff))

- **data_sources**: Add secrets masking helpers
  ([`f7bbdf0`](https://github.com/dorel14/whoosh-ng/commit/f7bbdf0eb7553782a43307fee43c46b18e32117c))

- **data_sources**: Add the connector registry and whoosh_ng.connectors entry points
  ([`ba39dd4`](https://github.com/dorel14/whoosh-ng/commit/ba39dd4e75d26e5f74f12a11e0763e1043ff4369))

- **embeddings**: Add AsyncEmbeddingProvider and AsyncEmbeddingAdapter
  ([`3c97df1`](https://github.com/dorel14/whoosh-ng/commit/3c97df1c8e7d6d1a55517b11ee619abb0cae90f9))

- **evaluation**: Relevance metrics and system comparison
  ([`ff3e05b`](https://github.com/dorel14/whoosh-ng/commit/ff3e05b8ab45f97b11da0f230b519f7359510b95))

- **fastapi**: Add opt-in /metrics route
  ([`646a659`](https://github.com/dorel14/whoosh-ng/commit/646a659240c2961c49db0df91d3e2c7038d10d39))

- **fastapi**: Add POST /hybrid-search with per-hit explanation
  ([`e86d3f7`](https://github.com/dorel14/whoosh-ng/commit/e86d3f793a983d05b06a9196dd6b92166d896bfe))

- **indexing**: Add delete_by_term and delete_by_query to the batch writers
  ([`2ff546d`](https://github.com/dorel14/whoosh-ng/commit/2ff546ddef966a95286fc2df720bcdd4cdb0c779))

- **query-expansion**: Add LLMExpander based on a callable protocol
  ([`6665b73`](https://github.com/dorel14/whoosh-ng/commit/6665b7388e907cf31dcaf7ac3ac69cffda8356f8))

- **reranking**: Add CachingReranker
  ([`3999ae5`](https://github.com/dorel14/whoosh-ng/commit/3999ae5761594c348a89c91372b773427f60db2b))

- **reranking**: Add ChunkedReranker for long documents
  ([`33f8426`](https://github.com/dorel14/whoosh-ng/commit/33f84260bd5b20bcf3d58bcdca6201134afb01b3))

- **reranking**: Test rerank_min_score and add --reranker to the hybrid benchmark
  ([`6e03ce2`](https://github.com/dorel14/whoosh-ng/commit/6e03ce228a8b0647096474ad0bfe12d028789f4e))

- **search**: Add group and fields options to string queries
  ([`e9eafa0`](https://github.com/dorel14/whoosh-ng/commit/e9eafa091f4afae33b2572247a96bd1bf2bcd98b))

- **search**: Faceted search with drill-down filters
  ([`291f490`](https://github.com/dorel14/whoosh-ng/commit/291f4904d8118d542124171f61e8b69ba74c71d2))

- **search**: Fuse sparse (SPLADE) results in HybridSearcher
  ([`f398796`](https://github.com/dorel14/whoosh-ng/commit/f3987963ea96bb76bddc2519b3ebf09341607bb7))

- **search**: Metric and bucket aggregations
  ([`f8c2a5b`](https://github.com/dorel14/whoosh-ng/commit/f8c2a5bd507372b6e8eba81f4a3782584332c9c7))

- **search**: Query expansion in hybrid search
  ([`44e560e`](https://github.com/dorel14/whoosh-ng/commit/44e560eb85bb43ae0ad773424d7c4ddbaf46ef24))

- **search**: Unified search explanation across lexical, vector, fusion and rerank
  ([`84bf7aa`](https://github.com/dorel14/whoosh-ng/commit/84bf7aaef81674352abac5586b1393f85399e7b0))

### Performance Improvements

- **benchmark**: Compare sync and async SQLAlchemy sources on indexing
  ([`b79d96d`](https://github.com/dorel14/whoosh-ng/commit/b79d96d9087a8287bfe34702e223618ea3576a21))

- **benchmark**: Hybrid vs BM25 relevance benchmark on BEIR SciFact
  ([`c11b403`](https://github.com/dorel14/whoosh-ng/commit/c11b403212f938ac76f27f8237c3c033a8123565))


## v7.0.1 (2026-12-14)

### Bug Fixes

- **search**: Import HybridSearcher and VectorSearcher lazily
  ([`0a7b0b0`](https://github.com/dorel14/whoosh-ng/commit/0a7b0b084a7dc809dd30993ff6d9e0d4b0cc009f))

### Documentation

- Update changelog and API docs [skip ci]
  ([`63694ed`](https://github.com/dorel14/whoosh-ng/commit/63694eda7c3465b5c8efbef20c4697789423dded))


## v7.0.0 (2026-12-14)

### Bug Fixes

- **analysis**: Accept Whoosh kwargs in modern analyzers used as schema analyzers
  ([`5c48392`](https://github.com/dorel14/whoosh-ng/commit/5c483925f6419b54e40c7324605efa9e3a841ec8))

- **analysis**: Keep every token in cached and multilingual analyzers
  ([`ecbfec9`](https://github.com/dorel14/whoosh-ng/commit/ecbfec9ddbd505bb9a3441671aef52da7d1e8ae1))

- **api**: Read hub weights from one snapshot and key facets by JSON text
  ([`f9562f3`](https://github.com/dorel14/whoosh-ng/commit/f9562f336038df3d79050d5767ff65bd0fa2f7bd))

- **application**: Keep search results readable after search()
  ([`a6915e4`](https://github.com/dorel14/whoosh-ng/commit/a6915e42f7378bc5b49048e44c2c9d69eea461cc))

- **application**: One searcher per thread in SearchApplication
  ([`7e2d3ad`](https://github.com/dorel14/whoosh-ng/commit/7e2d3ad5b7ea4748de964e67577b4371a0f9a04b))

- **automata**: FSA operations on NFAs, dead ends, union and minimize
  ([`a2cb6d3`](https://github.com/dorel14/whoosh-ng/commit/a2cb6d3de757899b29ad0843e70b759f8fce335f))

- **automata**: FST cursor skip_to, stale accept values, add_spelling on W3
  ([`f5936ec`](https://github.com/dorel14/whoosh-ng/commit/f5936ec0a8970559b682d91d89de2cdea8660ce2))

- **automata**: Fst Cursor.skip_to returns a bool like BaseCursor.skip_to
  ([`00b2aaf`](https://github.com/dorel14/whoosh-ng/commit/00b2aaf7bfadce3ba0c0203e0834a3fed290b949))

- **automata**: Generic skip_to, insert validation, falsy FST values
  ([`48f542a`](https://github.com/dorel14/whoosh-ng/commit/48f542a1ed71f18dfe3e908b352f0a518589437f))

- **automata**: Pass an int to bytes() in FSA path building
  ([`44345e9`](https://github.com/dorel14/whoosh-ng/commit/44345e991615707db4fe5d491544a7d70f301f7c))

- **cache**: Build registry backends outside the lock; document shared values
  ([`ce03359`](https://github.com/dorel14/whoosh-ng/commit/ce03359f0b87c80c18c3f79ebead6d45748f138d))

- **cache**: Stream Redis clear/stats, type the client, pin redis<9
  ([`f0c50f1`](https://github.com/dorel14/whoosh-ng/commit/f0c50f198c0f0e3585be123e35f299f2cb61b924))

- **codec**: Drop unreachable int branch in W2 OLD_NUMERIC
  ([`f331cc4`](https://github.com/dorel14/whoosh-ng/commit/f331cc4255db59ca48c2b719446178f1c5c3bd8e))

- **codec**: Repair legacy W2 codec paths found by new tests
  ([`5a27da9`](https://github.com/dorel14/whoosh-ng/commit/5a27da9d124ccfd8faf4459d22446d4b3af61dd2))

- **columns**: CompressedBlockColumn reads, missing docs, iteration; ClampedNumericColumn
  ([`c0b8693`](https://github.com/dorel14/whoosh-ng/commit/c0b86936f0375635fcd91c2240af00306a999d46))

- **data-sources**: Incremental SQL queries keep working with ORDER BY
  ([`bb1531d`](https://github.com/dorel14/whoosh-ng/commit/bb1531d5c373b9d2a7a901c926d846caa289ad65))

- **data-sources**: Parquet fallback works with polars and empty files
  ([`478ad96`](https://github.com/dorel14/whoosh-ng/commit/478ad966848832502163f7ba6a649ff19b858ab1))

- **filedb**: SubFile seek-from-end and subset, CompoundStorage repr, OverlayStorage index
  ([`462b2ce`](https://github.com/dorel14/whoosh-ng/commit/462b2ce70efda667990312e1be498dca9836c2e2))

- **filetables**: Cdb_hash on bytes, fielded ranges and closest_term
  ([`863ae25`](https://github.com/dorel14/whoosh-ng/commit/863ae2516ebd7b362095f1801e50271102ac5e38))

- **formats**: Fix inverted subscript when combining overlapping Characters postings
  ([`6ccfd4a`](https://github.com/dorel14/whoosh-ng/commit/6ccfd4a78d3b521d74acbed02c6ef88cf5ca0ef7))

- **idsets**: RoaringIdSet add/find/iter, MultiIdSet membership, ReverseIdSet.last
  ([`16c9547`](https://github.com/dorel14/whoosh-ng/commit/16c95474ea5ed2950c9dfa9cf309e93ec1d5d954))

- **lang**: Stemmer instances pickled without legacy keep their old stems
  ([`e321d3c`](https://github.com/dorel14/whoosh-ng/commit/e321d3c039b724891b1267d17d111bf3408244bc))

- **matching**: AndNotMatcher excluded its first document only on equal start ids
  ([`9000b52`](https://github.com/dorel14/whoosh-ng/commit/9000b52d2b55f94c52bebc52d4d6a5a888644cf6))

- **matching**: DisjunctionMax and AndMaybe scoring, BitSet and stored column edge cases
  ([`1f6f216`](https://github.com/dorel14/whoosh-ng/commit/1f6f216e405d904d427936ba2a5f3c79ff84ce1b))

- **profiling**: Keep profiled documents, copy reused tokens, DATETIME branch
  ([`4d34028`](https://github.com/dorel14/whoosh-ng/commit/4d34028f6995d4b389493e61ba084d4773222d86))

- **profiling**: Process memory fallbacks; share copy_token
  ([`de6f43a`](https://github.com/dorel14/whoosh-ng/commit/de6f43a9d273dbd7fed453f82fcb9d4a2cc5651a))

- **qparser**: Repair GroupNode.apply, node_after off-by-one and ErrorNode without node
  ([`1462a88`](https://github.com/dorel14/whoosh-ng/commit/1462a88d3823650ae519eeeaf53f765a026596ae))

- **reading**: Spelling suggestions on W2 segments fall back to a term scan
  ([`ba87aab`](https://github.com/dorel14/whoosh-ng/commit/ba87aab7b1661219e6b40e8a0463f0ae0b937e8e))

- **search**: Asearch opens, searches and registers cleanup in one worker call
  ([`0d9571e`](https://github.com/dorel14/whoosh-ng/commit/0d9571ea48e94c43909613ef4a38363883f8a68d))

- **search**: DFree, PositionBoostWeighting and Index.asearch
  ([`144dba4`](https://github.com/dorel14/whoosh-ng/commit/144dba4c17174166790c87180ab715b2e7d5a052))

- **search**: Explain three-clause and scaled Or queries correctly
  ([`5ddc1a3`](https://github.com/dorel14/whoosh-ng/commit/5ddc1a362ac184b328ff5b459c13f426b396a580))

- **search**: Keep auto_discover going when one index fails to open
  ([`7ba2ffb`](https://github.com/dorel14/whoosh-ng/commit/7ba2ffba39bfe713f4e2b2e19aa58ef87119ef0a))

- **search**: Search a repeated index name only once
  ([`38640e1`](https://github.com/dorel14/whoosh-ng/commit/38640e196886875e5e0ccbc7d8cac8b337b1f8da))

- **searching**: Close-safe ThreadLocalSearchers, keep kwargs on reopen
  ([`1e33967`](https://github.com/dorel14/whoosh-ng/commit/1e339674e1ffd8c30001818deca9128cb4de2ca1))

- **sorting**: Use 'other' key for unmatched docs in overlapping QueryFacet and handle missing
  vectors
  ([`fd5a32b`](https://github.com/dorel14/whoosh-ng/commit/fd5a32b9295bb1c933a13d4c392aa5ab618f755f))

- **sources**: Close inner generators when sync batches or changes stop early
  ([`d4b76cb`](https://github.com/dorel14/whoosh-ng/commit/d4b76cba563e552eb0c4e509cc0a8504ce8b8b07))

- **sources**: List iterable types in the unsupported-type error
  ([`db4485c`](https://github.com/dorel14/whoosh-ng/commit/db4485c0406a677cc821dece60558d7b656b936a))

- **views**: Drop stale copies of rejected updates and lock QualityReport
  ([`9ce3c22`](https://github.com/dorel14/whoosh-ng/commit/9ce3c224394124ed9c7594de8f5969eca83b016d))

- **views**: Refuse exclude in contract mode and convert FieldSpec defaults
  ([`d51ed3c`](https://github.com/dorel14/whoosh-ng/commit/d51ed3c7df43b1c1b3ab58fb5143bc39d5cdc22e))

### Documentation

- Add the 7.0 migration guide
  ([`b87cc71`](https://github.com/dorel14/whoosh-ng/commit/b87cc716d0352dc443c4a3bcc2dbf89ecd8d99d1))

- Auto-update llms context files [skip ci]
  ([`b6a67ef`](https://github.com/dorel14/whoosh-ng/commit/b6a67ef9c5cbb89f5bfecb6117d8d332d8dfedf9))

- Auto-update llms context files [skip ci]
  ([`cbe9b94`](https://github.com/dorel14/whoosh-ng/commit/cbe9b9470c28487e7fc5613c5b33a36eece03859))

- Auto-update llms context files [skip ci]
  ([`cfd5c51`](https://github.com/dorel14/whoosh-ng/commit/cfd5c5181c322185936f2d62176689b6f74f56f8))

- Auto-update llms context files [skip ci]
  ([`63cd59f`](https://github.com/dorel14/whoosh-ng/commit/63cd59f2452139b817e41ef24fb398345d3c885c))

- Auto-update llms context files [skip ci]
  ([`51709d3`](https://github.com/dorel14/whoosh-ng/commit/51709d3828c7639136a48186ebd7c1fc6fc30b5c))

- Auto-update llms context files [skip ci]
  ([`5bb77b3`](https://github.com/dorel14/whoosh-ng/commit/5bb77b3b159738ea2cce0f59f519fb48c16a0bef))

- Auto-update llms context files [skip ci]
  ([`a6f2404`](https://github.com/dorel14/whoosh-ng/commit/a6f2404b16bd0f58c4466f73a177f3d98c874aa9))

- Auto-update llms context files [skip ci]
  ([`b8ff6a9`](https://github.com/dorel14/whoosh-ng/commit/b8ff6a94997e644f7589d01343012b6858855b0f))

- Auto-update llms context files [skip ci]
  ([`a690e75`](https://github.com/dorel14/whoosh-ng/commit/a690e75b972b863b79ab0b3fcc651b01737e68d7))

- Auto-update llms context files [skip ci]
  ([`75f9abe`](https://github.com/dorel14/whoosh-ng/commit/75f9abed12494d1f25259bdcad9bd6d3d8384b5b))

- Auto-update llms context files [skip ci]
  ([`848de32`](https://github.com/dorel14/whoosh-ng/commit/848de32720f34757a482c008a5ee06f37933af6d))

- Auto-update llms context files [skip ci]
  ([`0a1b420`](https://github.com/dorel14/whoosh-ng/commit/0a1b42039ca44cc6f33fd564310349fda685d756))

- Auto-update llms context files [skip ci]
  ([`bfce02c`](https://github.com/dorel14/whoosh-ng/commit/bfce02cf405ee34e30e72e42b0a843b218f35f66))

- Auto-update llms context files [skip ci]
  ([`6be318c`](https://github.com/dorel14/whoosh-ng/commit/6be318cf0b89c2f0f0e959c7ab38af4b0c52fdd8))

- Auto-update llms context files [skip ci]
  ([`694f584`](https://github.com/dorel14/whoosh-ng/commit/694f5844704fe1728b25e7be853d7abc119b1ccf))

- Auto-update llms context files [skip ci]
  ([`56cf0c2`](https://github.com/dorel14/whoosh-ng/commit/56cf0c2d6c4e81f8d31853fe4f6cf9cef18f560a))

- **backends**: Mark whoosh.backends as experimental
  ([`9734f41`](https://github.com/dorel14/whoosh-ng/commit/9734f41cedb2dd01564de6b6c834196782163765))

- **searching**: Explain the filter cache locking and the legacy _filter_cache
  ([`1542ea6`](https://github.com/dorel14/whoosh-ng/commit/1542ea6f0df80a5107f6702891c4466b9961364a))

### Features

- **analysis**: Add a CJK bigram tokenizer and analyzer
  ([`28865f4`](https://github.com/dorel14/whoosh-ng/commit/28865f48f633a247839f894372fb7267cf917042))

- **analysis**: Track stemming-library versions, add snowballstemmer backend
  ([`d77bcc1`](https://github.com/dorel14/whoosh-ng/commit/d77bcc18975a7a25bcbf8828f656d680348ad170))

- **api**: Serve a SearchHub over HTTP with create_hub_app
  ([`fc1ecf6`](https://github.com/dorel14/whoosh-ng/commit/fc1ecf64363f9bc34ea77fb2973de5deab786e88))

- **cache**: CacheBackend, MemoryCacheBackend, CacheRegistry and embedding cache
  ([`177ee5d`](https://github.com/dorel14/whoosh-ng/commit/177ee5d9a51423c156538305156ece94b3cbd2f6))

- **cache**: Optional RedisCacheBackend
  ([`9378b3d`](https://github.com/dorel14/whoosh-ng/commit/9378b3d6a9ac12dcd2cb3207ca809cf284e15985))

- **data-sources**: IterableSource and AsyncIterableSource for application-fed rows
  ([`d9263b1`](https://github.com/dorel14/whoosh-ng/commit/d9263b1608fc20fb839e1c0e2e611b36ac350e29))

- **embeddings**: Default LibEmbeddingProvider to quantization="auto"
  ([`3125fcf`](https://github.com/dorel14/whoosh-ng/commit/3125fcf2e4f392db2ee1a5c8c91114af123a6189))

- **indexing**: Add commit() and async single-document writer methods
  ([`a767c54`](https://github.com/dorel14/whoosh-ng/commit/a767c54eceffe18c5d60f24c48ff75fc7d1689b5))

- **indexing**: Add_document, update_document and delete_document on BatchIndexWriter
  ([`2fb073d`](https://github.com/dorel14/whoosh-ng/commit/2fb073d9f7bbf3946164c83724136d3123fb5e2d))

- **lang**: Align Finnish, Hungarian and Spanish Snowball ports (version 3)
  ([`7479b8a`](https://github.com/dorel14/whoosh-ng/commit/7479b8a64814dede3555a3e91e111ba506d208b1))

- **lang**: Version the Snowball ports so existing indexes keep their stems
  ([`77da664`](https://github.com/dorel14/whoosh-ng/commit/77da664f9e9f8cf25b9a7df4ccfe2fac82b0ac23))

- **query**: Rank prefix, wildcard, regex and fuzzy queries by default
  ([`e0def23`](https://github.com/dorel14/whoosh-ng/commit/e0def23236de4927727f65267ee25ad63a090758))

- **search**: Explain hits and count facets across indexes
  ([`0270491`](https://github.com/dorel14/whoosh-ng/commit/0270491b90b367da4a9e31a9ec9c3c4d7c44f39b))

- **searching**: Add MultiIndexSearcher with rank fusion across indexes
  ([`ca6b257`](https://github.com/dorel14/whoosh-ng/commit/ca6b257ee36b24de137481d0f03ef76d703674a1))

- **searching**: Add SearchHub registry with collections and discovery
  ([`736c130`](https://github.com/dorel14/whoosh-ng/commit/736c13091f6064725764e372bd7863f4a2554d4b))

- **searching**: Explain how a document's score is built
  ([`149f48f`](https://github.com/dorel14/whoosh-ng/commit/149f48f2915b4d40d052b7726e9329aefeee1362))

- **views**: Add FieldSpec contracts, schema modes and a quality report
  ([`5bde75d`](https://github.com/dorel14/whoosh-ng/commit/5bde75ded665d5d2a0e3ea51ec44a8d551d298d0))

- **views**: Detect schema drift before an incremental refresh
  ([`71f8dc2`](https://github.com/dorel14/whoosh-ng/commit/71f8dc2b1524aff11655fbac45b749712fbccbb3))

### Performance Improvements

- Faster conjunctions, indexing and vector adds
  ([`4dde62f`](https://github.com/dorel14/whoosh-ng/commit/4dde62f098ef234fb4134960d68d900031283cc8))

- Preload wide scored ORs, lighter hybrid fusion, benchmark suite
  ([`ebbdc9f`](https://github.com/dorel14/whoosh-ng/commit/ebbdc9f401683432df541c2e1a82b1ff69df54a4))

- **analysis**: Precompile the is_cjk pattern
  ([`a43034f`](https://github.com/dorel14/whoosh-ng/commit/a43034ffbe469d81bf13fe4488c442bc0c919b29))

- **api**: Reuse one searcher per thread in the FastAPI and admin apps
  ([`e5d3a2c`](https://github.com/dorel14/whoosh-ng/commit/e5d3a2c0b7192169331bb0f63e313779950d65ad))

- **cache**: Batched get_many/set_many; cache benchmark workload
  ([`1ae192f`](https://github.com/dorel14/whoosh-ng/commit/1ae192f9361862430a1eece5cad6e94a56faa7d6))

- **filedb**: Copy-free readinto, idempotent close for _ViewReader
  ([`8fb9b0a`](https://github.com/dorel14/whoosh-ng/commit/8fb9b0a55bbc1f686f0692c6253974975896721e))

- **filedb**: Read compound segment files in place instead of copying them
  ([`18f0d46`](https://github.com/dorel14/whoosh-ng/commit/18f0d467e6ac58a8fb49cecfd5e5e225f9c070d7))

- **formats**: Single-byte fast path when decoding positions
  ([`1621e8f`](https://github.com/dorel14/whoosh-ng/commit/1621e8f1364a53b00780e5d75f3302146131c5d3))

- **matching**: Cache block-quality support, fast exact phrases
  ([`9c135e2`](https://github.com/dorel14/whoosh-ng/commit/9c135e2fde8543d0741521ea4cb85f9812cb1330))

- **search**: AND NOT via AndNotMatcher, direct field length lookup in scorers
  ([`dd72627`](https://github.com/dorel14/whoosh-ng/commit/dd7262751622638d876c0eec0e030fcb067f0c34))

- **searching**: Cache filter doc sets per searcher
  ([`251706c`](https://github.com/dorel14/whoosh-ng/commit/251706c597d5b3f772fb9cd81791a326fee76b24))

- **writing**: Stream merged segments instead of re-sorting their postings
  ([`208b1f7`](https://github.com/dorel14/whoosh-ng/commit/208b1f788eeaeb07968a1502d359431ffc7d1b3b))

### Breaking Changes

- **query**: Prefix, Wildcard, Regex and FuzzyTerm now default to constantscore=False. On indexes of
  up to 5000 documents (and for expansions over 1024 terms) their hits used to all score 1.0; they
  are now ranked by the searcher's weighting. Matched documents are unchanged. Pass
  constantscore=True to get a constant score (the query boost).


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
