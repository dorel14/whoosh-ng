---
title: "Historique des modifications"
sidebar_position: 80
sidebars: changelogSidebar
---

# Historique des modifications

Notes de version pour Whoosh-NG, generees automatiquement a partir des releases GitHub et des messages de commits.

## v8.1.1 (2026-12-27)
**Tag**: `v8.1.1`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **hybrid**: A list without the document adds nothing to the weighted score ([`7e0450d`](https://github.com/dorel14/whoosh-ng/commit/7e0450d9a37da33d4d20bbc1137ca9c859dc965d))

### Documentation

- Auto-update llms context files [skip ci] ([`5d5b744`](https://github.com/dorel14/whoosh-ng/commit/5d5b7447c5c7ced7df28bb9b57c02a0a39b31964))

- Update changelog and API docs [skip ci] ([`0a9cabd`](https://github.com/dorel14/whoosh-ng/commit/0a9cabd97e6dc811f0473aefb72bb8b8ee08d3df))

---

**Detailed Changes**: [v8.1.0...v8.1.1](https://github.com/dorel14/whoosh-ng/compare/v8.1.0...v8.1.1)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.1.1 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]

### Bug Fixes

- a list without the document adds nothing to the weighted score

### Code Refactoring

- normalise each list's score in one place

### Other

- Merge pull request #681 from dorel14/fix/680-weighted-fusion
- Merge pull request #682 from dorel14/dev


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.1.1)

## v8.1.0 (2026-12-27)
**Tag**: `v8.1.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- A segment without any vector made VectorSearcher raise ValueError. ([`e762a38`](https://github.com/dorel14/whoosh-ng/commit/e762a3870176ccb14b0a5c34337320ac4500d8f1))

- **codec**: Refuse MemoryCodec in a writer that saves to an index ([`f56fa48`](https://github.com/dorel14/whoosh-ng/commit/f56fa485a5dabb076f806d36d99e544f652c8f79))

- **vector**: Release live masks left without their block ([`b503862`](https://github.com/dorel14/whoosh-ng/commit/b503862689afd0197edb771c6ed4e5170b99a29f))

- **writing**: Discard everything of a refused document ([`443afef`](https://github.com/dorel14/whoosh-ng/commit/443afef53e84f92b914f3e847820114a964ac6d2))

- **writing**: MpWriter no longer hangs on a dead or cancelled sub-process ([`7cbf7f2`](https://github.com/dorel14/whoosh-ng/commit/7cbf7f26a246f05eec54b46ccfc2abb743b67401))

- **writing**: Never lose documents silently with MpWriter ([`7bcd280`](https://github.com/dorel14/whoosh-ng/commit/7bcd280ebddc9687906012dc838cf4ed605de95f))

- **writing**: Review comments on refused documents and MpWriter ([`a52c0fe`](https://github.com/dorel14/whoosh-ng/commit/a52c0feea33173be28787b069c84e4c098e05580))

### Documentation

- Auto-update llms context files [skip ci] ([`3593e82`](https://github.com/dorel14/whoosh-ng/commit/3593e820836e2d91e0ac0a5102bb33a4902dea09))

- Auto-update llms context files [skip ci] ([`9f0efe3`](https://github.com/dorel14/whoosh-ng/commit/9f0efe3c873250f8102dd945e46c905f4b5a4bd4))

- Auto-update llms context files [skip ci] ([`4a0558c`](https://github.com/dorel14/whoosh-ng/commit/4a0558c55105ebae84cc6c8f53eb6ce378ae5d59))

- Auto-update llms context files [skip ci] ([`1ab367a`](https://github.com/dorel14/whoosh-ng/commit/1ab367a7b450ea6c1a83a42a013b2cbed0f2fd5c))

- Update changelog and API docs [skip ci] ([`ca152bc`](https://github.com/dorel14/whoosh-ng/commit/ca152bcf4cf52f0f1a220aac7c5872327e39b86e))

- **hybrid**: Keep a local reference to the shared VectorSearcher ([`2d0ae43`](https://github.com/dorel14/whoosh-ng/commit/2d0ae43c3d2c165711bc4132538bea2f3ab0cc22))

### Features

- **hybrid**: Reuse a VectorSearcher across searchers of an unchanged index ([`ea3df2c`](https://github.com/dorel14/whoosh-ng/commit/ea3df2c91b4e2fef578e488e38dd1a66d8c9a91d))

- **sparse**: Record the encoder of a SPARSE field and refuse to mix models ([`56c2d56`](https://github.com/dorel14/whoosh-ng/commit/56c2d5665c7a80477889b25cbedd1e91dbe6a867))

### Performance Improvements

- **vector**: Bulk-read vector columns and cheaper filtered search ([`e762a38`](https://github.com/dorel14/whoosh-ng/commit/e762a3870176ccb14b0a5c34337320ac4500d8f1))

- **vector**: Cache vectors per segment ([`1f92452`](https://github.com/dorel14/whoosh-ng/commit/1f924529b03dcbb62ff9e646661b775fdc6d26c8))

---

**Detailed Changes**: [v8.0.4...v8.1.0](https://github.com/dorel14/whoosh-ng/compare/v8.0.4...v8.1.0)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.1.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- keep a local reference to the shared VectorSearcher
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Features

- reuse a VectorSearcher across searchers of an unchanged index
- record the encoder of a SPARSE field and refuse to mix models

### Performance Improvements

- cache vectors per segment
- bulk-read vector columns and cheaper filtered search

### Bug Fixes

- release live masks left without their block
- discard everything of a refused document
- never lose documents silently with MpWriter
- MpWriter no longer hangs on a dead or cancelled sub-process
- review comments on refused documents and MpWriter
- refuse MemoryCodec in a writer that saves to an index

### Other

- Merge pull request #674 from dorel14/feat/673-reuse-vector-searcher
- Merge pull request #676 from dorel14/feat/675-vector-segment-cache
- Merge branch 'dev' into feat/677-sparse-model-id
- Merge pull request #678 from dorel14/feat/677-sparse-model-id
- Merge remote-tracking branch 'origin/dev' into dev
- Merge pull request #679 from dorel14/dev

### Code Refactoring

- check field values inside _check_fields
- name what an indexing sub-process sends back


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.1.0)

## v8.0.4 (2026-12-27)
**Tag**: `v8.0.4`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **search**: Reject a set of non-docnums passed as filter or mask ([`36ca122`](https://github.com/dorel14/whoosh-ng/commit/36ca1226a5dfd5a6d23765538ddea54382807077))

### Documentation

- Update changelog and API docs [skip ci] ([`254aad6`](https://github.com/dorel14/whoosh-ng/commit/254aad64b1d0c23b0accb462f186fade7e1558a1))

---

**Detailed Changes**: [v8.0.3...v8.0.4](https://github.com/dorel14/whoosh-ng/compare/v8.0.3...v8.0.4)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.0.4 [skip ci]

### Documentation

- update changelog and API docs [skip ci]

### Bug Fixes

- reject a set of non-docnums passed as filter or mask

### Other

- Merge pull request #672 from dorel14/dev


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.0.4)

## v8.0.3 (2026-12-26)
**Tag**: `v8.0.3`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- Keep ISO datetimes on serialized SQLite connections, refuse non-docnum filter collections ([`02755cb`](https://github.com/dorel14/whoosh-ng/commit/02755cb72df839a4f4cbbfe479bf01eda1d80c83))

- **data_sources**: Threads sharing a SQLite source with a statement deadline could freeze ([`ec41155`](https://github.com/dorel14/whoosh-ng/commit/ec411553f63402e7db3a2c2bd6a0b7cdb8aae710))

- **search**: An empty filter allows no document instead of being ignored ([`0b4db50`](https://github.com/dorel14/whoosh-ng/commit/0b4db50c9ddd556bc8d3f30ab93f776ca15d181a))

- **search**: Collapse was ignored with filter, mask or a time limit ([`ef68bf8`](https://github.com/dorel14/whoosh-ng/commit/ef68bf89cca1fd1bc91d27d22554baf93c32dcad))

### Documentation

- Auto-update llms context files [skip ci] ([`7ef1d7b`](https://github.com/dorel14/whoosh-ng/commit/7ef1d7b29ef751026dee52b568a29525890795b4))

- Update changelog and API docs [skip ci] ([`8209027`](https://github.com/dorel14/whoosh-ng/commit/820902778a3f22d8b02a8b87c79dae2ae400c03c))

---

**Detailed Changes**: [v8.0.2...v8.0.3](https://github.com/dorel14/whoosh-ng/compare/v8.0.2...v8.0.3)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.0.3 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]

### Bug Fixes

- an empty filter allows no document instead of being ignored
- collapse was ignored with filter, mask or a time limit
- threads sharing a SQLite source with a statement deadline could freeze
- keep ISO datetimes on serialized SQLite connections, refuse non-docnum filter collections

### CI/CD

- retry the sync of dev when it moves during the run

### Other

- Merge pull request #669 from dorel14/fix/anomalies
- Merge pull request #670 from dorel14/dev


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.0.3)

## v8.0.2 (2026-12-26)
**Tag**: `v8.0.2`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **hybrid**: Pre-filter the vector leg so vector_k counts allowed documents ([`69f09ac`](https://github.com/dorel14/whoosh-ng/commit/69f09acf214c35a5a10067d84bedb43249f2874b))

### Build System

- **deps**: Require libembedding-ng 2.3 ([`25d305b`](https://github.com/dorel14/whoosh-ng/commit/25d305b2cf187ea0bcea4ff6d78ab739758d7e8e))

### Documentation

- Auto-update llms context files [skip ci] ([`ca41011`](https://github.com/dorel14/whoosh-ng/commit/ca41011a0a91e8b5fce0cfba3c927e1bdbfade46))

- Auto-update llms context files [skip ci] ([`29b6af7`](https://github.com/dorel14/whoosh-ng/commit/29b6af7787e2d2b138bafa6c2c368b233db548cd))

- Update changelog and API docs [skip ci] ([`062cff0`](https://github.com/dorel14/whoosh-ng/commit/062cff0de2a8504f3fbd6d50c1aa5cb27b256d54))

- **reranking**: Compare the two multilingual rerankers for small CPUs ([`ea364de`](https://github.com/dorel14/whoosh-ng/commit/ea364deda755d4993bd73d36bdeb0ad6fc20b631))

### Performance Improvements

- **hybrid**: Stop widening once every allowed document is found ([`1147b7e`](https://github.com/dorel14/whoosh-ng/commit/1147b7ef989720ae916be55322fd493b3b0ed2ee))

---

**Detailed Changes**: [v8.0.1...v8.0.2](https://github.com/dorel14/whoosh-ng/compare/v8.0.1...v8.0.2)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.0.2 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- compare the two multilingual rerankers for small CPUs
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Build System

- require libembedding-ng 2.3

### Other

- Merge pull request #664 from dorel14/docs/horizon-reranker
- Merge pull request #666 from dorel14/fix/hybrid-prefilter-vector
- Merge pull request #667 from dorel14/dev

### Bug Fixes

- pre-filter the vector leg so vector_k counts allowed documents

### Performance Improvements

- stop widening once every allowed document is found

### Tests

- cover a provider refusing a larger k with a mask


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.0.2)

## v8.0.1 (2026-12-26)
**Tag**: `v8.0.1`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **hybrid**: Reject a vector_searcher built on another reader or column ([`1d679fd`](https://github.com/dorel14/whoosh-ng/commit/1d679fd6cc8617a0fcad7a2644f7f0eab55dd1a2))

- **lang**: Complete the French stop word list, keep "été" ([`d56fffb`](https://github.com/dorel14/whoosh-ng/commit/d56fffb3258f7fa2140d3764c8fdec9045fed174))

- **vector**: Give documents without a vector a zero-vector slot ([`b01f192`](https://github.com/dorel14/whoosh-ng/commit/b01f1923e2b405dc3f9babd5779dbd260045eba0))

### Documentation

- Auto-update llms context files [skip ci] ([`a162768`](https://github.com/dorel14/whoosh-ng/commit/a162768e90ef7984a05d92045fbd89fc9d3146d1))

- Auto-update llms context files [skip ci] ([`4651f6e`](https://github.com/dorel14/whoosh-ng/commit/4651f6ed2787ce431bc683b2dc3274a23a462e61))

- Update changelog and API docs [skip ci] ([`90d400d`](https://github.com/dorel14/whoosh-ng/commit/90d400d18d9cfdd623e925a37d1bc3df6b276e76))

- **vector**: Documents without a vector, reuse of the vector matrix ([`384a583`](https://github.com/dorel14/whoosh-ng/commit/384a583d6df9796622dd0a55b80c48c163230949))

### Performance Improvements

- **hybrid**: Look up ids on demand and accept a prebuilt VectorSearcher ([`b869c2f`](https://github.com/dorel14/whoosh-ng/commit/b869c2f73667b7ae59611b8529f01e716ac11a55))

- **reranking**: Require libembedding-ng 2.2, expose threads and backend ([`6353e97`](https://github.com/dorel14/whoosh-ng/commit/6353e97a45ade5e89683acfdced0c22cdd958d66))

---

**Detailed Changes**: [v8.0.0...v8.0.1](https://github.com/dorel14/whoosh-ng/compare/v8.0.0...v8.0.1)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- v8.0.1 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- documents without a vector, reuse of the vector matrix
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Build System

- require whoosh-ng>=8.0.0 for the 0.1.0 release

### Other

- Merge pull request #656 from dorel14/chore/studio-0.1.0
- Merge pull request #660 from dorel14/fix/issues-657-659
- Merge pull request #663 from dorel14/fix/fr-stopwords
- Merge pull request #661 from dorel14/dev

### Bug Fixes

- give documents without a vector a zero-vector slot
- reject a vector_searcher built on another reader or column
- complete the French stop word list, keep "été"

### Performance Improvements

- look up ids on demand and accept a prebuilt VectorSearcher
- require libembedding-ng 2.2, expose threads and backend

### Tests

- check HybridSearcher init reads no stored fields

### Code Refactoring

- expose VectorSearcher.reader and fieldname for the hybrid check


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.0.1)

## v8.0.0 (2026-12-24)
**Tag**: `v8.0.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- Address review of the query page PR ([`a0d0791`](https://github.com/dorel14/whoosh-ng/commit/a0d079137ed1904d7c9fc5656913f985c2f6fcab))

- **application**: Open() keeps the current index when reopening fails ([`1973045`](https://github.com/dorel14/whoosh-ng/commit/19730455d5a63307a434b3bad3dd67dc15f51a1f))

- **docs**: Make the site build pass MDX compilation ([`75c82ed`](https://github.com/dorel14/whoosh-ng/commit/75c82edb51854f137e80d131d447dca060df518d))

- **hybrid**: Apply filter and mask to the vector leg ([`31836f2`](https://github.com/dorel14/whoosh-ng/commit/31836f2d96118bf4d56c492791f874afd24cd9cd))

- **hybrid**: Clear TypeError for unsupported filter/mask values ([`ed5e5cb`](https://github.com/dorel14/whoosh-ng/commit/ed5e5cb9bd1da630739bf3095899fca152cfdacc))

- **hybrid**: Reject str and bytes as filter/mask docnum collections ([`dc6c707`](https://github.com/dorel14/whoosh-ng/commit/dc6c707ac8f11509d4ab369cadd9b305dd1359e9))

- **indexing**: Import numpy lazily so indexing and enrichment load without the vector extra ([`cb8d215`](https://github.com/dorel14/whoosh-ng/commit/cb8d215335599517542fc24595a2044c4314572e))

- **studio**: Expand the score tree with expand() instead of an unsupported prop ([`51d1bc7`](https://github.com/dorel14/whoosh-ng/commit/51d1bc79e0f042bedbe90c3aa0e738818c800cb0))

- **studio**: Review fixes for operations and query pages ([`8e1ce5c`](https://github.com/dorel14/whoosh-ng/commit/8e1ce5cab3e109c9abe252aa4ef5ace07e734d39))

- **studio**: Search every indexed text field when none is picked ([`6a4fe43`](https://github.com/dorel14/whoosh-ng/commit/6a4fe43d12ed7aac1d3d4be9d97e71220c815c64))

- **studio**: Use Hit.fields(), cap hybrid offset, reject vector sort ([`b631e25`](https://github.com/dorel14/whoosh-ng/commit/b631e2573c53cdd9aa1c5e790234b7697e5d2797))

- **sync**: Fail an incremental run when the source has no incremental_field ([`6f27101`](https://github.com/dorel14/whoosh-ng/commit/6f27101788ae9ab428fdc80bbd9a8f1f42436453))

- **sync**: Fail incremental check when incremental_field is missing ([`d2b2dca`](https://github.com/dorel14/whoosh-ng/commit/d2b2dca91c87071cf6a48b6e9a3be3c8856107b1))

- **vector**: NumpyProvider.add replaces a known id; remove accepts a generator ([`d3d77b3`](https://github.com/dorel14/whoosh-ng/commit/d3d77b313379b8debd54a2d8062a9ded5286346b))

### Documentation

- Add the 8.0 upgrade notes to the migration guide (EN, FR) ([`a4474c4`](https://github.com/dorel14/whoosh-ng/commit/a4474c432cd87330d760b9e924838b120b038de1))

- Auto-update llms context files [skip ci] ([`9af7162`](https://github.com/dorel14/whoosh-ng/commit/9af71625fa23e222b7cdbf0a9ca018edab388795))

- Auto-update llms context files [skip ci] ([`f9dc25a`](https://github.com/dorel14/whoosh-ng/commit/f9dc25aa2558136420587cd9fa81616077e083e4))

- Auto-update llms context files [skip ci] ([`c17a3b1`](https://github.com/dorel14/whoosh-ng/commit/c17a3b1b23b5cb4ec66b1f7592ecd08541e48c30))

- Auto-update llms context files [skip ci] ([`082ee4e`](https://github.com/dorel14/whoosh-ng/commit/082ee4e5cf396b5def768593bec803b750c2ed45))

- Auto-update llms context files [skip ci] ([`a7b0336`](https://github.com/dorel14/whoosh-ng/commit/a7b03363d2729a9556f6736c2c53dfb5f9666c9b))

- Auto-update llms context files [skip ci] ([`a595218`](https://github.com/dorel14/whoosh-ng/commit/a5952183782481c283dc591602c5248c1327b1d2))

- Auto-update llms context files [skip ci] ([`be25475`](https://github.com/dorel14/whoosh-ng/commit/be254753ffa9a08d4bcf3ddd929862baff675ca1))

- Auto-update llms context files [skip ci] ([`b0a9006`](https://github.com/dorel14/whoosh-ng/commit/b0a900669cb46358d256c89bdf49ff8817cda557))

- Auto-update llms context files [skip ci] ([`fc8d98e`](https://github.com/dorel14/whoosh-ng/commit/fc8d98e85697ebd46aa5faa7dd28e82913f81e79))

- Auto-update llms context files [skip ci] ([`fe267b5`](https://github.com/dorel14/whoosh-ng/commit/fe267b53a1a3e4914dc563ad3ab55535198b9c4a))

- Auto-update llms context files [skip ci] ([`36b95e2`](https://github.com/dorel14/whoosh-ng/commit/36b95e2c564a2b7c8543db5fba4b9472101cd09f))

- Auto-update llms context files [skip ci] ([`cecc5af`](https://github.com/dorel14/whoosh-ng/commit/cecc5af5cce708b27a5af0961a26450554786065))

- Auto-update llms context files [skip ci] ([`6b49870`](https://github.com/dorel14/whoosh-ng/commit/6b498707a55f291a32cc6057fb570abd4a4954d7))

- Auto-update llms context files [skip ci] ([`bda35bc`](https://github.com/dorel14/whoosh-ng/commit/bda35bc6948b6aae343f79e6f2b56a292a857ebb))

- Document Studio query facets, matched fields and vector-leg filters ([`4c2391d`](https://github.com/dorel14/whoosh-ng/commit/4c2391dcfbd74ff27e5fb7736431619b6a1027c0))

- Introduce Search Studio in the README ([`2cba232`](https://github.com/dorel14/whoosh-ng/commit/2cba232935646a30500b5ca02ac3cd3f184824f1))

- Opt in to free SQL queries in the config samples ([`ea34de2`](https://github.com/dorel14/whoosh-ng/commit/ea34de2810820430902f8788c3dc536735f5f9ea))

- Update changelog and API docs [skip ci] ([`acbc73d`](https://github.com/dorel14/whoosh-ng/commit/acbc73dce4203dce61abee2613de8a375e125eb0))

- What's new in 8.0.0 in the README ([`5cdb376`](https://github.com/dorel14/whoosh-ng/commit/5cdb376c39eb5015df3ce8a497af094153d96f29))

- **plugins**: Module docstring says only whoosh_ng.plugins is scanned ([`adf769e`](https://github.com/dorel14/whoosh-ng/commit/adf769eeaee58780ab6c0316eb1684ca420fdebb))

- **studio**: Hit detail and strategy comparison (STD-4) ([`bc791ea`](https://github.com/dorel14/whoosh-ng/commit/bc791ea916db46a03892f0bf8ddfbb65097951f3))

- **studio**: Keep table rows on one line ([`2bc5b70`](https://github.com/dorel14/whoosh-ng/commit/2bc5b7077e34018865ca0cae42f6f9a177351344))

- **studio**: Operations page (STD-5) ([`4b0727d`](https://github.com/dorel14/whoosh-ng/commit/4b0727de141a909c6d0fd79c40ec557912bc0041))

### Features

- **application**: SearchApplication.open() for an index built earlier ([`2417938`](https://github.com/dorel14/whoosh-ng/commit/2417938eb219f430a802a7b96f48bc7c7c9b6a77))

- **data-sources**: Require allow_free_query=True for free SQL queries ([`d0c03b8`](https://github.com/dorel14/whoosh-ng/commit/d0c03b87efdef65962c41a324b9e90074577acb5))

- **hybrid**: Per-stage channel scores in HybridResult (STD-4) ([`dd0f99b`](https://github.com/dorel14/whoosh-ng/commit/dd0f99b6549698289d20381cc93a05c0fff89844))

- **introspection**: Describe schema, index statistics and paged browsing ([`66c91ca`](https://github.com/dorel14/whoosh-ng/commit/66c91cae110e615938d960a6e8a4645f4a422da0))

- **search**: Query limits, vector-only search, hybrid paging, HTTP sort (STD-3) ([`e57ba7c`](https://github.com/dorel14/whoosh-ng/commit/e57ba7cabde993bfe835a964cd89bf76379595a4))

- **studio**: Compute frequent terms on demand on the index page ([`eaf5c9e`](https://github.com/dorel14/whoosh-ng/commit/eaf5c9ea60f7ca4e36c2218c4574b1fa3298b3bb))

- **studio**: Datasets section and header navigation (STD-2) ([`4611e15`](https://github.com/dorel14/whoosh-ng/commit/4611e15eca2dab5eeb11fde6f46594d75542f7aa))

- **studio**: Disjunctive facet counts ([`53dc063`](https://github.com/dorel14/whoosh-ng/commit/53dc0638e8446cd43c4d85b6ddc38f1324d45a3e))

- **studio**: Hit detail, explanation and strategy comparison (STD-4) ([`b438a04`](https://github.com/dorel14/whoosh-ng/commit/b438a04331bff4ae0f53ad292d6e67702cbd759b))

- **studio**: Index explorer with schema, statistics and documents tabs (STD-2) ([`73d370d`](https://github.com/dorel14/whoosh-ng/commit/73d370d804e4fbd9cf6ac28f2daff4a1b76b6184))

- **studio**: Matched fields, facet filters and plain-French explanations on the query page ([`d393c02`](https://github.com/dorel14/whoosh-ng/commit/d393c02c9576b8cc2bd944bf5b1f0a4ebf4e4b84))

- **studio**: Operations page for sync, enrichment queues and backups (STD-5) ([`e3cbbd0`](https://github.com/dorel14/whoosh-ng/commit/e3cbbd0d183dec9beb429f9d5d78e1b074d24634))

- **studio**: Query Studio page, lexical, vector and hybrid (STD-3) ([`22a62fd`](https://github.com/dorel14/whoosh-ng/commit/22a62fd97b93638f2d9c45ff328543e4055550af))

- **studio**: Scrolling facet lists and an expandable score tree ([`44b7408`](https://github.com/dorel14/whoosh-ng/commit/44b74088b147cbf65d6567bbec110e1224cf027a))

- **studio**: Search Studio foundation package (STD-1) ([`7e234c1`](https://github.com/dorel14/whoosh-ng/commit/7e234c1bd991f2ed49d5d5ab98b54fe1b10c5dde))

- **studio**: Show matched terms for hybrid hits ([`4f2c3ec`](https://github.com/dorel14/whoosh-ng/commit/4f2c3ec335d0ca1a2561e71ec3434b654880685a))

### Performance Improvements

- **sorting**: Cache overlapping facet value lists per segment ([`8e014ba`](https://github.com/dorel14/whoosh-ng/commit/8e014baaada5c880bb48a153e0de0e01eccee655))

### Refactoring

- Remove CacheMiddleware and SynonymMiddleware ([`c7a9a4b`](https://github.com/dorel14/whoosh-ng/commit/c7a9a4b154d78855ae96c4ab462d9f4e2d1f4de9))

- Remove the deprecated whoosh.utils shim package ([`8588542`](https://github.com/dorel14/whoosh-ng/commit/85885428bf362d67f407f49f247f88a1c3bc25d3))

- Scan only the whoosh_ng.plugins entry-point group ([`e7914f3`](https://github.com/dorel14/whoosh-ng/commit/e7914f3230caff59a13fee1834b338cfb8cdde1f))

### Breaking Changes

- The legacy plugin entry-point groups (whoosh.plugins, whoosh.datasources, whoosh.vector.providers, whoosh.middlewares, whoosh.embeddings, whoosh.language, whoosh.apps) are no longer scanned and LEGACY_GROUPS was removed; declare plugins under the whoosh_ng.plugins group instead.

- **data-sources**: A free SQL query without allow_free_query=True now raises DataSourceSecurityError; pass allow_free_query=True (or set it in the source options) or use table mode.

---

**Detailed Changes**: [v7.3.0...v8.0.0](https://github.com/dorel14/whoosh-ng/compare/v7.3.0...v8.0.0)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- apply pre-commit fixes
- v8.0.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- hit detail and strategy comparison (STD-4)
- keep table rows on one line
- operations page (STD-5)
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- document Studio query facets, matched fields and vector-leg filters
- auto-update llms context files [skip ci]
- introduce Search Studio in the README
- auto-update llms context files [skip ci]
- add the 8.0 upgrade notes to the migration guide (EN, FR)
- opt in to free SQL queries in the config samples
- what's new in 8.0.0 in the README
- module docstring says only whoosh_ng.plugins is scanned
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Bug Fixes

- make the site build pass MDX compilation
- NumpyProvider.add replaces a known id; remove accepts a generator
- open() keeps the current index when reopening fails
- search every indexed text field when none is picked
- fail an incremental run when the source has no incremental_field
- import numpy lazily so indexing and enrichment load without the vector extra
- use Hit.fields(), cap hybrid offset, reject vector sort
- fail incremental check when incremental_field is missing
- review fixes for operations and query pages
- apply filter and mask to the vector leg
- address review of the query page PR
- clear TypeError for unsupported filter/mask values
- expand the score tree with expand() instead of an unsupported prop
- reject str and bytes as filter/mask docnum collections

### Features

- Search Studio foundation package (STD-1)
- describe schema, index statistics and paged browsing
- index explorer with schema, statistics and documents tabs (STD-2)
- SearchApplication.open() for an index built earlier
- datasets section and header navigation (STD-2)
- query limits, vector-only search, hybrid paging, HTTP sort (STD-3)
- Query Studio page, lexical, vector and hybrid (STD-3)
- per-stage channel scores in HybridResult (STD-4)
- hit detail, explanation and strategy comparison (STD-4)
- operations page for sync, enrichment queues and backups (STD-5)
- matched fields, facet filters and plain-French explanations on the query page
- scrolling facet lists and an expandable score tree
- disjunctive facet counts
- show matched terms for hybrid hits
- compute frequent terms on demand on the index page

### Other

- Merge pull request #631 from dorel14/fix/docs-mdx-build
- Merge remote-tracking branch 'origin/feat/std2-introspection' into feat/std2-studio-pages
- Merge remote-tracking branch 'origin/feat/app-open' into feat/std3-query-page
- Merge remote-tracking branch 'origin/feat/std3-query-api' into feat/std3-query-page
- Merge pull request #635 from dorel14/feat/app-open
- Merge branch 'feat/std4-channel-scores' into feat/std4-results-explorer
- Merge remote-tracking branch 'origin/dev' into feat/std3-query-page
- Merge 1c6b6c7c311c05725634d669a78260be28e14ea3 into 6b498707a55f291a32cc6057fb570abd4a4954d7
- Merge remote-tracking branch 'origin/dev' into feat/std5-operations
- Merge pull request #632 from dorel14/feat/std1-studio-foundation
- Merge remote-tracking branch 'origin/dev' into feat/std2-introspection
- Merge pull request #633 from dorel14/feat/std2-introspection
- Merge remote-tracking branch 'origin/dev' into feat/std2-studio-pages
- Merge pull request #634 from dorel14/feat/std2-studio-pages
- Merge pull request #636 from dorel14/feat/std2-datasets-page
- Merge pull request #637 from dorel14/feat/std3-query-api
- Merge remote-tracking branch 'origin/dev' into feat/std3-query-page
- Merge remote-tracking branch 'origin/feat/std3-query-page' into feat/std3-query-page
- Merge remote-tracking branch 'origin/dev' into feat/std3-query-page
- Merge pull request #638 from dorel14/feat/std3-query-page
- Merge remote-tracking branch 'origin/dev' into feat/std4-channel-scores
- Merge pull request #639 from dorel14/feat/std4-channel-scores
- Merge pull request #640 from dorel14/feat/std4-results-explorer
- Merge pull request #642 from dorel14/feat/std5-operations
- Merge pull request #641 from dorel14/fix/sync-incremental-field
- Merge remote-tracking branch 'origin/dev' into feat/studio-query-results
- Merge pull request #646 from dorel14/feat/studio-query-results
- Merge pull request #647 from dorel14/perf/facet-segment-cache
- Merge pull request #648 from dorel14/feat/studio-disjunctive-facets
- Merge origin/dev
- Merge remote-tracking branch 'origin/feat/studio-hybrid-matched' into feat/studio-top-terms-on-demand
- Merge pull request #649 from dorel14/feat/studio-hybrid-matched
- Merge pull request #650 from dorel14/feat/studio-top-terms-on-demand
- Merge origin/dev
- feat(data-sources)!: require allow_free_query=True for free SQL queries
- refactor!: remove the deprecated whoosh.utils shim package
- refactor!: remove CacheMiddleware and SynonymMiddleware
- refactor!: scan only the whoosh_ng.plugins entry-point group
- Merge origin/dev
- Merge pull request #651 from dorel14/ci/studio-release
- Merge pull request #652 from dorel14/chore/remove-8-0-deprecations
- Merge pull request #653 from dorel14/dev

### Tests

- hit detail, explanation and comparison page (STD-4)
- operations page and backend (STD-5)
- build the sync backend from the saved dataset store
- cover facets, filters, matched terms and summaries of the query page

### Code Refactoring

- check Iterable instead of catching TypeError in _docnums

### Performance Improvements

- cache overlapping facet value lists per segment

### CI/CD

- publish whoosh-ng-studio to PyPI on studio-v* tags
- publish with PyPI trusted publishing; Studio starts at 0.1.0


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v8.0.0)

## v7.3.0 (2026-12-23)
**Tag**: `v7.3.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- MultiTerm boost, RamStorage run files, soundex, write_tagint ([`6bfce77`](https://github.com/dorel14/whoosh-ng/commit/6bfce77067b36971728ea0f3013c0691b943adcb))

- **codec**: Keep sortable column values across BufferedWriter sessions ([`df1f295`](https://github.com/dorel14/whoosh-ng/commit/df1f29553b203fa2e7d3a225dc543a26a1bafeba))

- **collectors**: Use the timer path for TimeLimitCollector in worker threads ([`6d16736`](https://github.com/dorel14/whoosh-ng/commit/6d16736d753d269b874f024c6a31f86613868d2d))

- **enrichment**: Fail every task of a failed per-document embed call ([`9ace4b3`](https://github.com/dorel14/whoosh-ng/commit/9ace4b3e6fc70a91c2910697b262a1616c30c18e))

- **enrichment**: Keep one document's complete() error out of the batch ([`8b0719c`](https://github.com/dorel14/whoosh-ng/commit/8b0719ca56e9d001812db5f1e1306b8c8204788f))

- **enrichment**: Skip deleted documents in the reprocess query ([`a4ce798`](https://github.com/dorel14/whoosh-ng/commit/a4ce7989b8cf2eb8d4a73dd23d7b64cc8ec0f8f6))

- **enrichment**: Skip the dense dimension check on sparse vectors ([`a8e6899`](https://github.com/dorel14/whoosh-ng/commit/a8e68997a5661dcfca5a6f4a645a16ffc7dfe667))

- **enrichment**: Validate profile models and index the reprocess query ([`84995b9`](https://github.com/dorel14/whoosh-ng/commit/84995b92b2f66ee40a41f55a2c45ecf90b9d412b))

- **highlight**: PinpointFragmenter token reuse, strict_phrase with mixed case ([`e7c36a2`](https://github.com/dorel14/whoosh-ng/commit/e7c36a26c70556cf93c307927bd337c73a0d77b9))

- **integrations**: Declare an empty __all__ in the integrations package ([`e5743cf`](https://github.com/dorel14/whoosh-ng/commit/e5743cf79712282d5051d0b12341082ee67c5a1b))

- **matching**: Keep the score of CoordMatcher with a single term ([`1ed0f6a`](https://github.com/dorel14/whoosh-ng/commit/1ed0f6a0f652d2d219113e9187add9ae636d5dcb))

- **qparser**: Quoted atomic values, [abc]*, TO in words, ISO dates ([`f4a9c9c`](https://github.com/dorel14/whoosh-ng/commit/f4a9c9cd8e05a9c808f22a664bdfc18a8a7ac446))

- **query**: Skip orphan children in NestedParent ([`bae03e9`](https://github.com/dorel14/whoosh-ng/commit/bae03e93ec01cf027313322ecaca4bf0cf6a562d))

- **searching**: No spelling correction on numeric fields, field_terms skips shifted terms ([`c8c53d4`](https://github.com/dorel14/whoosh-ng/commit/c8c53d44448d957e5331ae06d3730eeb3db2dc56))

- **searching**: Satisfy lint on correct_query field lookup ([`a56db39`](https://github.com/dorel14/whoosh-ng/commit/a56db3968c3efb39bbf1ce51a11e973dc85fcc90))

- **spans**: SpanNot IndexError, Span ne, add Hit.get ([`fdbbcd5`](https://github.com/dorel14/whoosh-ng/commit/fdbbcd567d664fd2c2d5c59c66f75affd49051dd))

- **spelling**: Fix MultiCorrector tuple order and ListCorrector first word ([`daf6e17`](https://github.com/dorel14/whoosh-ng/commit/daf6e17bda2ff89821bbda4a95508828dfb0ab70))

### Build System

- **deps**: Require taskiq-flow 2 for the enrichment-flow extra ([`777438d`](https://github.com/dorel14/whoosh-ng/commit/777438db1cd9daf20ab43ad4bb55cbfe372301fd))

### Documentation

- Auto-update llms context files [skip ci] ([`9858728`](https://github.com/dorel14/whoosh-ng/commit/98587287ec00dd05617407240719325e116a1bf6))

- Auto-update llms context files [skip ci] ([`5678d79`](https://github.com/dorel14/whoosh-ng/commit/5678d79b4e5f8eacaa9819fba02cbf15bf9df4c7))

- Auto-update llms context files [skip ci] ([`ffa30cf`](https://github.com/dorel14/whoosh-ng/commit/ffa30cf442567a59e9dd832fb368e5f746abd3b8))

- Auto-update llms context files [skip ci] ([`664f385`](https://github.com/dorel14/whoosh-ng/commit/664f385aaa683d8647888a2ffecc2816b37d03e5))

- Auto-update llms context files [skip ci] ([`5c8f9b6`](https://github.com/dorel14/whoosh-ng/commit/5c8f9b641692e8e9ef6babe93a1593b5c8c562d2))

- Auto-update llms context files [skip ci] ([`632a5ed`](https://github.com/dorel14/whoosh-ng/commit/632a5ed196bb48d6719022ad0b3955fbfda692cf))

- Auto-update llms context files [skip ci] ([`fdb9291`](https://github.com/dorel14/whoosh-ng/commit/fdb92914cf3c64686aa552022a626da373cfe6c8))

- Update changelog and API docs [skip ci] ([`243f66f`](https://github.com/dorel14/whoosh-ng/commit/243f66f60bde08281c26438d1b65d404e1e0a795))

- **claude**: NiceGUI design-system rules and the macOS CI change ([`8d36d56`](https://github.com/dorel14/whoosh-ng/commit/8d36d56ab77ca4e10c75020409ae4e5f98e152e3))

- **claude**: Restore the Search Studio section; keep only the macOS CI line change ([`01b2f01`](https://github.com/dorel14/whoosh-ng/commit/01b2f01f10c2292b1e345102be04b51f899395d3))

### Features

- **enrichment**: Declarative per-source profiles and re-enrichment (ENR-6) ([`be9f3dc`](https://github.com/dorel14/whoosh-ng/commit/be9f3dc038dc479e89bcbe0fb7296e72aea25c0b))

- **enrichment**: Error categories, backoff, requeue and model reprocess ([`77b73ce`](https://github.com/dorel14/whoosh-ng/commit/77b73ce6b2b741448685811a938582df74d856b4))

- **enrichment**: Optional Taskiq dispatcher, worker task and taskiq-flow pipeline ([`2f46fe0`](https://github.com/dorel14/whoosh-ng/commit/2f46fe0b4d3228bf4a5a542c4651811eb9a153a7))

- **enrichment**: Queue status, pause/resume, metrics and HTTP routes (ENR-7) ([`2ddcc6d`](https://github.com/dorel14/whoosh-ng/commit/2ddcc6dff97b299e68a85df63210b5b9ac4bc152))

- **enrichment**: Sparse channel and dense/sparse taskiq-flow DAG (ENR-5) ([`72a8276`](https://github.com/dorel14/whoosh-ng/commit/72a82761bf02c68055c6839164cdedbd6f9e237b))

- **searching**: Per-index filter and mask in MultiIndexSearcher.search ([`018debc`](https://github.com/dorel14/whoosh-ng/commit/018debc89dcb1238befc76f36b29c9878e9f1a4f))

### Performance Improvements

- **enrichment**: Faster hash lookup in the post-commit reconciliation ([`021c4d2`](https://github.com/dorel14/whoosh-ng/commit/021c4d2950f70153a62d8809390a4a560927a62c))

- **enrichment**: One SQLite transaction per runner batch ([`e91cdb8`](https://github.com/dorel14/whoosh-ng/commit/e91cdb80d9d2aba3692fd8363227a5fa9ee20546))

---

**Detailed Changes**: [v7.2.0...v7.3.0](https://github.com/dorel14/whoosh-ng/compare/v7.2.0...v7.3.0)

### Commits

### Chores

- merge master into dev [skip ci]
- merge master into dev [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- v7.3.0 [skip ci]

### Bug Fixes

- keep docset in sync on remove and collapse key 0
- clear error for procs>1 on RamStorage, skip no-op optimize
- restore NUMERIC min/max on unpickle, readable parsed term
- lazy top-level submodules so import whoosh; whoosh.index works
- optimize still rewrites a single segment to change codec; deflake hub reuse test
- keep sortable column values across BufferedWriter sessions
- use the timer path for TimeLimitCollector in worker threads
- keep the score of CoordMatcher with a single term
- skip orphan children in NestedParent
- fix MultiCorrector tuple order and ListCorrector first word
- no spelling correction on numeric fields, field_terms skips shifted terms
- satisfy lint on correct_query field lookup
- SpanNot IndexError, Span ne, add Hit.get
- quoted atomic values, [abc]*, TO in words, ISO dates
- PinpointFragmenter token reuse, strict_phrase with mixed case
- MultiTerm boost, RamStorage run files, soundex, write_tagint
- declare an empty __all__ in the integrations package
- fail every task of a failed per-document embed call
- skip the dense dimension check on sparse vectors
- skip deleted documents in the reprocess query
- validate profile models and index the reprocess query
- keep one document's complete() error out of the batch

### Documentation

- fix Field Caches page, whoosh.filedb.fieldcache does not exist
- list the long-standing upstream Whoosh bugs fixed in whoosh-NG
- auto-update llms context files [skip ci]
- NiceGUI design-system rules and the macOS CI change
- restore the Search Studio section; keep only the macOS CI line change
- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### CI/CD

- drop macOS from the main CI so runner shortages no longer block releases
- cache benchmark data ZIPs and pip downloads
- stable benchmark data cache key; no repeated version heading in the docs changelog
- install the enrichment-flow extra so the Taskiq tests run

### Other

- Merge pull request #616 from dorel14/fix/upstream-issues
- Merge remote-tracking branch 'origin/dev' into docs/upstream-fixes
- Merge pull request #617 from dorel14/ci/macos-non-blocking
- Merge remote-tracking branch 'origin/dev' into docs/upstream-fixes
- Merge remote-tracking branch 'origin/dev' into fix/fork-bugs-1
- Merge fcc6e7276cb9d1f466a10bd7bad158e7d3f79498 into 36867d154e82ce8e9ac6c5eabcee4bea07fa21f3
- Merge pull request #618 from dorel14/docs/upstream-fixes
- Merge pull request #620 from dorel14/fix/fork-bugs-1
- Merge pull request #619 from dorel14/ci/benchmark-data-cache
- Merge pull request #621 from dorel14/fix/fork-bugs-2
- Merge remote-tracking branch 'origin/dev' into feat/multi-index-filter
- Merge pull request #622 from dorel14/feat/multi-index-filter
- Merge pull request #623 from dorel14/feat/enr3-taskiq
- Merge remote-tracking branch 'origin/dev' into feat/enr4-reliability
- Merge pull request #624 from dorel14/feat/enr4-reliability
- Merge a8e68997a5661dcfca5a6f4a645a16ffc7dfe667 into 5c8f9b641692e8e9ef6babe93a1593b5c8c562d2
- Merge pull request #625 from dorel14/feat/enr5-dense-sparse-dag
- Merge pull request #626 from dorel14/build/taskiq-flow-2
- Merge pull request #627 from dorel14/feat/enr6-profiles
- Merge remote-tracking branch 'origin/dev' into feat/enr7-status-api
- Merge pull request #628 from dorel14/feat/enr7-status-api
- Merge pull request #629 from dorel14/perf/enrichment-hash-lookup
- Merge pull request #630 from dorel14/dev

### Tests

- lint
- close the BufferedWriter in the sortable-columns regression test

### Features

- per-index filter and mask in MultiIndexSearcher.search
- optional Taskiq dispatcher, worker task and taskiq-flow pipeline
- error categories, backoff, requeue and model reprocess
- sparse channel and dense/sparse taskiq-flow DAG (ENR-5)
- declarative per-source profiles and re-enrichment (ENR-6)
- queue status, pause/resume, metrics and HTTP routes (ENR-7)

### Build System

- require taskiq-flow 2 for the enrichment-flow extra

### Performance Improvements

- faster hash lookup in the post-commit reconciliation
- one SQLite transaction per runner batch


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v7.3.0)

## v7.2.0 (2026-12-22)
**Tag**: `v7.2.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **api**: Report the package version in the OpenAPI schemas ([`17d5d9a`](https://github.com/dorel14/whoosh-ng/commit/17d5d9a71523cca36eb373bdeafb968b27955b7b))

- **api**: Run blocking index reads off the event loop ([`e1a2128`](https://github.com/dorel14/whoosh-ng/commit/e1a2128543ac1ce52e46d9594a0bcc07706b04e7))

- **api**: Serve mount() routes under the prefix once ([`9a28d2c`](https://github.com/dorel14/whoosh-ng/commit/9a28d2c5cad2eef9da53c17255e57f11f5b8a5c3))

- **appdata**: Reject boolean seeds and documents without an id ([`446a536`](https://github.com/dorel14/whoosh-ng/commit/446a5361b4c3fbcbba8c11ec2a81001252d8bca9))

- **appdata**: Time out stalled dataset downloads ([`14daa8f`](https://github.com/dorel14/whoosh-ng/commit/14daa8f11abb017b408ea53202260f1ace90bcf6))

- **apps**: Per-process cache temp file, accept float rating counts ([`1784ed0`](https://github.com/dorel14/whoosh-ng/commit/1784ed013636931247c382f0f640c8c1901fec6e))

- **apps**: Silence pyright on stoplist=None ([`a6b4a44`](https://github.com/dorel14/whoosh-ng/commit/a6b4a4420e1232b589a7cdcffcc3623b5a92a304))

- **apps**: Skip empty titles in suggestions and build them once under a lock ([`b316ec6`](https://github.com/dorel14/whoosh-ng/commit/b316ec6c793d7b3e87789b252bb1414137e02b4f))

- **backup**: Make application restore all-or-nothing across index and stores ([`9ed1383`](https://github.com/dorel14/whoosh-ng/commit/9ed1383a01ee5e3f92cc32a7548bfd02dd956d8d))

- **backup**: Never let index reopen mask a failed restore ([`cbd107c`](https://github.com/dorel14/whoosh-ng/commit/cbd107c3f6129498f795deeb057bdc8c6768b945))

- **backup**: Wrap config, target and hmac key errors in RestoreError/BackupError ([`a2088fd`](https://github.com/dorel14/whoosh-ng/commit/a2088fd6248bdd8256c439cde62a7232b4d785c9))

- **backup**: Wrap S3 delete errors and always clean the real-S3 test prefix ([`3b336c8`](https://github.com/dorel14/whoosh-ng/commit/3b336c875dd087aa43f2680b38f1e5b1d3ff2030))

- **bench**: Clean usage error for a non-integer document count ([`0eb55d6`](https://github.com/dorel14/whoosh-ng/commit/0eb55d63e761751666c32bf41d687513ddfce88e))

- **data_sources**: Resolve secret references in SQL connection strings and accept URL engines ([`e264291`](https://github.com/dorel14/whoosh-ng/commit/e264291788602c69a063fbf7249a533f40c3ebd5))

- **data_sources**: Substitute secrets in SQLite paths without percent-encoding ([`1995780`](https://github.com/dorel14/whoosh-ng/commit/1995780ab18c778b6eb5baa376d8b07e762aac60))

- **datasets**: Take the dataset lock in FileDatasetStore.delete ([`bba2cf5`](https://github.com/dorel14/whoosh-ng/commit/bba2cf5742774858fda9c1a367ca5afa00c7b9d5))

- **enrichment**: A failed vector delete is replayed by the next refresh ([`614389e`](https://github.com/dorel14/whoosh-ng/commit/614389ee7051f25e39a8fd55e7f4f54b3d55f7ce))

- **enrichment**: Discard missing docs, keep jobs on reconcile failure, per-kind orphan check ([`3f19ed8`](https://github.com/dorel14/whoosh-ng/commit/3f19ed816199547ae169b384e5ad0c9e1c557b3a))

- **enrichment**: Never fail a committed write on outbox errors; clear missing-id error ([`0efd220`](https://github.com/dorel14/whoosh-ng/commit/0efd2200f1948560d5492c75cd5830e8aec758d8))

- **enrichment**: Reconcile only the writer's own index; FR page in UTF-8 ([`2c84913`](https://github.com/dorel14/whoosh-ng/commit/2c8491317ab7f5aebe010f56b6c5324d48f9e5a9))

- **enrichment**: Refuse a vector delete older than the stored generation ([`9043b45`](https://github.com/dorel14/whoosh-ng/commit/9043b45ae900bb868e15cb35b6c1deb3c2444f7f))

- **enrichment**: Stale leased jobs end DISCARDED, not DONE ([`d28b6c5`](https://github.com/dorel14/whoosh-ng/commit/d28b6c507cb6e84b659742103abbee9cccdbc61f))

- **enrichment**: Vector watermark advances only past applied events ([`7b0de9a`](https://github.com/dorel14/whoosh-ng/commit/7b0de9a0b0f4651c94d2fb3bafedbf1c66379122))

- **indexing**: Merge small segments when BatchIndexWriter commits or closes ([`6b68621`](https://github.com/dorel14/whoosh-ng/commit/6b686213b78e79c2d8aab9eb5d6e02ff20c0c439))

- **sources**: Follow the driver paramstyle in SQLSource changes and count ([`adf21fc`](https://github.com/dorel14/whoosh-ng/commit/adf21fc4a3ceb979c772d2ece234f9689373a41e))

- **sources**: Stream async documents instead of loading them all ([`d12754f`](https://github.com/dorel14/whoosh-ng/commit/d12754fb409a8bedb876400048c9c16debb3d8ac))

### Documentation

- Auto-update llms context files [skip ci] ([`fbb01b4`](https://github.com/dorel14/whoosh-ng/commit/fbb01b4a516e56e97187b3730364763175d33443))

- Auto-update llms context files [skip ci] ([`f490a78`](https://github.com/dorel14/whoosh-ng/commit/f490a78d37c7577ea5988af46368056053f4967b))

- Auto-update llms context files [skip ci] ([`e9c8756`](https://github.com/dorel14/whoosh-ng/commit/e9c87561045551db8eb529f8e293d4c93f65846c))

- Auto-update llms context files [skip ci] ([`d4ae329`](https://github.com/dorel14/whoosh-ng/commit/d4ae32916f4dee55031317f23c69cf16ff75a95a))

- Auto-update llms context files [skip ci] ([`f0656c4`](https://github.com/dorel14/whoosh-ng/commit/f0656c49bc2f915432751f8cff79f820fc925c41))

- Auto-update llms context files [skip ci] ([`abc3b90`](https://github.com/dorel14/whoosh-ng/commit/abc3b90bf9543bba96b69119f1150de98af86b01))

- Auto-update llms context files [skip ci] ([`9069499`](https://github.com/dorel14/whoosh-ng/commit/9069499e5cfc23a0455f9541eaf3ee61a09dc636))

- Auto-update llms context files [skip ci] ([`73b62e5`](https://github.com/dorel14/whoosh-ng/commit/73b62e535d9f025494220b3cc2fa81171492a7fc))

- Auto-update llms context files [skip ci] ([`a15229c`](https://github.com/dorel14/whoosh-ng/commit/a15229cad709fd3a5b974898a764d1e0c33bcb7b))

- Auto-update llms context files [skip ci] ([`4ac79b6`](https://github.com/dorel14/whoosh-ng/commit/4ac79b61d4386c77316975a691666234314b962c))

- Auto-update llms context files [skip ci] ([`cdbf889`](https://github.com/dorel14/whoosh-ng/commit/cdbf88907bb5418966f970894e362ecbc5024a93))

- Auto-update llms context files [skip ci] ([`eeedc05`](https://github.com/dorel14/whoosh-ng/commit/eeedc0597872b3e520e1809f910134616e75cd1f))

- Auto-update llms context files [skip ci] ([`ac9287b`](https://github.com/dorel14/whoosh-ng/commit/ac9287b40a6df1d4d3c2a353fcf89b91e05dc1ee))

- Auto-update llms context files [skip ci] ([`cf27e26`](https://github.com/dorel14/whoosh-ng/commit/cf27e2600fa55878e746bbcb9cce7bd991379dcf))

- Auto-update llms context files [skip ci] ([`6e72885`](https://github.com/dorel14/whoosh-ng/commit/6e72885031a05257046c690d198c854dd0842835))

- Auto-update llms context files [skip ci] ([`9c787ac`](https://github.com/dorel14/whoosh-ng/commit/9c787ac50293bfd7d4208d2815362df4a3c4215f))

- Auto-update llms context files [skip ci] ([`87c5085`](https://github.com/dorel14/whoosh-ng/commit/87c50850a48a22168c42a4db28ed62caf02a4de3))

- Auto-update llms context files [skip ci] ([`79d8807`](https://github.com/dorel14/whoosh-ng/commit/79d88073a67c0152645f8206dacce6e3f3a42d8e))

- Auto-update llms context files [skip ci] ([`1f2ba44`](https://github.com/dorel14/whoosh-ng/commit/1f2ba440e720aab94dc47700ce073e641e16072d))

- Correct stale claims in backends, plugins, install and stability pages ([`864fb07`](https://github.com/dorel14/whoosh-ng/commit/864fb07cf0cc8ed44261f27ed1b9e0832aeb8fec))

- Cross-link overlapping middleware, plugin, autocomplete and data source pages ([`eda4828`](https://github.com/dorel14/whoosh-ng/commit/eda482845d5097f8c8014491f564fc0f1dacb874))

- English sidebar labels with French translations in current.json ([`e67c7c3`](https://github.com/dorel14/whoosh-ng/commit/e67c7c361ecf05a5c5817e445678a86f95cd25fa))

- Group the sidebar by topic and drop orphan pages ([`98268ed`](https://github.com/dorel14/whoosh-ng/commit/98268edbdbe7cfb3fc27990e10ddd38cfff25438))

- Update changelog and API docs [skip ci] ([`b184277`](https://github.com/dorel14/whoosh-ng/commit/b1842775f46e3ce9ad322ae362463be49c586b32))

- **api**: Say the auth dependency must take HTTPConnection ([`3a3aedb`](https://github.com/dorel14/whoosh-ng/commit/3a3aedb2229e02e3cf73223241875a5b1701e5e3))

- **backends**: Describe the real backends API ([`e2dde98`](https://github.com/dorel14/whoosh-ng/commit/e2dde98c59a17423a9dafd6da67ce475f3f96f10))

- **benchmarks**: Explain indexing peak memory and the limitmb knob ([`5123dd2`](https://github.com/dorel14/whoosh-ng/commit/5123dd25e3b829142c7a2be1f4d6fa2c73018dc4))

- **benchmarks**: Publish idle-machine results vs Whoosh 2.7 and backup timings ([`abca3aa`](https://github.com/dorel14/whoosh-ng/commit/abca3aa74ba973f7f8cd3b06237c2a6dcb831801))

- **enrichment**: Record the 32 % outbox cost as a provisional ENR-1 baseline ([`5db5d87`](https://github.com/dorel14/whoosh-ng/commit/5db5d877c89604c9bbd3369e057d1188d9d7d6b4))

- **plugins**: Align API reference and plugin example with the real plugin manager ([`e4ecd85`](https://github.com/dorel14/whoosh-ng/commit/e4ecd85dc2c27d655558f2bb6a8de71824ee1303))

### Features

- **appdata**: Dataset manifest format, checksum fetch and deterministic sampling (APPDATA-0) ([`a7d2e40`](https://github.com/dorel14/whoosh-ng/commit/a7d2e40f5eb8b926612ee28bb4fe7a8a60e12794))

- **apps**: Add Amazon Video Games and Shopify catalogue dataset manifests ([`e69f325`](https://github.com/dorel14/whoosh-ng/commit/e69f32519843c805c5cf5c853072cd62f9bd0c09))

- **apps**: DocumentationSearchApplication template with MDN manifest (APP-DOC) ([`e8a4327`](https://github.com/dorel14/whoosh-ng/commit/e8a4327e45bbf70b6d0674fffc02df280e8b09e1))

- **apps**: EcommerceSearchApplication template with WANDS manifest (APP-ECOM) ([`1445058`](https://github.com/dorel14/whoosh-ng/commit/1445058a572ca8e96fdad9911e284bb3e3bf42ea))

- **apps**: LogSearchApplication template with LogHub manifest (APP-LOG) ([`e143201`](https://github.com/dorel14/whoosh-ng/commit/e143201f19888ee6724b1b0651438abd8eea805d))

- **backup**: Back up and restore the whole application state ([`0aaca8b`](https://github.com/dorel14/whoosh-ng/commit/0aaca8b80ab2aea2fd00aa1c0f45cd1ebbbaa549))

- **backup**: CLI, authenticated admin routes and benchmark (BKP-5) ([`2a4ce22`](https://github.com/dorel14/whoosh-ng/commit/2a4ce221e69cc47c56911877f1c63ca4ab2536bf))

- **backup**: Incremental content-addressed backups and retention (BKP-3) ([`12c070a`](https://github.com/dorel14/whoosh-ng/commit/12c070ae02640a587e61e800d0b7fb15a4eeaa3e))

- **backup**: S3 backup destination (BKP-4) ([`b97b7ec`](https://github.com/dorel14/whoosh-ng/commit/b97b7ecf652ce6b3562a6604f5822a3dbf14113c))

- **enrichment**: Enriching batch writer with outbox and reconciliation (ENR-1b) ([`9b4b36d`](https://github.com/dorel14/whoosh-ng/commit/9b4b36d1944b539eff94ca25e3fbe036e756a3a3))

- **enrichment**: Job model, outbox and vector side stores (ENR-1a) ([`67a3c41`](https://github.com/dorel14/whoosh-ng/commit/67a3c41977e039885e12b6b32b0a011890fb7fcd))

- **enrichment**: Local runner and SearchApplication.refresh_vectors (ENR-2) ([`322d7db`](https://github.com/dorel14/whoosh-ng/commit/322d7db636dda7fb137ba78de0f737a424039de7))

### Performance Improvements

- **enrichment**: Bulk enqueue and bulk reconcile in the outbox writer ([`c9be607`](https://github.com/dorel14/whoosh-ng/commit/c9be6072620a97a4320d7d47f82616a3f75bf77c))

- **search**: Reuse searchers and one thread pool in SearchHub ([`585a4a6`](https://github.com/dorel14/whoosh-ng/commit/585a4a64dc2e4b7efa3320756209ba9b7791ce19))

---

**Detailed Changes**: [v7.1.0...v7.2.0](https://github.com/dorel14/whoosh-ng/compare/v7.1.0...v7.2.0)

### Commits

### Features

- SELECT-only validator, read-only sessions and timeouts (DSM-3a)
- native discovery and table mode (DSM-3b)
- add schema discovery engine and report
- add field mapping, Dataset model and JSON store
- add the synchronization manager (full, incremental, scheduled)
- consistent index snapshot, verified atomic restore
- back up and restore the whole application state
- incremental content-addressed backups and retention (BKP-3)
- S3 backup destination (BKP-4)
- CLI, authenticated admin routes and benchmark (BKP-5)
- job model, outbox and vector side stores (ENR-1a)
- enriching batch writer with outbox and reconciliation (ENR-1b)
- local runner and SearchApplication.refresh_vectors (ENR-2)
- dataset manifest format, checksum fetch and deterministic sampling (APPDATA-0)
- EcommerceSearchApplication template with WANDS manifest (APP-ECOM)
- DocumentationSearchApplication template with MDN manifest (APP-DOC)
- LogSearchApplication template with LogHub manifest (APP-LOG)
- add Amazon Video Games and Shopify catalogue dataset manifests

### Other

- Merge remote-tracking branch 'origin/dev' into feat/dsm-3a-sql-safety
- Merge remote-tracking branch 'origin/dev' into feat/dsm-3a-sql-safety
- Merge pull request #573 from dorel14/feat/dsm-3a-sql-safety
- Merge pull request #580 from dorel14/feat/dsm-3b-sql-source
- Merge remote branch
- Merge 2ef4d7bc460bbf01f0a9fd19f28fd84d3ed61e22 into 00cb68443687a82fcdbf9695ba88825e95f2cd83
- Merge pull request #581 from dorel14/feat/dsm-4-discovery
- Merge remote branch
- Merge a9adbca792285acfbdb0e45217ea5b53ced283b7 into bc34f20cbcd70093f31c89c0fc4fd0af5d982481
- Merge pull request #582 from dorel14/feat/dsm-5-dataset
- Merge remote branch
- Merge pull request #583 from dorel14/feat/dsm-7-sync
- Merge ea60f65b60828f5dd4951bb609e807f6337672d9 into 460f39bbc7b895b658d5d8ed675cb7b752a0bd63
- Merge pull request #587 from dorel14/docs/performance-claims
- Merge pull request #584 from dorel14/feat/bkp-1-snapshot
- bench: reproducible performance campaign vs Whoosh 2.7
- Merge remote branch
- Merge pull request #589 from dorel14/docs/fr-missing-pages
- bench: explicit result marker and isolated module loading in the smoke test
- Merge pull request #590 from dorel14/docs/section-order
- bench: import the result marker from the campaign script
- Merge pull request #592 from dorel14/ci/sync-dev-after-release
- Merge pull request #591 from dorel14/docs/stale-claims
- Merge pull request #588 from dorel14/bench/perf-campaign
- Merge pull request #593 from dorel14/docs/sidebar-outline
- Merge remote branch
- Merge pull request #594 from dorel14/docs/cross-links
- Merge origin/dev
- Merge 17d5d9a71523cca36eb373bdeafb968b27955b7b into 87c50850a48a22168c42a4db28ed62caf02a4de3
- Merge pull request #595 from dorel14/feat/bkp-2-app-backup
- Merge origin/dev
- Merge pull request #598 from dorel14/feat/bkp-3-incremental
- Merge origin/dev
- Merge pull request #599 from dorel14/feat/bkp-4-s3
- Merge origin/dev
- Merge pull request #600 from dorel14/feat/bkp-5-cli-admin
- Merge pull request #601 from dorel14/feat/enr-1a-core
- Merge origin/dev
- Merge pull request #602 from dorel14/feat/enr-1b-writer
- Merge origin/dev
- Merge pull request #603 from dorel14/feat/enr-2-runner
- Merge origin/dev
- Merge pull request #604 from dorel14/feat/appdata-0-manifest
- Merge abca3aa74ba973f7f8cd3b06237c2a6dcb831801 into a15229cad709fd3a5b974898a764d1e0c33bcb7b
- Merge pull request #605 from dorel14/docs/perf-results
- Merge origin/dev
- Merge pull request #606 from dorel14/perf/enrichment-writer
- Merge pull request #607 from dorel14/feat/app-ecom
- Merge pull request #608 from dorel14/feat/app-doc
- Merge pull request #610 from dorel14/perf/indexing-memory
- Merge pull request #611 from dorel14/feat/app-log-v2
- Merge pull request #612 from dorel14/docs/enrichment-baseline
- Merge remote-tracking branch 'origin/dev' into fix/audit-findings
- Merge remote-tracking branch 'origin/fix/audit-findings' into fix/audit-findings
- Merge pull request #597 from dorel14/fix/audit-findings
- style: fix import order and line length from review fixes
- Merge pull request #614 from dorel14/fix/kilo-release-review
- Merge pull request #615 from dorel14/feat/ecom-datasets
- Merge pull request #613 from dorel14/dev

### Bug Fixes

- fail closed on unparsable queries and tighten SQL safety (DSM-3a)
- release the pooled connection between keyset pages
- count non-string keys and hash scalars without repr
- per-role field options, save lock and fd cleanup
- count on the last op per id and tolerate corrupt sync files
- use full UUIDs for temp, staging and restore directories
- keep the original index on a failed rollback and wrap snapshot copy errors
- make application restore all-or-nothing across index and stores
- never let index reopen mask a failed restore
- serve mount() routes under the prefix once
- stream async documents instead of loading them all
- follow the driver paramstyle in SQLSource changes and count
- merge small segments when BatchIndexWriter commits or closes
- run blocking index reads off the event loop
- report the package version in the OpenAPI schemas
- wrap S3 delete errors and always clean the real-S3 test prefix
- clean usage error for a non-integer document count
- refuse a vector delete older than the stored generation
- reconcile only the writer's own index; FR page in UTF-8
- never fail a committed write on outbox errors; clear missing-id error
- stale leased jobs end DISCARDED, not DONE
- vector watermark advances only past applied events
- a failed vector delete is replayed by the next refresh
- time out stalled dataset downloads
- reject boolean seeds and documents without an id
- skip empty titles in suggestions and build them once under a lock
- silence pyright on stoplist=None
- discard missing docs, keep jobs on reconcile failure, per-kind orphan check
- wrap config, target and hmac key errors in RestoreError/BackupError
- take the dataset lock in FileDatasetStore.delete
- resolve secret references in SQL connection strings and accept URL engines
- substitute secrets in SQLite paths without percent-encoding
- per-process cache temp file, accept float rating counts

### Chores

- merge master into dev [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- apply pre-commit fixes
- merge master into dev (7.1.0 release commit)
- apply pre-commit fixes
- apply pre-commit fixes
- v7.2.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- correct outdated claims and broken examples
- auto-update llms context files [skip ci]
- document the double-failure outcome of restore
- auto-update llms context files [skip ci]
- add missing French pages for models and embedding examples
- make stemming-providers the single stemmer reference
- reorder sections of embeddings, linguistics, indexing and search-application pages
- correct stale claims in backends, plugins, install and stability pages
- align API reference and plugin example with the real plugin manager
- replace the nonexistent [modern] extra in install commands
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- group the sidebar by topic and drop orphan pages
- English sidebar labels with French translations in current.json
- auto-update llms context files [skip ci]
- cross-link overlapping middleware, plugin, autocomplete and data source pages
- auto-update llms context files [skip ci]
- say the auth dependency must take HTTPConnection
- describe the real backends API
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- publish idle-machine results vs Whoosh 2.7 and backup timings
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- explain indexing peak memory and the limitmb knob
- auto-update llms context files [skip ci]
- record the 32 % outbox cost as a provisional ENR-1 baseline
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### CI/CD

- also sync dev after the Semantic Release workflow

### Performance Improvements

- reuse searchers and one thread pool in SearchHub
- bulk enqueue and bulk reconcile in the outbox writer

### Tests

- full roundtrip, lock and retention in the opt-in real-S3 test
- flatten nested with in real-S3 test


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v7.2.0)

## v7.1.0 (2026-12-20)
**Tag**: `v7.1.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- Blank lines no longer yield empty documents. ([`38d51da`](https://github.com/dorel14/whoosh-ng/commit/38d51dab0330be9355983a3d0c30c6c088276173))

- **api**: Bound faceted searches by the timeout and harden aggregation input ([`2a60eb1`](https://github.com/dorel14/whoosh-ng/commit/2a60eb1be50330752cd4bb5bfebc32111681b57b))

- **api**: Reject non-object aggs and infinite histogram intervals ([`300c4de`](https://github.com/dorel14/whoosh-ng/commit/300c4defd601f948a15dbbcc1be34291eba54f92))

- **benchmark**: Guard empty SPLADE results and judgment-less queries; sync indexing costs ([`246a1d6`](https://github.com/dorel14/whoosh-ng/commit/246a1d6acaf3c210e6e8254be31c5e7ac06c6c81))

- **columns**: Keep every invalid sparse value a SparseVectorError ([`92ded9e`](https://github.com/dorel14/whoosh-ng/commit/92ded9ea3e897cf3b59913667a3c25f4fc6fd740))

- **config**: Address review findings on engine wiring ([`8bbdf7e`](https://github.com/dorel14/whoosh-ng/commit/8bbdf7e7d923cb3e7bba58ee813bf5128183d5b4))

- **config**: Apply the configured fields and dictionary stem overrides ([`7720cc3`](https://github.com/dorel14/whoosh-ng/commit/7720cc36a51aad5c7e5993786d49d454c8d1dcf5))

- **config**: Open SQL connection strings and mask config secrets ([`8f438bf`](https://github.com/dorel14/whoosh-ng/commit/8f438bfc11dbb4429770b60af1a6b2c599893ee3))

- **data_sources**: Allowlist SQL identifiers and mask secrets ([`46babce`](https://github.com/dorel14/whoosh-ng/commit/46babce879b347c6d5dd7c7fbca1fc87eb4a2076))

- **data_sources**: Close only the connections a SQLSource opened ([`e67a306`](https://github.com/dorel14/whoosh-ng/commit/e67a306452b29be7ab001b2b8b863f51e6ef39ab))

- **data_sources**: Name the right parameter and wrap factory import errors ([`565cebc`](https://github.com/dorel14/whoosh-ng/commit/565cebc3b351f32c88441b7ab412827c02ac0772))

- **evaluation**: Load_qrels now reads BEIR 3-column qrels files and skips ([`afb42ae`](https://github.com/dorel14/whoosh-ng/commit/afb42ae3f0c8c7f433fc5d8d32e2bd7afc3f0781))

- **evaluation**: Only skip a recognised BEIR header line in load_qrels ([`7927774`](https://github.com/dorel14/whoosh-ng/commit/79277748c87964fdcac0571f4204460c71f2494e))

- **facets**: Address review of faceted search ([`32accbe`](https://github.com/dorel14/whoosh-ng/commit/32accbe8bd13a82253858b441e07c9f094c048af))

- **facets**: JSON scores, QueryFacet errors and facet maptypes ([`3501c8d`](https://github.com/dorel14/whoosh-ng/commit/3501c8d1bfb2c0431b091961fde756cef9870cdf))

- **fastapi**: Stop timed-out hybrid searches and keep stale vector hits ([`c81d2f3`](https://github.com/dorel14/whoosh-ng/commit/c81d2f308041a46daeff08559cd8f62afb2d1819))

- **hybrid**: Give the reranker the query text, not the query syntax ([`e764394`](https://github.com/dorel14/whoosh-ng/commit/e76439485e1bf54f0089223c45557a1ad31c0152))

- **index**: Re-read the TOC when a concurrent commit deleted it ([`e8cf62b`](https://github.com/dorel14/whoosh-ng/commit/e8cf62b09d6f8346c792f37a146b9820b2350610))

- **query-expansion**: Harden LLMExpander prompt, parsing and timeouts ([`e27da11`](https://github.com/dorel14/whoosh-ng/commit/e27da11ac129b8795d85c7f1a8dc6cdaa5a97145))

- **query-expansion**: Keep the finalizer annotation valid on older pyright ([`b30f716`](https://github.com/dorel14/whoosh-ng/commit/b30f7168c4bda57fbdc342b027032dba230acf55))

- **query-expansion**: Let calls in flight finish when LLMExpander closes ([`bcb53db`](https://github.com/dorel14/whoosh-ng/commit/bcb53dbcb670df7b776fc950be65dc975193aeef))

- **query-expansion**: Shut down the LLMExpander worker pool ([`b6de94c`](https://github.com/dorel14/whoosh-ng/commit/b6de94c1ff4b4c9ce66a2c1dbfa8fef2b73ae5a7))

- **reranking**: Collision-free cache keys and tolerant cache reads ([`7769e88`](https://github.com/dorel14/whoosh-ng/commit/7769e88e2af7c2b8ab17ced71b4fd1ed9cbfbbc3))

- **reranking**: Narrow optional backend methods without callable() ([`62e7f17`](https://github.com/dorel14/whoosh-ng/commit/62e7f17e79c7ce2f09f7965c47afbc2180feb159))

- **reranking**: Silence pyright warning in CachingReranker ([`010383e`](https://github.com/dorel14/whoosh-ng/commit/010383eedc9b5d16e18ad4bf4e33c0857223ccc7))

- **reranking**: Type the cached values in CachingReranker ([`0dba94a`](https://github.com/dorel14/whoosh-ng/commit/0dba94a591c91a9080a8354a3bb96c846473ef61))

- **schema**: Compare more analyzer settings that change indexed terms ([`fd7d001`](https://github.com/dorel14/whoosh-ng/commit/fd7d001da714109b16882a4881c54b7fb2accc5e))

- **schema**: Detect analyzer-only changes when comparing schemas ([`6167378`](https://github.com/dorel14/whoosh-ng/commit/61673785eeb0fca2ecec6e01a77696b593990baf))

- **schema**: Infer float NUMERIC for columns with fractional values ([`af2f6ed`](https://github.com/dorel14/whoosh-ng/commit/af2f6ed75c272eb4b7382dcbbcf5a14a19a2388e))

- **schema**: Silence the numtype type warning on float NUMERIC fields ([`14d43a5`](https://github.com/dorel14/whoosh-ng/commit/14d43a5ac522e5ce6c7f17f1790ff336d6366755))

- **search**: Reject non-searchable and empty search fields ([`8680a1b`](https://github.com/dorel14/whoosh-ng/commit/8680a1bbbbc074bf08d6a08331e21783eefb2d6e))

- **search**: Render a reranked document cut by the limit ([`1fe758b`](https://github.com/dorel14/whoosh-ng/commit/1fe758b41e4a6ea1004a2d2505fc3ce303b1d6db))

- **studio**: Escape-safe aria labels, combobox ARIA and keyboard fixes ([`809cdf5`](https://github.com/dorel14/whoosh-ng/commit/809cdf5eae0b97c63ef5d6aa394d1248d19271c6))

- **vector**: Refuse an unknown dtype when unpickling a VectorColumn ([`4067708`](https://github.com/dorel14/whoosh-ng/commit/4067708c9db19ced425630345a241fabf340937a))

- **vector**: Reopen indexes with a VECTOR field under the safe unpickler ([`20df4a7`](https://github.com/dorel14/whoosh-ng/commit/20df4a783ea584d4d1b3e9d7a79a382b029f3fa8))

- **views**: Drop old segments on rebuild and serialise application builds ([`54de495`](https://github.com/dorel14/whoosh-ng/commit/54de4954341dc764519c2ddb0c4b4d726e593a91))

- **views**: Replace the index content on a full build or reindex ([`d3c3851`](https://github.com/dorel14/whoosh-ng/commit/d3c3851821ec4ce38d06b9929a9b432c9ac4b5b8))

### Documentation

- Add the async SQLAlchemy source page (EN and FR) ([`4827dda`](https://github.com/dorel14/whoosh-ng/commit/4827ddaaf2f46bd6989e2855843025065ccd6d83))

- Auto-update llms context files [skip ci] ([`1a56652`](https://github.com/dorel14/whoosh-ng/commit/1a566520ba5ade36e3f782231c444cca879ab2cc))

- Auto-update llms context files [skip ci] ([`077343a`](https://github.com/dorel14/whoosh-ng/commit/077343a0b6969a78251965ed02ff07718d9ac026))

- Auto-update llms context files [skip ci] ([`b800b02`](https://github.com/dorel14/whoosh-ng/commit/b800b02e8f237d063af78db3a9b537831a5405e8))

- Auto-update llms context files [skip ci] ([`ff327c4`](https://github.com/dorel14/whoosh-ng/commit/ff327c4b150d47c66643abd1c63a702dd8c7d299))

- Auto-update llms context files [skip ci] ([`a16cf2d`](https://github.com/dorel14/whoosh-ng/commit/a16cf2d01429ad1e7e6617c6b4a5b5343d8c2492))

- Auto-update llms context files [skip ci] ([`a1fb9e4`](https://github.com/dorel14/whoosh-ng/commit/a1fb9e491aee2ff2817e60c2d1452a2f830a4898))

- Auto-update llms context files [skip ci] ([`48406c5`](https://github.com/dorel14/whoosh-ng/commit/48406c5eae45e509a251e79c3abead5e86038326))

- Auto-update llms context files [skip ci] ([`6aedc6f`](https://github.com/dorel14/whoosh-ng/commit/6aedc6f332c9d7a91011504ff70fe8fa6f171b80))

- Auto-update llms context files [skip ci] ([`0d44823`](https://github.com/dorel14/whoosh-ng/commit/0d448234a57eacd10d4355075bb1e2bdd4611e3f))

- Auto-update llms context files [skip ci] ([`e648d0d`](https://github.com/dorel14/whoosh-ng/commit/e648d0dff3732eee2eb923c32fd5181ef9c98b4e))

- Auto-update llms context files [skip ci] ([`9fa07b1`](https://github.com/dorel14/whoosh-ng/commit/9fa07b1b51936f792e3c1183f44789c69cb57e98))

- Auto-update llms context files [skip ci] ([`19fedff`](https://github.com/dorel14/whoosh-ng/commit/19fedff2da2eb2e7f7a628b0ae7ce7e79e6bf7a5))

- Auto-update llms context files [skip ci] ([`211ad06`](https://github.com/dorel14/whoosh-ng/commit/211ad06d093119de4f7b2c2e7de7c6123e9fd3a9))

- Auto-update llms context files [skip ci] ([`e3875d1`](https://github.com/dorel14/whoosh-ng/commit/e3875d1c3cc0ffd4c0239ad13b718db23c768540))

- Auto-update llms context files [skip ci] ([`286fe57`](https://github.com/dorel14/whoosh-ng/commit/286fe5769d1472ce0863d2a0aa88cd7b1b12a4ed))

- Auto-update llms context files [skip ci] ([`1ea706a`](https://github.com/dorel14/whoosh-ng/commit/1ea706a971cc0ab060262e67f19d660adf4bd878))

- Auto-update llms context files [skip ci] ([`34b55c3`](https://github.com/dorel14/whoosh-ng/commit/34b55c355deb32632a1c10eb216d658a4b0a9774))

- Auto-update llms context files [skip ci] ([`eaa997d`](https://github.com/dorel14/whoosh-ng/commit/eaa997d3620b5859f2cc3f1cebdd8c622c060d94))

- Auto-update llms context files [skip ci] ([`60b46eb`](https://github.com/dorel14/whoosh-ng/commit/60b46ebd6cc810124d9d93b40e6eda0b83e9a0e3))

- Auto-update llms context files [skip ci] ([`9da907f`](https://github.com/dorel14/whoosh-ng/commit/9da907f4b7c141a61dea3b53321d43f4a0ff5634))

- Auto-update llms context files [skip ci] ([`f92029e`](https://github.com/dorel14/whoosh-ng/commit/f92029ebe7a4f60452d46ed782b71bc422a864f8))

- Auto-update llms context files [skip ci] ([`c5774b8`](https://github.com/dorel14/whoosh-ng/commit/c5774b8bdd67475b8c14185b109f7df943ea4a88))

- Fix alpha meaning in the French hybrid example ([`d8e1ed1`](https://github.com/dorel14/whoosh-ng/commit/d8e1ed1fbbe2f91f1a75b90abb81c815e29f2613))

- Update changelog and API docs [skip ci] ([`926de50`](https://github.com/dorel14/whoosh-ng/commit/926de505facec64e62317a4176616453783f8fd4))

- **config**: Add migration note for indexes built from config fields ([`32db175`](https://github.com/dorel14/whoosh-ng/commit/32db1754bf12c3cfaa7502afff4f2e120dd72881))

- **config**: Document build() wiring, query_expansion and cache blocks (EN/FR) ([`1e64e3c`](https://github.com/dorel14/whoosh-ng/commit/1e64e3cba644b99f3fb8d346a466a068865cc27e))

- **csv**: Describe extra cells kept by lenient on_bad_line ([`dc1b116`](https://github.com/dorel14/whoosh-ng/commit/dc1b116f133668a857b8f89b91caec9ed4d79e76))

- **csv**: Document CSV options, separators, types and checkpoints (EN/FR) ([`79e4602`](https://github.com/dorel14/whoosh-ng/commit/79e4602ece79976c5cea8ee9dd67878280858b49))

- **data_sources**: Add SQL security notes (EN, FR) ([`700c56a`](https://github.com/dorel14/whoosh-ng/commit/700c56a3cdf49e88f08bb0c01d042b84d5eaa084))

- **data_sources**: Document the source contract and the connector registry ([`997669d`](https://github.com/dorel14/whoosh-ng/commit/997669d1504e2a7eb2f21d85a98b07ab1b0201a8))

- **embeddings**: Note thread safety of AsyncEmbeddingAdapter ([`db9376e`](https://github.com/dorel14/whoosh-ng/commit/db9376e96d7c88c45df26be781e6912584a8d728))

- **migration**: Note the rebuild and float inference fixes ([`30c0465`](https://github.com/dorel14/whoosh-ng/commit/30c046542881bac2a02a6afd7187986bca15b890))

- **modern**: Add hybrid search page and /hybrid-search endpoint (EN+FR) ([`0ba6965`](https://github.com/dorel14/whoosh-ng/commit/0ba6965e8e3109341a501bcfdb3ce13421620894))

- **query-expansion**: Note that the LLM generator path runs code ([`e7b2e70`](https://github.com/dorel14/whoosh-ng/commit/e7b2e706ce0a092b862f0f0fa9403a320c535fc4))

- **reranking**: Document application reranker, reranking block and HTTP fields ([`4e65cf5`](https://github.com/dorel14/whoosh-ng/commit/4e65cf5f4daf000ba91d26347ea59685b0536875))

- **reranking**: Document batching, CachingReranker, ChunkedReranker and thread-pool decision ([`eb9c57e`](https://github.com/dorel14/whoosh-ng/commit/eb9c57eb6d14603903f0fdec8e6d2571037eeb6e))

- **studio**: Add the Search Studio design system ([`1351fa0`](https://github.com/dorel14/whoosh-ng/commit/1351fa026c40916134b3c8e1a3d09126ae9585e1))

### Features

- **analysis**: Add optional dictionary segmenters for Chinese, Japanese and Korean ([`4d98a20`](https://github.com/dorel14/whoosh-ng/commit/4d98a20c6a9dba0bfe415171dcab3ea5a3138747))

- **api**: Facets and aggregations in the FastAPI search endpoint ([`e6aea13`](https://github.com/dorel14/whoosh-ng/commit/e6aea13244daaaa166c735c59e46debb204858fc))

- **application**: Rerank hybrid search from SearchApplication, config and HTTP ([`f7dcd25`](https://github.com/dorel14/whoosh-ng/commit/f7dcd25a80cab4c3d77c4b876a6e1640a2783d7a))

- **benchmark**: SPLADE vs BM25 benchmark on BEIR SciFact ([`afb42ae`](https://github.com/dorel14/whoosh-ng/commit/afb42ae3f0c8c7f433fc5d8d32e2bd7afc3f0781))

- **columns**: Add SparseVectorColumn for sparse embeddings ([`e6e4503`](https://github.com/dorel14/whoosh-ng/commit/e6e45037a91f93e247cee6da16e7dd05c93384e7))

- **config**: Add cache config block for the embedding cache ([`3fef2c9`](https://github.com/dorel14/whoosh-ng/commit/3fef2c9dd10caf374fd574dd27fbb27f8bad3f61))

- **config**: Add ConfigEngine.build_api() using APIEngine ([`fad02dd`](https://github.com/dorel14/whoosh-ng/commit/fad02dd338479b559fa4933535e3ed18ad268108))

- **config**: Add query_expansion config block ([`00f9dba`](https://github.com/dorel14/whoosh-ng/commit/00f9dba1dc70ee0e34bcc6e3b1ad631577528cb1))

- **config**: Pass SearcherEngine output to SearchApplication from build() ([`a334809`](https://github.com/dorel14/whoosh-ng/commit/a334809ee01d186c1158c4a67703518ca3cae60d))

- **config**: Wire PluginEngine into ConfigEngine.build() ([`f9beae3`](https://github.com/dorel14/whoosh-ng/commit/f9beae36173808252559a72598350da451cb4782))

- **config**: Wire VectorEngine provider into SearchApplication and add hybrid_search ([`48390c3`](https://github.com/dorel14/whoosh-ng/commit/48390c3e38f32022187bdbabe9b42f64e10e8f24))

- **csv**: CSV options, type discovery, checkpoints, separators and get(id) ([`38d51da`](https://github.com/dorel14/whoosh-ng/commit/38d51dab0330be9355983a3d0c30c6c088276173))

- **data_sources**: Add capabilities, validate/get/close contract and error codes ([`672c418`](https://github.com/dorel14/whoosh-ng/commit/672c418f690798b949fa403f9bcce3552f5cd8ff))

- **data_sources**: Add secrets masking helpers ([`f7bbdf0`](https://github.com/dorel14/whoosh-ng/commit/f7bbdf0eb7553782a43307fee43c46b18e32117c))

- **data_sources**: Add the connector registry and whoosh_ng.connectors entry points ([`ba39dd4`](https://github.com/dorel14/whoosh-ng/commit/ba39dd4e75d26e5f74f12a11e0763e1043ff4369))

- **embeddings**: Add AsyncEmbeddingProvider and AsyncEmbeddingAdapter ([`3c97df1`](https://github.com/dorel14/whoosh-ng/commit/3c97df1c8e7d6d1a55517b11ee619abb0cae90f9))

- **evaluation**: Relevance metrics and system comparison ([`ff3e05b`](https://github.com/dorel14/whoosh-ng/commit/ff3e05b8ab45f97b11da0f230b519f7359510b95))

- **fastapi**: Add opt-in /metrics route ([`646a659`](https://github.com/dorel14/whoosh-ng/commit/646a659240c2961c49db0df91d3e2c7038d10d39))

- **fastapi**: Add POST /hybrid-search with per-hit explanation ([`e86d3f7`](https://github.com/dorel14/whoosh-ng/commit/e86d3f793a983d05b06a9196dd6b92166d896bfe))

- **indexing**: Add delete_by_term and delete_by_query to the batch writers ([`2ff546d`](https://github.com/dorel14/whoosh-ng/commit/2ff546ddef966a95286fc2df720bcdd4cdb0c779))

- **query-expansion**: Add LLMExpander based on a callable protocol ([`6665b73`](https://github.com/dorel14/whoosh-ng/commit/6665b7388e907cf31dcaf7ac3ac69cffda8356f8))

- **reranking**: Add CachingReranker ([`3999ae5`](https://github.com/dorel14/whoosh-ng/commit/3999ae5761594c348a89c91372b773427f60db2b))

- **reranking**: Add ChunkedReranker for long documents ([`33f8426`](https://github.com/dorel14/whoosh-ng/commit/33f84260bd5b20bcf3d58bcdca6201134afb01b3))

- **reranking**: Test rerank_min_score and add --reranker to the hybrid benchmark ([`6e03ce2`](https://github.com/dorel14/whoosh-ng/commit/6e03ce228a8b0647096474ad0bfe12d028789f4e))

- **search**: Add group and fields options to string queries ([`e9eafa0`](https://github.com/dorel14/whoosh-ng/commit/e9eafa091f4afae33b2572247a96bd1bf2bcd98b))

- **search**: Faceted search with drill-down filters ([`291f490`](https://github.com/dorel14/whoosh-ng/commit/291f4904d8118d542124171f61e8b69ba74c71d2))

- **search**: Fuse sparse (SPLADE) results in HybridSearcher ([`f398796`](https://github.com/dorel14/whoosh-ng/commit/f3987963ea96bb76bddc2519b3ebf09341607bb7))

- **search**: Metric and bucket aggregations ([`f8c2a5b`](https://github.com/dorel14/whoosh-ng/commit/f8c2a5bd507372b6e8eba81f4a3782584332c9c7))

- **search**: Query expansion in hybrid search ([`44e560e`](https://github.com/dorel14/whoosh-ng/commit/44e560eb85bb43ae0ad773424d7c4ddbaf46ef24))

- **search**: Unified search explanation across lexical, vector, fusion and rerank ([`84bf7aa`](https://github.com/dorel14/whoosh-ng/commit/84bf7aaef81674352abac5586b1393f85399e7b0))

### Performance Improvements

- **benchmark**: Compare sync and async SQLAlchemy sources on indexing ([`b79d96d`](https://github.com/dorel14/whoosh-ng/commit/b79d96d9087a8287bfe34702e223618ea3576a21))

- **benchmark**: Hybrid vs BM25 relevance benchmark on BEIR SciFact ([`c11b403`](https://github.com/dorel14/whoosh-ng/commit/c11b403212f938ac76f27f8237c3c033a8123565))

---

**Detailed Changes**: [v7.0.1...v7.1.0](https://github.com/dorel14/whoosh-ng/compare/v7.0.1...v7.1.0)

### Commits

### Chores

- merge master into dev [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- merge feat/unified-explanation
- apply pre-commit fixes
- merge feat/unified-explanation
- merge remote branch
- apply pre-commit fixes
- apply pre-commit fixes
- apply pre-commit fixes
- apply pre-commit fixes
- merge master into dev [skip ci]
- v7.1.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- fix alpha meaning in the French hybrid example
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- add migration note for indexes built from config fields
- auto-update llms context files [skip ci]
- add the Search Studio design system
- auto-update llms context files [skip ci]
- document batching, CachingReranker, ChunkedReranker and thread-pool decision
- note thread safety of AsyncEmbeddingAdapter
- auto-update llms context files [skip ci]
- document build() wiring, query_expansion and cache blocks (EN/FR)
- auto-update llms context files [skip ci]
- add the async SQLAlchemy source page (EN and FR)
- auto-update llms context files [skip ci]
- note the rebuild and float inference fixes
- add hybrid search page and /hybrid-search endpoint (EN+FR)
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- document application reranker, reranking block and HTTP fields
- auto-update llms context files [skip ci]
- note that the LLM generator path runs code
- auto-update llms context files [skip ci]
- add SQL security notes (EN, FR)
- auto-update llms context files [skip ci]
- document the source contract and the connector registry
- auto-update llms context files [skip ci]
- document CSV options, separators, types and checkpoints (EN/FR)
- describe extra cells kept by lenient on_bad_line
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Bug Fixes

- re-read the TOC when a concurrent commit deleted it
- address review of faceted search
- JSON scores, QueryFacet errors and facet maptypes
- render a reranked document cut by the limit
- apply the configured fields and dictionary stem overrides
- bound faceted searches by the timeout and harden aggregation input
- keep every invalid sparse value a SparseVectorError
- reject non-object aggs and infinite histogram intervals
- detect analyzer-only changes when comparing schemas
- compare more analyzer settings that change indexed terms
- escape-safe aria labels, combobox ARIA and keyboard fixes
- only skip a recognised BEIR header line in load_qrels
- type the cached values in CachingReranker
- silence pyright warning in CachingReranker
- narrow optional backend methods without callable()
- reject non-searchable and empty search fields
- collision-free cache keys and tolerant cache reads
- replace the index content on a full build or reindex
- address review findings on engine wiring
- drop old segments on rebuild and serialise application builds
- infer float NUMERIC for columns with fractional values
- stop timed-out hybrid searches and keep stale vector hits
- silence the numtype type warning on float NUMERIC fields
- harden LLMExpander prompt, parsing and timeouts
- shut down the LLMExpander worker pool
- keep the finalizer annotation valid on older pyright
- let calls in flight finish when LLMExpander closes
- allowlist SQL identifiers and mask secrets
- open SQL connection strings and mask config secrets
- close only the connections a SQLSource opened
- name the right parameter and wrap factory import errors
- give the reranker the query text, not the query syntax
- guard empty SPLADE results and judgment-less queries; sync indexing costs
- reopen indexes with a VECTOR field under the safe unpickler
- refuse an unknown dtype when unpickling a VectorColumn

### Other

- Merge e8cf62b09d6f8346c792f37a146b9820b2350610 into b19a8e254e23e0c22305ba95f2538e50577df408
- Merge 291f4904d8118d542124171f61e8b69ba74c71d2 into b19a8e254e23e0c22305ba95f2538e50577df408
- Merge e6e45037a91f93e247cee6da16e7dd05c93384e7 into b19a8e254e23e0c22305ba95f2538e50577df408
- Merge pull request #544 from dorel14/fix/toc-read-race
- Merge pull request #546 from dorel14/feat/aggregations
- Merge remote-tracking branch 'origin/dev' into feat/faceted-search
- Merge pull request #547 from dorel14/feat/cjk-dictionary-segmenters
- Merge pull request #545 from dorel14/feat/faceted-search
- Merge remote-tracking branch 'origin/dev' into feat/unified-explanation
- Merge remote-tracking branch 'origin/dev' into feat/sparse-vector-column
- Merge pull request #548 from dorel14/feat/unified-explanation
- Merge pull request #550 from dorel14/feat/sparse-vector-column
- Merge remote-tracking branch 'origin/dev' into feat/facets-aggs-api
- Merge remote-tracking branch 'origin/dev' into feat/hybrid-query-expansion
- Merge pull request #551 from dorel14/feat/facets-aggs-api
- Merge pull request #552 from dorel14/feat/relevance-evaluation
- Merge pull request #549 from dorel14/feat/hybrid-query-expansion
- Merge pull request #554 from dorel14/feat/sparse-hybrid-fusion
- Merge origin/dev into fix/config-fields-applied
- Merge 61673785eeb0fca2ecec6e01a77696b593990baf into 1ea706a971cc0ab060262e67f19d660adf4bd878
- Merge remote branch
- Merge pull request #553 from dorel14/fix/config-fields-applied
- Merge pull request #555 from dorel14/ci/macos-nightly
- Merge 1351fa026c40916134b3c8e1a3d09126ae9585e1 into e092c905cbe7f0bfd10ae7956a585835791e9ae1
- Merge remote branch
- Merge pull request #556 from dorel14/feat/studio-design-system
- Merge origin/dev into feat/splade-benchmark
- Merge pull request #557 from dorel14/feat/splade-benchmark
- style(reranking): format new modules and narrow pytest.raises
- Merge pull request #558 from dorel14/feat/closure-small-items
- Merge pull request #559 from dorel14/feat/rerank-optimizations
- Merge remote-tracking branch 'origin/dev' into feat/config-engine-wiring
- Merge remote-tracking branch 'origin/dev' into feat/async-sqlalchemy-ci
- Merge pull request #560 from dorel14/feat/config-engine-wiring
- Merge remote-tracking branch 'origin/dev' into feat/async-sqlalchemy-ci
- Merge pull request #561 from dorel14/feat/async-sqlalchemy-ci
- Merge remote-tracking branch 'origin/dev' into feat/hybrid-api
- Merge pull request #562 from dorel14/feat/hybrid-api
- Merge pull request #563 from dorel14/feat/app-reranker
- Merge e7b2e706ce0a092b862f0f0fa9403a320c535fc4 into 6aedc6f332c9d7a91011504ff70fe8fa6f171b80
- Merge remote-tracking branch 'origin/feat/llm-expander' into feat/llm-expander
- Merge pull request #564 from dorel14/feat/llm-expander
- Merge 700c56a3cdf49e88f08bb0c01d042b84d5eaa084 into 48406c5eae45e509a251e79c3abead5e86038326
- Merge pull request #565 from dorel14/fix/sql-source-safety
- Merge remote-tracking branch 'origin/dev' into feat/dsm-1-contract
- Merge pull request #567 from dorel14/feat/dsm-1-contract
- Merge pull request #569 from dorel14/feat/dsm-2-csv
- Merge pull request #570 from dorel14/fix/hybrid-rerank-query
- Merge pull request #571 from dorel14/bench/hybrid-scifact
- Merge pull request #575 from dorel14/ci/release-force-level
- Merge pull request #574 from dorel14/fix/vector-column-pickle
- Merge pull request #576 from dorel14/dev
- Merge pull request #578 from dorel14/fix/release-skip-subject
- Merge pull request #579 from dorel14/dev

### Features

- faceted search with drill-down filters
- metric and bucket aggregations
- add optional dictionary segmenters for Chinese, Japanese and Korean
- unified search explanation across lexical, vector, fusion and rerank
- query expansion in hybrid search
- add SparseVectorColumn for sparse embeddings
- facets and aggregations in the FastAPI search endpoint
- relevance metrics and system comparison
- fuse sparse (SPLADE) results in HybridSearcher
- SPLADE vs BM25 benchmark on BEIR SciFact
- add group and fields options to string queries
- test rerank_min_score and add --reranker to the hybrid benchmark
- add opt-in /metrics route
- add AsyncEmbeddingProvider and AsyncEmbeddingAdapter
- add delete_by_term and delete_by_query to the batch writers
- add CachingReranker
- add ChunkedReranker for long documents
- wire VectorEngine provider into SearchApplication and add hybrid_search
- wire PluginEngine into ConfigEngine.build()
- pass SearcherEngine output to SearchApplication from build()
- add ConfigEngine.build_api() using APIEngine
- add query_expansion config block
- add cache config block for the embedding cache
- add POST /hybrid-search with per-hit explanation
- rerank hybrid search from SearchApplication, config and HTTP
- add LLMExpander based on a callable protocol
- add secrets masking helpers
- add capabilities, validate/get/close contract and error codes
- add the connector registry and whoosh_ng.connectors entry points
- CSV options, type discovery, checkpoints, separators and get(id)

### Tests

- build the expanded hybrid searcher through its constructor
- prove one native call and batch_size forwarding
- PostgreSQL/asyncpg integration tests for the async SQLAlchemy source

### CI/CD

- skip macOS on pull requests and test dev on macOS every evening
- run the async SQLAlchemy tests against a PostgreSQL service
- allow forcing the release level with RELEASE_FORCE_LEVEL
- detect release commits by subject line only

### Code Refactoring

- deprecate the core CacheMiddleware
- build the reranker terms text with dict.fromkeys

### Performance Improvements

- compare sync and async SQLAlchemy sources on indexing
- hybrid vs BM25 relevance benchmark on BEIR SciFact


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v7.1.0)

## v7.0.1 (2026-12-14)
**Tag**: `v7.0.1`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **search**: Import HybridSearcher and VectorSearcher lazily ([`0a7b0b0`](https://github.com/dorel14/whoosh-ng/commit/0a7b0b084a7dc809dd30993ff6d9e0d4b0cc009f))

### Documentation

- Update changelog and API docs [skip ci] ([`63694ed`](https://github.com/dorel14/whoosh-ng/commit/63694eda7c3465b5c8efbef20c4697789423dded))

---

**Detailed Changes**: [v7.0.0...v7.0.1](https://github.com/dorel14/whoosh-ng/compare/v7.0.0...v7.0.1)

### Commits

### Chores

- merge master into dev [skip ci]
- v7.0.1 [skip ci]

### Documentation

- update changelog and API docs [skip ci]

### Bug Fixes

- import HybridSearcher and VectorSearcher lazily

### Other

- Merge pull request #542 from dorel14/fix/searching-lazy-imports
- Merge pull request #543 from dorel14/dev


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v7.0.1)

## v7.0.0 (2026-12-14)
**Tag**: `v7.0.0`

_This release is published under the MIT AND BSD-2-Clause AND Apache-2.0 License._

### Bug Fixes

- **analysis**: Accept Whoosh kwargs in modern analyzers used as schema analyzers ([`5c48392`](https://github.com/dorel14/whoosh-ng/commit/5c483925f6419b54e40c7324605efa9e3a841ec8))

- **analysis**: Keep every token in cached and multilingual analyzers ([`ecbfec9`](https://github.com/dorel14/whoosh-ng/commit/ecbfec9ddbd505bb9a3441671aef52da7d1e8ae1))

- **api**: Read hub weights from one snapshot and key facets by JSON text ([`f9562f3`](https://github.com/dorel14/whoosh-ng/commit/f9562f336038df3d79050d5767ff65bd0fa2f7bd))

- **application**: Keep search results readable after search() ([`a6915e4`](https://github.com/dorel14/whoosh-ng/commit/a6915e42f7378bc5b49048e44c2c9d69eea461cc))

- **application**: One searcher per thread in SearchApplication ([`7e2d3ad`](https://github.com/dorel14/whoosh-ng/commit/7e2d3ad5b7ea4748de964e67577b4371a0f9a04b))

- **automata**: FSA operations on NFAs, dead ends, union and minimize ([`a2cb6d3`](https://github.com/dorel14/whoosh-ng/commit/a2cb6d3de757899b29ad0843e70b759f8fce335f))

- **automata**: FST cursor skip_to, stale accept values, add_spelling on W3 ([`f5936ec`](https://github.com/dorel14/whoosh-ng/commit/f5936ec0a8970559b682d91d89de2cdea8660ce2))

- **automata**: Fst Cursor.skip_to returns a bool like BaseCursor.skip_to ([`00b2aaf`](https://github.com/dorel14/whoosh-ng/commit/00b2aaf7bfadce3ba0c0203e0834a3fed290b949))

- **automata**: Generic skip_to, insert validation, falsy FST values ([`48f542a`](https://github.com/dorel14/whoosh-ng/commit/48f542a1ed71f18dfe3e908b352f0a518589437f))

- **automata**: Pass an int to bytes() in FSA path building ([`44345e9`](https://github.com/dorel14/whoosh-ng/commit/44345e991615707db4fe5d491544a7d70f301f7c))

- **cache**: Build registry backends outside the lock; document shared values ([`ce03359`](https://github.com/dorel14/whoosh-ng/commit/ce03359f0b87c80c18c3f79ebead6d45748f138d))

- **cache**: Stream Redis clear/stats, type the client, pin redis&lt;9 ([`f0c50f1`](https://github.com/dorel14/whoosh-ng/commit/f0c50f198c0f0e3585be123e35f299f2cb61b924))

- **codec**: Drop unreachable int branch in W2 OLD_NUMERIC ([`f331cc4`](https://github.com/dorel14/whoosh-ng/commit/f331cc4255db59ca48c2b719446178f1c5c3bd8e))

- **codec**: Repair legacy W2 codec paths found by new tests ([`5a27da9`](https://github.com/dorel14/whoosh-ng/commit/5a27da9d124ccfd8faf4459d22446d4b3af61dd2))

- **columns**: CompressedBlockColumn reads, missing docs, iteration; ClampedNumericColumn ([`c0b8693`](https://github.com/dorel14/whoosh-ng/commit/c0b86936f0375635fcd91c2240af00306a999d46))

- **data-sources**: Incremental SQL queries keep working with ORDER BY ([`bb1531d`](https://github.com/dorel14/whoosh-ng/commit/bb1531d5c373b9d2a7a901c926d846caa289ad65))

- **data-sources**: Parquet fallback works with polars and empty files ([`478ad96`](https://github.com/dorel14/whoosh-ng/commit/478ad966848832502163f7ba6a649ff19b858ab1))

- **filedb**: SubFile seek-from-end and subset, CompoundStorage repr, OverlayStorage index ([`462b2ce`](https://github.com/dorel14/whoosh-ng/commit/462b2ce70efda667990312e1be498dca9836c2e2))

- **filetables**: Cdb_hash on bytes, fielded ranges and closest_term ([`863ae25`](https://github.com/dorel14/whoosh-ng/commit/863ae2516ebd7b362095f1801e50271102ac5e38))

- **formats**: Fix inverted subscript when combining overlapping Characters postings ([`6ccfd4a`](https://github.com/dorel14/whoosh-ng/commit/6ccfd4a78d3b521d74acbed02c6ef88cf5ca0ef7))

- **idsets**: RoaringIdSet add/find/iter, MultiIdSet membership, ReverseIdSet.last ([`16c9547`](https://github.com/dorel14/whoosh-ng/commit/16c95474ea5ed2950c9dfa9cf309e93ec1d5d954))

- **lang**: Stemmer instances pickled without legacy keep their old stems ([`e321d3c`](https://github.com/dorel14/whoosh-ng/commit/e321d3c039b724891b1267d17d111bf3408244bc))

- **matching**: AndNotMatcher excluded its first document only on equal start ids ([`9000b52`](https://github.com/dorel14/whoosh-ng/commit/9000b52d2b55f94c52bebc52d4d6a5a888644cf6))

- **matching**: DisjunctionMax and AndMaybe scoring, BitSet and stored column edge cases ([`1f6f216`](https://github.com/dorel14/whoosh-ng/commit/1f6f216e405d904d427936ba2a5f3c79ff84ce1b))

- **profiling**: Keep profiled documents, copy reused tokens, DATETIME branch ([`4d34028`](https://github.com/dorel14/whoosh-ng/commit/4d34028f6995d4b389493e61ba084d4773222d86))

- **profiling**: Process memory fallbacks; share copy_token ([`de6f43a`](https://github.com/dorel14/whoosh-ng/commit/de6f43a9d273dbd7fed453f82fcb9d4a2cc5651a))

- **qparser**: Repair GroupNode.apply, node_after off-by-one and ErrorNode without node ([`1462a88`](https://github.com/dorel14/whoosh-ng/commit/1462a88d3823650ae519eeeaf53f765a026596ae))

- **reading**: Spelling suggestions on W2 segments fall back to a term scan ([`ba87aab`](https://github.com/dorel14/whoosh-ng/commit/ba87aab7b1661219e6b40e8a0463f0ae0b937e8e))

- **search**: Asearch opens, searches and registers cleanup in one worker call ([`0d9571e`](https://github.com/dorel14/whoosh-ng/commit/0d9571ea48e94c43909613ef4a38363883f8a68d))

- **search**: DFree, PositionBoostWeighting and Index.asearch ([`144dba4`](https://github.com/dorel14/whoosh-ng/commit/144dba4c17174166790c87180ab715b2e7d5a052))

- **search**: Explain three-clause and scaled Or queries correctly ([`5ddc1a3`](https://github.com/dorel14/whoosh-ng/commit/5ddc1a362ac184b328ff5b459c13f426b396a580))

- **search**: Keep auto_discover going when one index fails to open ([`7ba2ffb`](https://github.com/dorel14/whoosh-ng/commit/7ba2ffba39bfe713f4e2b2e19aa58ef87119ef0a))

- **search**: Search a repeated index name only once ([`38640e1`](https://github.com/dorel14/whoosh-ng/commit/38640e196886875e5e0ccbc7d8cac8b337b1f8da))

- **searching**: Close-safe ThreadLocalSearchers, keep kwargs on reopen ([`1e33967`](https://github.com/dorel14/whoosh-ng/commit/1e339674e1ffd8c30001818deca9128cb4de2ca1))

- **sorting**: Use 'other' key for unmatched docs in overlapping QueryFacet and handle missing vectors ([`fd5a32b`](https://github.com/dorel14/whoosh-ng/commit/fd5a32b9295bb1c933a13d4c392aa5ab618f755f))

- **sources**: Close inner generators when sync batches or changes stop early ([`d4b76cb`](https://github.com/dorel14/whoosh-ng/commit/d4b76cba563e552eb0c4e509cc0a8504ce8b8b07))

- **sources**: List iterable types in the unsupported-type error ([`db4485c`](https://github.com/dorel14/whoosh-ng/commit/db4485c0406a677cc821dece60558d7b656b936a))

- **views**: Drop stale copies of rejected updates and lock QualityReport ([`9ce3c22`](https://github.com/dorel14/whoosh-ng/commit/9ce3c224394124ed9c7594de8f5969eca83b016d))

- **views**: Refuse exclude in contract mode and convert FieldSpec defaults ([`d51ed3c`](https://github.com/dorel14/whoosh-ng/commit/d51ed3c7df43b1c1b3ab58fb5143bc39d5cdc22e))

### Documentation

- Add the 7.0 migration guide ([`b87cc71`](https://github.com/dorel14/whoosh-ng/commit/b87cc716d0352dc443c4a3bcc2dbf89ecd8d99d1))

- Auto-update llms context files [skip ci] ([`b6a67ef`](https://github.com/dorel14/whoosh-ng/commit/b6a67ef9c5cbb89f5bfecb6117d8d332d8dfedf9))

- Auto-update llms context files [skip ci] ([`cbe9b94`](https://github.com/dorel14/whoosh-ng/commit/cbe9b9470c28487e7fc5613c5b33a36eece03859))

- Auto-update llms context files [skip ci] ([`cfd5c51`](https://github.com/dorel14/whoosh-ng/commit/cfd5c5181c322185936f2d62176689b6f74f56f8))

- Auto-update llms context files [skip ci] ([`63cd59f`](https://github.com/dorel14/whoosh-ng/commit/63cd59f2452139b817e41ef24fb398345d3c885c))

- Auto-update llms context files [skip ci] ([`51709d3`](https://github.com/dorel14/whoosh-ng/commit/51709d3828c7639136a48186ebd7c1fc6fc30b5c))

- Auto-update llms context files [skip ci] ([`5bb77b3`](https://github.com/dorel14/whoosh-ng/commit/5bb77b3b159738ea2cce0f59f519fb48c16a0bef))

- Auto-update llms context files [skip ci] ([`a6f2404`](https://github.com/dorel14/whoosh-ng/commit/a6f2404b16bd0f58c4466f73a177f3d98c874aa9))

- Auto-update llms context files [skip ci] ([`b8ff6a9`](https://github.com/dorel14/whoosh-ng/commit/b8ff6a94997e644f7589d01343012b6858855b0f))

- Auto-update llms context files [skip ci] ([`a690e75`](https://github.com/dorel14/whoosh-ng/commit/a690e75b972b863b79ab0b3fcc651b01737e68d7))

- Auto-update llms context files [skip ci] ([`75f9abe`](https://github.com/dorel14/whoosh-ng/commit/75f9abed12494d1f25259bdcad9bd6d3d8384b5b))

- Auto-update llms context files [skip ci] ([`848de32`](https://github.com/dorel14/whoosh-ng/commit/848de32720f34757a482c008a5ee06f37933af6d))

- Auto-update llms context files [skip ci] ([`0a1b420`](https://github.com/dorel14/whoosh-ng/commit/0a1b42039ca44cc6f33fd564310349fda685d756))

- Auto-update llms context files [skip ci] ([`bfce02c`](https://github.com/dorel14/whoosh-ng/commit/bfce02cf405ee34e30e72e42b0a843b218f35f66))

- Auto-update llms context files [skip ci] ([`6be318c`](https://github.com/dorel14/whoosh-ng/commit/6be318cf0b89c2f0f0e959c7ab38af4b0c52fdd8))

- Auto-update llms context files [skip ci] ([`694f584`](https://github.com/dorel14/whoosh-ng/commit/694f5844704fe1728b25e7be853d7abc119b1ccf))

- Auto-update llms context files [skip ci] ([`56cf0c2`](https://github.com/dorel14/whoosh-ng/commit/56cf0c2d6c4e81f8d31853fe4f6cf9cef18f560a))

- **backends**: Mark whoosh.backends as experimental ([`9734f41`](https://github.com/dorel14/whoosh-ng/commit/9734f41cedb2dd01564de6b6c834196782163765))

- **searching**: Explain the filter cache locking and the legacy _filter_cache ([`1542ea6`](https://github.com/dorel14/whoosh-ng/commit/1542ea6f0df80a5107f6702891c4466b9961364a))

### Features

- **analysis**: Add a CJK bigram tokenizer and analyzer ([`28865f4`](https://github.com/dorel14/whoosh-ng/commit/28865f48f633a247839f894372fb7267cf917042))

- **analysis**: Track stemming-library versions, add snowballstemmer backend ([`d77bcc1`](https://github.com/dorel14/whoosh-ng/commit/d77bcc18975a7a25bcbf8828f656d680348ad170))

- **api**: Serve a SearchHub over HTTP with create_hub_app ([`fc1ecf6`](https://github.com/dorel14/whoosh-ng/commit/fc1ecf64363f9bc34ea77fb2973de5deab786e88))

- **cache**: CacheBackend, MemoryCacheBackend, CacheRegistry and embedding cache ([`177ee5d`](https://github.com/dorel14/whoosh-ng/commit/177ee5d9a51423c156538305156ece94b3cbd2f6))

- **cache**: Optional RedisCacheBackend ([`9378b3d`](https://github.com/dorel14/whoosh-ng/commit/9378b3d6a9ac12dcd2cb3207ca809cf284e15985))

- **data-sources**: IterableSource and AsyncIterableSource for application-fed rows ([`d9263b1`](https://github.com/dorel14/whoosh-ng/commit/d9263b1608fc20fb839e1c0e2e611b36ac350e29))

- **embeddings**: Default LibEmbeddingProvider to quantization="auto" ([`3125fcf`](https://github.com/dorel14/whoosh-ng/commit/3125fcf2e4f392db2ee1a5c8c91114af123a6189))

- **indexing**: Add commit() and async single-document writer methods ([`a767c54`](https://github.com/dorel14/whoosh-ng/commit/a767c54eceffe18c5d60f24c48ff75fc7d1689b5))

- **indexing**: Add_document, update_document and delete_document on BatchIndexWriter ([`2fb073d`](https://github.com/dorel14/whoosh-ng/commit/2fb073d9f7bbf3946164c83724136d3123fb5e2d))

- **lang**: Align Finnish, Hungarian and Spanish Snowball ports (version 3) ([`7479b8a`](https://github.com/dorel14/whoosh-ng/commit/7479b8a64814dede3555a3e91e111ba506d208b1))

- **lang**: Version the Snowball ports so existing indexes keep their stems ([`77da664`](https://github.com/dorel14/whoosh-ng/commit/77da664f9e9f8cf25b9a7df4ccfe2fac82b0ac23))

- **query**: Rank prefix, wildcard, regex and fuzzy queries by default ([`e0def23`](https://github.com/dorel14/whoosh-ng/commit/e0def23236de4927727f65267ee25ad63a090758))

- **search**: Explain hits and count facets across indexes ([`0270491`](https://github.com/dorel14/whoosh-ng/commit/0270491b90b367da4a9e31a9ec9c3c4d7c44f39b))

- **searching**: Add MultiIndexSearcher with rank fusion across indexes ([`ca6b257`](https://github.com/dorel14/whoosh-ng/commit/ca6b257ee36b24de137481d0f03ef76d703674a1))

- **searching**: Add SearchHub registry with collections and discovery ([`736c130`](https://github.com/dorel14/whoosh-ng/commit/736c13091f6064725764e372bd7863f4a2554d4b))

- **searching**: Explain how a document's score is built ([`149f48f`](https://github.com/dorel14/whoosh-ng/commit/149f48f2915b4d40d052b7726e9329aefeee1362))

- **views**: Add FieldSpec contracts, schema modes and a quality report ([`5bde75d`](https://github.com/dorel14/whoosh-ng/commit/5bde75ded665d5d2a0e3ea51ec44a8d551d298d0))

- **views**: Detect schema drift before an incremental refresh ([`71f8dc2`](https://github.com/dorel14/whoosh-ng/commit/71f8dc2b1524aff11655fbac45b749712fbccbb3))

### Performance Improvements

- Faster conjunctions, indexing and vector adds ([`4dde62f`](https://github.com/dorel14/whoosh-ng/commit/4dde62f098ef234fb4134960d68d900031283cc8))

- Preload wide scored ORs, lighter hybrid fusion, benchmark suite ([`ebbdc9f`](https://github.com/dorel14/whoosh-ng/commit/ebbdc9f401683432df541c2e1a82b1ff69df54a4))

- **analysis**: Precompile the is_cjk pattern ([`a43034f`](https://github.com/dorel14/whoosh-ng/commit/a43034ffbe469d81bf13fe4488c442bc0c919b29))

- **api**: Reuse one searcher per thread in the FastAPI and admin apps ([`e5d3a2c`](https://github.com/dorel14/whoosh-ng/commit/e5d3a2c0b7192169331bb0f63e313779950d65ad))

- **cache**: Batched get_many/set_many; cache benchmark workload ([`1ae192f`](https://github.com/dorel14/whoosh-ng/commit/1ae192f9361862430a1eece5cad6e94a56faa7d6))

- **filedb**: Copy-free readinto, idempotent close for _ViewReader ([`8fb9b0a`](https://github.com/dorel14/whoosh-ng/commit/8fb9b0a55bbc1f686f0692c6253974975896721e))

- **filedb**: Read compound segment files in place instead of copying them ([`18f0d46`](https://github.com/dorel14/whoosh-ng/commit/18f0d467e6ac58a8fb49cecfd5e5e225f9c070d7))

- **formats**: Single-byte fast path when decoding positions ([`1621e8f`](https://github.com/dorel14/whoosh-ng/commit/1621e8f1364a53b00780e5d75f3302146131c5d3))

- **matching**: Cache block-quality support, fast exact phrases ([`9c135e2`](https://github.com/dorel14/whoosh-ng/commit/9c135e2fde8543d0741521ea4cb85f9812cb1330))

- **search**: AND NOT via AndNotMatcher, direct field length lookup in scorers ([`dd72627`](https://github.com/dorel14/whoosh-ng/commit/dd7262751622638d876c0eec0e030fcb067f0c34))

- **searching**: Cache filter doc sets per searcher ([`251706c`](https://github.com/dorel14/whoosh-ng/commit/251706c597d5b3f772fb9cd81791a326fee76b24))

- **writing**: Stream merged segments instead of re-sorting their postings ([`208b1f7`](https://github.com/dorel14/whoosh-ng/commit/208b1f788eeaeb07968a1502d359431ffc7d1b3b))

### Breaking Changes

- **query**: Prefix, Wildcard, Regex and FuzzyTerm now default to constantscore=False. On indexes of up to 5000 documents (and for expansions over 1024 terms) their hits used to all score 1.0; they are now ranked by the searcher's weighting. Matched documents are unchanged. Pass constantscore=True to get a constant score (the query boost).

---

**Detailed Changes**: [v6.0.0...v7.0.0](https://github.com/dorel14/whoosh-ng/compare/v6.0.0...v7.0.0)

### Commits

### Documentation

- mark whoosh.backends as experimental
- auto-update llms context files [skip ci]
- explain the filter cache locking and the legacy _filter_cache
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- add the 7.0 migration guide
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Performance Improvements

- faster conjunctions, indexing and vector adds
- single-byte fast path when decoding positions
- cache block-quality support, fast exact phrases
- preload wide scored ORs, lighter hybrid fusion, benchmark suite
- stream merged segments instead of re-sorting their postings
- read compound segment files in place instead of copying them
- cache filter doc sets per searcher
- copy-free readinto, idempotent close for _ViewReader
- reuse one searcher per thread in the FastAPI and admin apps
- AND NOT via AndNotMatcher, direct field length lookup in scorers
- batched get_many/set_many; cache benchmark workload
- precompile the is_cjk pattern

### Chores

- merge master into dev [skip ci]
- merge dev into perf/search-indexing
- merge master into dev [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- apply pre-commit fixes
- apply pre-commit fixes
- v7.0.0 [skip ci]

### CI/CD

- add manual PyPI publish workflow for an existing tag
- push release commit and tag with GH_TOKEN when set

### Other

- Merge pull request #500 from dorel14/ci/publish-pypi
- Merge pull request #501 from dorel14/ci/release-gh-token
- Merge pull request #503 from dorel14/fix/upgrade-test-release
- Merge pull request #502 from dorel14/dev
- feat(query)!: rank prefix, wildcard, regex and fuzzy queries by default
- Merge pull request #498 from dorel14/perf/search-indexing
- Merge pull request #496 from dorel14/docs/backends-experimental
- Merge pull request #505 from dorel14/perf/merge-streaming
- Merge pull request #507 from dorel14/fix/app-search-closed-searcher
- Merge pull request #506 from dorel14/perf/zero-copy-buffer
- Merge pull request #508 from dorel14/perf/filter-cache
- Merge pull request #509 from dorel14/build/release-uv-lock
- Merge pull request #510 from dorel14/fix/app-thread-local-searcher
- Merge pull request #511 from dorel14/perf/api-thread-searchers
- Merge pull request #512 from dorel14/feat/embeddings-auto-quantization
- Merge pull request #513 from dorel14/perf/field-length-lookup
- Merge pull request #515 from dorel14/test/coverage-round3
- Merge pull request #514 from dorel14/test/coverage-round2
- Merge pull request #516 from dorel14/feat/cache-backend
- Merge pull request #517 from dorel14/feat/cache-redis
- Merge 462b2ce70efda667990312e1be498dca9836c2e2 into 848de32720f34757a482c008a5ee06f37933af6d
- Merge pull request #518 from dorel14/test/coverage-round4
- Merge remote-tracking branch 'origin/dev' into test/coverage-round5
- Merge remote-tracking branch 'origin/dev' into fix/legacy-bugs
- Merge remote-tracking branch 'origin/fix/legacy-bugs' into fix/legacy-bugs
- Merge pull request #519 from dorel14/perf/bench-cache
- Merge pull request #522 from dorel14/test/coverage-sqlalchemy
- Merge origin/dev into test/coverage-round6
- Merge pull request #520 from dorel14/fix/legacy-bugs
- Merge pull request #521 from dorel14/test/coverage-round5
- Merge pull request #523 from dorel14/test/coverage-round6
- Merge pull request #524 from dorel14/test/unskip-embedding-opts
- Merge origin/dev into fix/snowball-v3
- Merge pull request #525 from dorel14/test/coverage-snowball
- Merge pull request #528 from dorel14/fix/modern-analyzer-kwargs
- Merge origin/dev into fix/snowball-v3
- Merge pull request #526 from dorel14/fix/snowball-v3
- Merge pull request #529 from dorel14/feat/cjk-bigram-tokenizer
- Merge pull request #531 from dorel14/feat/batch-writer-add-document
- Merge origin/dev
- Merge origin/dev into feat/stemmer-lib-versions
- Merge pull request #527 from dorel14/feat/stemmer-lib-versions
- Merge pull request #530 from dorel14/test/coverage-core-search
- Merge pull request #535 from dorel14/feat/async-writer-single-docs
- Merge origin/dev
- Merge origin/dev
- Merge origin/dev
- Merge origin/dev
- Merge feat/multi-index-search
- Merge pull request #532 from dorel14/feat/iterable-sources
- Merge pull request #533 from dorel14/feat/schema-contract
- Merge pull request #536 from dorel14/feat/explain-score
- Merge pull request #537 from dorel14/feat/multi-index-search
- Merge origin/dev
- Merge origin/dev
- Merge pull request #534 from dorel14/feat/schema-drift
- Merge pull request #538 from dorel14/feat/search-hub
- Merge 0270491b90b367da4a9e31a9ec9c3c4d7c44f39b into 63cd59f2452139b817e41ef24fb398345d3c885c
- Merge fc1ecf64363f9bc34ea77fb2973de5deab786e88 into 63cd59f2452139b817e41ef24fb398345d3c885c
- Merge origin/dev
- Merge pull request #539 from dorel14/feat/multi-index-explain-facets
- Merge origin/dev
- Merge remote branch
- Merge f9562f336038df3d79050d5767ff65bd0fa2f7bd into cfd5c5181c322185936f2d62176689b6f74f56f8
- Merge pull request #540 from dorel14/feat/multi-index-fastapi
- Merge pull request #504 from dorel14/feat/multiterm-scoring
- Merge pull request #541 from dorel14/dev

### Tests

- compare the upgraded index release with whoosh.__version__
- pick the merge path per writer, not on the class
- cover quantization=None deferring to libembedding
- cover whoosh.automata.fst; omit packaged benchmark scripts
- cover the whoosh_modern.profiling package
- raise coverage gate to 75 % (total 77 %)
- cover matching, idsets, columns and filetables
- cover scoring, fsa, codec base, filedb and index
- raise coverage of SQL, SQLAlchemy and async SQLAlchemy sources
- coverage round 6 (base85, externalsort, models.auto, schema optimization, Snowball) and bug fixes
- run the NumpyProvider lazy consolidation test, drop an empty placeholder
- characterize French, Finnish, Hungarian, Italian, Spanish Snowball stemmers
- load the stemmer through one helper
- check old pickled stemmers without relying on bound-method internals
- cover all posting formats
- cover SegmentReader and EmptyReader
- cover facets, categorizers and facet maps
- cover syntax tree nodes and operators
- reopen an index with a custom provider after register_safe_module
- assert real paths and exact buckets in facet and syntax tests

### Bug Fixes

- keep search results readable after search()
- one searcher per thread in SearchApplication
- close-safe ThreadLocalSearchers, keep kwargs on reopen
- AndNotMatcher excluded its first document only on equal start ids
- FST cursor skip_to, stale accept values, add_spelling on W3
- keep profiled documents, copy reused tokens, DATETIME branch
- DisjunctionMax and AndMaybe scoring, BitSet and stored column edge cases
- process memory fallbacks; share copy_token
- build registry backends outside the lock; document shared values
- stream Redis clear/stats, type the client, pin redis&lt;9
- DFree, PositionBoostWeighting and Index.asearch
- asearch opens, searches and registers cleanup in one worker call
- CompressedBlockColumn reads, missing docs, iteration; ClampedNumericColumn
- RoaringIdSet add/find/iter, MultiIdSet membership, ReverseIdSet.last
- cdb_hash on bytes, fielded ranges and closest_term
- generic skip_to, insert validation, falsy FST values
- FSA operations on NFAs, dead ends, union and minimize
- SubFile seek-from-end and subset, CompoundStorage repr, OverlayStorage index
- repair legacy W2 codec paths found by new tests
- parquet fallback works with polars and empty files
- fst Cursor.skip_to returns a bool like BaseCursor.skip_to
- spelling suggestions on W2 segments fall back to a term scan
- incremental SQL queries keep working with ORDER BY
- drop unreachable int branch in W2 OLD_NUMERIC
- pass an int to bytes() in FSA path building
- stemmer instances pickled without legacy keep their old stems
- accept Whoosh kwargs in modern analyzers used as schema analyzers
- keep every token in cached and multilingual analyzers
- fix inverted subscript when combining overlapping Characters postings
- use 'other' key for unmatched docs in overlapping QueryFacet and handle missing vectors
- repair GroupNode.apply, node_after off-by-one and ErrorNode without node
- drop stale copies of rejected updates and lock QualityReport
- close inner generators when sync batches or changes stop early
- refuse exclude in contract mode and convert FieldSpec defaults
- list iterable types in the unsupported-type error
- explain three-clause and scaled Or queries correctly
- search a repeated index name only once
- keep auto_discover going when one index fails to open
- read hub weights from one snapshot and key facets by JSON text

### Build System

- refresh uv.lock in the release commit

### Features

- default LibEmbeddingProvider to quantization="auto"
- CacheBackend, MemoryCacheBackend, CacheRegistry and embedding cache
- optional RedisCacheBackend
- version the Snowball ports so existing indexes keep their stems
- align Finnish, Hungarian and Spanish Snowball ports (version 3)
- track stemming-library versions, add snowballstemmer backend
- add a CJK bigram tokenizer and analyzer
- add_document, update_document and delete_document on BatchIndexWriter
- IterableSource and AsyncIterableSource for application-fed rows
- add FieldSpec contracts, schema modes and a quality report
- detect schema drift before an incremental refresh
- add commit() and async single-document writer methods
- explain how a document's score is built
- add MultiIndexSearcher with rank fusion across indexes
- add SearchHub registry with collections and discovery
- explain hits and count facets across indexes
- serve a SearchHub over HTTP with create_hub_app

### Code Refactoring

- share Redis TTL conversion between set and set_many
- use super() for the terms_within fallback


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v7.0.0)

## v6.0.0 (2026-12-10)
**Tag**: `v6.0.0`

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

- **deps**: Pin opentelemetry-api&lt;1.46 in api extra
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

- **deps**: Exiger libembedding-ng>=1.17.3,&lt;2
  ([`d4980ab`](https://github.com/dorel14/whoosh-ng/commit/d4980ab2fb1480696e82d289fea1b127be60030a))

- **deps**: Require libembedding-ng >=2.0,&lt;3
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

### Commits

### Chores

- merge master into dev [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- apply ruff format to sqlite.py
- normaliser les fins de ligne en LF via .gitattributes
- apply pre-commit fixes
- apply pre-commit fixes
- merge master into dev [skip ci]
- declare Apache-2.0 for vendored Snowball stemmers
- ignorer le cache local Serena
- reconcile roadmap statuses and pre-release hygiene
- v6.0.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- clarify batch_size is metadata only (not auto-split)
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- ajouter CLAUDE.md, corriger AGENTS.md et retirer precommit.log
- auto-update llms context files [skip ci]
- CHANGELOG et pièges CI/EOL dans CLAUDE.md
- auto-update llms context files [skip ci]
- CHANGELOG des lots robustesse, packaging et embeddings
- auto-update llms context files [skip ci]
- CHANGELOG de la vague compatibilité, schéma et observabilité
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- extras réels, postgres documenté
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- update French changelog translation [skip ci]
- update French changelog translation [skip ci]
- auto-update llms context files [skip ci]
- add API stability and deprecation policy
- add security guide and refresh migration guide
- pièges et gates à jour
- refer to libembedding-ng in messages and docstrings
- add EN/FR reranking guide
- note that added terms bypass the analyzer
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Bug Fixes

- resolve ruff and pyright errors across tests, benchmark, scripts and stress
- use batch_size to auto-split large batches; count sub-batches correctly
- correct default language assertion in test_set_default
- remove duplicated module-level code block causing ruff F821/F706 in numpy_provider
- remove download=true query param in model URLs; use SchemaDiscovery.from_result_set
- prevent single chunk failure aborting entire batch
- fix remove() zip length bug; restore download=true to satisfy tests
- flush partial batch on commit and defer indexing until embedded
- remove ?download=true suffix from HuggingFace URLs
- remove unused sample_rows to satisfy pyright reportUnusedVariable
- récupérer le diff de PR via l'API GitHub avec l'en-tête diff
- ajouter `embeddings` aux dépendances d'installation
- 🐛 Corriger les références de classe et les chemins d'accès dans les stemmers
- corriger les erreurs pyright restantes dans whoosh_modern et les tests d'analyse
- ajout ignores pyright sur imports privés dans modern_builder
- borner k et ef dans HnswlibProvider.search
- ne plus avaler silencieusement les exceptions
- désérialiser schéma et TOC avec un unpickler restreint
- réparer la découverte des plugins par entry points
- rendre verrous, hooks et registres thread-safe
- conserver les synonymes entre les requêtes
- fiabiliser refresh, lecture du TOC et libération des segments
- importer whoosh_modern sans extras et tester la wheel
- relire les index Whoosh 2.x et bannir pickle de la persistance vectorielle
- LangDetectProvider et PrometheusMiddleware
- baseline de pertinence écrite en LF
- import relatif dans le harnais de pertinence
- reader relit le TOC si un commit concurrent a supprimé un segment
- AsyncWriter ne perd plus les écritures pendant le commit
- float numtype for mixed int/float samples
- pin opentelemetry-api&lt;1.46 in api extra
- drop colliding document cache in BatchAnalyzer
- keep deferred documents' operation and flush on exit
- use restricted unpickler in StructFile.read_pickle
- drop leftovers after commit and report untracked documents
- delegate MiddlewareWriter exit to the inner writer
- harden CacheMiddleware keys, eviction and threading
- silent B after UMB in Double Metaphone and ISRI suffix order
- formats.py et filedb/misc.py via safe_loads
- pyright à 0 warning
- 11 bugs révélés par les tests de couverture
- colonne sans nom refusée dans from_result_set
- type BaseReranker.__enter__ as Self
- guard model indexes and lazy model creation
- reject non-int workers and cache_size with ValueError
- thread-safe encoder loading and clearer input errors
- harden AsyncSQLAlchemySource inputs and watermark
- keep BatchIndexWriter commit-on-exit behaviour
- reject non-bool expand kwarg and log skipped contexts
- sample astream_batches-only sources and cancel writer on failed commit
- decode varint positions whose last byte is "."
- close async iterators only when they support aclose

### Features

- Implement native `VectorSearcher` for cosine similarity search
- improve schema discovery using result-set sampling (robust for JOINs/subqueries); honor sample_size
- authentification et garde-fous pour FastAPI et l admin
- upsert et suppression dans BatchIndexWriter
- exposer les options de libembedding-ng 1.17
- contrat de schéma, conversion des valeurs et détection de dérive
- timeout de recherche et erreurs JSON stables
- option recover pour un TOC corrompu
- field options for from_sample
- make embeddings opt-in in WhooshNGConfig
- declare explicit public API with __all__
- outil de mise à niveau d'index (UPG-1)
- add BaseReranker and LibEmbeddingReranker with HybridSearcher hook
- libembedding worker pool, native cache and auto model
- dictionary, PRF and multi-source query expansion
- CDC change events with soft-delete propagation
- native async SQLAlchemy source (AsyncSQLAlchemySource)
- SPLADE-style sparse retrieval on the inverted index (VEC-4)
- expansion middleware and presets (QE-1)
- ExpansionProfiler for query expansion (QE-4)
- async bridge, aindex and SearchView async API
- use libembedding-ng 2.1 pool options and cached auto selection

### Other

- Revert "docs(batch-writer): clarify batch_size is metadata only (not auto-split)"
- Merge branch 'master' into dev
- style: fix E501 line length violations in benchmark files
- Update src/whoosh_modern/vector/numpy_provider.py
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'chore/production-readiness-p0' into dev
- Merge branch 'fix/p0-plugins-admin-pickle' into dev
- Merge branch 'chore/normalize-line-endings' into dev
- Merge remote-tracking branch 'origin/dev' into dev
- Merge branch 'fix/p0-7-concurrency-and-upsert' into dev
- Merge branch 'feat/phase3-5-robustness-build-vec' into dev
- Merge branch 'feat/wave4-compat-schema-tests' into dev
- Merge branch 'feat/wave5-quality-gates' into dev
- Merge origin/dev into dev
- Merge branch 'feat/wave6-robustness' into dev
- Merge ea476b55350e97089d5c088b7ec82de24b91954d into 1dde45281aae6b81a8376d897c463d62237df7e0
- Merge pull request #464 from dorel14/feat/schema-discovery-field-options
- Merge pull request #463 from dorel14/fix/wave6-followups
- Merge pull request #462 from dorel14/dev
- Merge pull request #465 from dorel14/fix/release-commit-step
- Merge pull request #466 from dorel14/fix/pin-otel-api
- Merge remote-tracking branch 'origin/dev' into fix/batch-analyzer-cache
- Merge remote-tracking branch 'origin/dev' into fix/middleware-writer-buffer
- Merge remote-tracking branch 'origin/dev' into chore/license-apache
- Merge branch 'fix/middleware-writer-buffer' into refactor/middleware-unify
- Merge pull request #467 from dorel14/fix/batch-analyzer-cache
- Merge pull request #470 from dorel14/fix/structfile-restricted-pickle
- Merge pull request #469 from dorel14/chore/license-apache
- Merge branch 'fix/middleware-writer-buffer' into refactor/middleware-unify
- Merge pull request #468 from dorel14/fix/middleware-writer-buffer
- Merge pull request #471 from dorel14/refactor/middleware-unify
- Merge pull request #472 from dorel14/test/offline-config-build
- Merge pull request #473 from dorel14/fix/config-embedding-opt-in
- refactor!: remove dead Whoosh 1.x storage island and vendored pyparsing
- Merge pull request #474 from dorel14/chore/libembedding-2-ci-actions
- Merge pull request #475 from dorel14/docs/api-stability-security
- Merge pull request #476 from dorel14/refactor/remove-dead-code
- Merge pull request #477 from dorel14/test/lang-coverage
- fix(security)!: postings et champs stockés lus via l'unpickler restreint
- Merge pull request #481 from dorel14/ci/macos-matrix
- Merge pull request #478 from dorel14/fix/safe-pickle-codecs
- Merge pull request #480 from dorel14/chore/pyright-claude-md
- Merge pull request #483 from dorel14/fix/bugs-from-coverage
- Merge pull request #479 from dorel14/feat/upgrade-index
- Merge pull request #484 from dorel14/feat/vec5-reranker
- Merge pull request #485 from dorel14/feat/vec236-libembedding-pool
- Merge pull request #486 from dorel14/feat/query-expansion
- Merge pull request #487 from dorel14/feat/cdc-deletions
- Merge remote-tracking branch 'origin/dev' into feat/splade-sparse
- Merge pull request #482 from dorel14/test/coverage-zero-modules
- Merge pull request #488 from dorel14/feat/async-sqlalchemy
- Merge pull request #489 from dorel14/feat/splade-sparse
- Merge pull request #491 from dorel14/feat/qe4-expansion-profiler
- Merge pull request #490 from dorel14/feat/qe1-expansion-middleware
- Merge pull request #492 from dorel14/feat/async-p3p4
- Merge pull request #493 from dorel14/feat/libembedding-2.1
- Merge origin/dev
- Merge pull request #494 from dorel14/chore/roadmap-issues-triage
- Merge pull request #497 from dorel14/fix/positions-decoding
- Merge pull request #499 from dorel14/fix/async-aclose
- Merge pull request #495 from dorel14/dev

### CI/CD

- fetch PR diff via .diff URL to avoid 406
- supprimer ci.yml redondant et durcir le job qualité
- ne publier que depuis un push CI réussi sur master
- gate de régression des micro-benchmarks
- revue par fichiers au lieu du diff complet
- traduction FR déclenchée aussi sur master
- commit version stamps and skip empty docs commit
- move GitHub actions off deprecated Node 20 runtimes
- macOS sur 3.11 et 3.14, annulation des runs de PR obsolètes
- retries avec backoff sur 429/5xx
- backoff plafonné à 60 s avec jitter

### Build System

- exiger libembedding-ng>=1.17.3,&lt;2
- déclarer MIT AND BSD-2-Clause et inclure la notice Whoosh
- couverture réelle et gate fail_under=57
- CHANGELOG.md généré uniquement par semantic-release
- require libembedding-ng >=2.0,&lt;3

### Tests

- tests de fumée pour lovins, paicehusk, isri, phonetic, wordnet
- fixtures d index whoosh-ng 5.3.1, Whoosh 2.7.4 et courant
- harnais de non-régression NDCG/MRR/Recall
- tests par propriétés Hypothesis
- import QueryParser at module level
- keep the SearchApplication build test offline
- raise the coverage gate to 62 %
- cover snowball, isri, dmetaphone and lovins stemmer branches
- modules peu couverts, couverture 65 % -> 69 %

### Code Refactoring

- one cache, one pipeline, honest error handling
- mark BatchAnalyzer cache_size as deprecated
- whoosh.utils déprécié, AsyncWriter documentés


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v6.0.0)

## v5.4.0 (2026-08-15)
**Tag**: `v5.4.0`

_This release is published under the MIT License._

### Bug Fixes

- Resolve CI failures and improve embeddings documentation ([`245424b`](https://github.com/dorel14/whoosh-ng/commit/245424ba09aa4dc7813bf0d4fbf4b598e5963c67))

- Store schema metadata in sidecar file instead of index document ([`aa35288`](https://github.com/dorel14/whoosh-ng/commit/aa35288552003bf2ba39d64f2bccca0cb6090079))

- **embeddings**: Corriger la gestion de la configuration fournisseur vide ([`6b61760`](https://github.com/dorel14/whoosh-ng/commit/6b617602d08c4db4bab306167f1c1dfaa3486ed8))

- **embeddings**: Forward embedding provider to SearchApplication and fix ONNX config wiring ([`9c1f187`](https://github.com/dorel14/whoosh-ng/commit/9c1f187d9aa8538760f2aa1f7409ba68c28a4e84))

### Documentation

- Auto-update llms context files [skip ci] ([`ebaff76`](https://github.com/dorel14/whoosh-ng/commit/ebaff7671d5fc9ebe0c51d9aacf7e794172ccb66))

- Auto-update llms context files [skip ci] ([`b9f88c4`](https://github.com/dorel14/whoosh-ng/commit/b9f88c4b8850b17e05f3bc8b889e57cfc26123dd))

- Auto-update llms context files [skip ci] ([`5963c65`](https://github.com/dorel14/whoosh-ng/commit/5963c65b34daaa41a901d631a1301c932250d7da))

- Update changelog and API docs [skip ci] ([`6050c5c`](https://github.com/dorel14/whoosh-ng/commit/6050c5c8691156821092cec1c62868625294c5d0))

### Features

- **benchmark**: Ajouter les benchmarks langage auto + embedding sur stock Parquet ([`ad68214`](https://github.com/dorel14/whoosh-ng/commit/ad68214ede533f286cac73d8add0ae58ed28f9f7))

- **embeddings**: Ajouter le framework d'embeddings et providers ONNX/FastEmbed ([`b5d97db`](https://github.com/dorel14/whoosh-ng/commit/b5d97dbb13e25046237c42b821d752693ad128b4))

- **embeddings**: Améliorer la configuration ONNX, les benchmarks et la gestion des erreurs ([`d079d08`](https://github.com/dorel14/whoosh-ng/commit/d079d082a93cf2f274230493737c7fb732e67d07))

---

**Detailed Changes**: [v5.3.1...v5.4.0](https://github.com/dorel14/whoosh-ng/compare/v5.3.1...v5.4.0)

### Commits

### Chores

- merge master into dev [skip ci]
- trigger CI re-validation
- v5.4.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Features

- ajouter les benchmarks langage auto + embedding sur stock Parquet
- ajouter le framework d'embeddings et providers ONNX/FastEmbed
- améliorer la configuration ONNX, les benchmarks et la gestion des erreurs

### Code Refactoring

- merge whoosh.utils into whoosh.util and clean up modern modules
- remove dead whoosh_modern/fields.py shim and add VECTOR field type

### Other

- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Update src/whoosh_modern/embeddings/onnx_provider.py
- Update src/whoosh_modern/config/engines/embedding.py
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- .
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge pull request #461 from dorel14/dev

### Bug Fixes

- corriger la gestion de la configuration fournisseur vide
- forward embedding provider to SearchApplication and fix ONNX config wiring
- store schema metadata in sidecar file instead of index document
- resolve CI failures and improve embeddings documentation


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.4.0)

## v5.3.1 (2026-08-13)
**Tag**: `v5.3.1`

_This release is published under the MIT License._

### Bug Fixes

- **linguistics**: Rendre l'import langdetect robuste pour pyright ([`54ab70e`](https://github.com/dorel14/whoosh-ng/commit/54ab70e9247c3ecfdebef592f1107dc794921194))

- **tooling**: Corriger le type:ignore de langdetect pour mypy/pyright ([`e37be1c`](https://github.com/dorel14/whoosh-ng/commit/e37be1ce62ff958011983f8ed3efded56428fda8))

### Documentation

- Update changelog and API docs [skip ci] ([`d884547`](https://github.com/dorel14/whoosh-ng/commit/d884547c17bcaea800e7e2277bcdfc25753ad446))

---

**Detailed Changes**: [v5.3.0...v5.3.1](https://github.com/dorel14/whoosh-ng/compare/v5.3.0...v5.3.1)

### Commits

### Chores

- merge master into dev [skip ci]
- apply pre-commit fixes
- v5.3.1 [skip ci]

### Other

- .
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge pull request #455 from dorel14/dev

### Bug Fixes

- corriger le type:ignore de langdetect pour mypy/pyright
- rendre l'import langdetect robuste pour pyright

### Documentation

- update changelog and API docs [skip ci]


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.3.1)

## v5.3.0 (2026-08-13)
**Tag**: `v5.3.0`

_This release is published under the MIT License._

### Bug Fixes

- **linguistics**: Corriger les défauts signalés par revue et docs ([`ba05a8d`](https://github.com/dorel14/whoosh-ng/commit/ba05a8d5cbdba8d71f39d8e24920d55f77a8eb32))

### Documentation

- Auto-update llms context files [skip ci] ([`4585b5e`](https://github.com/dorel14/whoosh-ng/commit/4585b5eb665c0329c70da0efe5225b859fc14573))

- Auto-update llms context files [skip ci] ([`c897f1f`](https://github.com/dorel14/whoosh-ng/commit/c897f1f0e6c6bbebee46a7672f5ca6d3d6abebf4))

- Auto-update llms context files [skip ci] ([`a65b926`](https://github.com/dorel14/whoosh-ng/commit/a65b926027472d65244c76f250833af27c4bb8e5))

- Auto-update llms context files [skip ci] ([`4911cf5`](https://github.com/dorel14/whoosh-ng/commit/4911cf57abc555eadfa47cf962943b321fb2457a))

- Auto-update llms context files [skip ci] ([`8605b34`](https://github.com/dorel14/whoosh-ng/commit/8605b344f85f3e40dec93c9f9c7d04e7c10fd9f6))

- Auto-update llms context files [skip ci] ([`8c88da5`](https://github.com/dorel14/whoosh-ng/commit/8c88da5d29097f8a4ee6a9c47ffcc5afdcf2ff55))

- Update changelog and API docs [skip ci] ([`ae57714`](https://github.com/dorel14/whoosh-ng/commit/ae57714558186480f0f15e4aa21e093c61c166bd))

- **config**: Corriger l'exemple ConfigEngine.build() ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`f09d6da`](https://github.com/dorel14/whoosh-ng/commit/f09d6dac72482868275ad581046909a5b4169885))

- **documentation**: Mettre à jour la documentation pour le renommage en whoosh-ng ([`ec35fbd`](https://github.com/dorel14/whoosh-ng/commit/ec35fbd5182dc0c01e5888d7285f62be8c21a262))

- **linguistics**: Documenter la détection automatique de langue et l'indexation multilingue ([`f86a17b`](https://github.com/dorel14/whoosh-ng/commit/f86a17bd7820a2e5a3f99fc8a8516c4b9b460a18))

- **website**: Restructurer la documentation et déplacer les fonctionnalités classiques vers Core ([`54fb1f6`](https://github.com/dorel14/whoosh-ng/commit/54fb1f61f81b441febda3a0ecfce3fef8edb400f))

### Features

- **analysis**: Add EPIC 5.6 Modern N-Gram Framework Sprint NGRAM-1 ([#440](https://github.com/dorel14/whoosh-ng/pull/440), [`c634718`](https://github.com/dorel14/whoosh-ng/commit/c6347184bb2b6d307da5008c1edf4850eab88d0b))

- **api**: Exposer les nouvelles fonctionnalités pour la version 5.1.0 ([`e306236`](https://github.com/dorel14/whoosh-ng/commit/e306236a71fdcd5f018d9af10cf923398ed852c1))

- **linguistics**: Add language auto-detection for multilingual indexing ([#434](https://github.com/dorel14/whoosh-ng/pull/434), [`a91d6bf`](https://github.com/dorel14/whoosh-ng/commit/a91d6bf59b8faae98fe80aa4d6c5ac4e0813ec0e))

- **linguistics**: Add language auto-detection in SearchApplication ([#435](https://github.com/dorel14/whoosh-ng/pull/435), [`99f4290`](https://github.com/dorel14/whoosh-ng/commit/99f42904e302191de630cfdefe8eec6f5a8b50ca))

- **linguistics**: Add Wiktionary dictionary indexer (#429 #432) ([`726542d`](https://github.com/dorel14/whoosh-ng/commit/726542dd4bf8e79d35dadb36e126f1973207a8b4))

- **linguistics**: Add Wiktionary synonym provider (#425 #426 #427) ([`2961b93`](https://github.com/dorel14/whoosh-ng/commit/2961b93726cf1792faf89b293f2439c5c92e7ee6))

- **linguistics**: Integrate Wiktionary indexer with SearchApplication ([#433](https://github.com/dorel14/whoosh-ng/pull/433), [`f201f5c`](https://github.com/dorel14/whoosh-ng/commit/f201f5c37608df75dc79be5b2526fb71fa45ed36))

- **vector**: Add HnswlibProvider for EPIC 9 Sprint VEC-1 ([#406](https://github.com/dorel14/whoosh-ng/pull/406), [`cd590d4`](https://github.com/dorel14/whoosh-ng/commit/cd590d4601e5c238385be6fe693ee22ebe4a0912))

- **vector,embeddings,config**: Add HnswlibProvider, EmbeddingProvider, ConfigEngine extensions (#406 #407) ([`03a15aa`](https://github.com/dorel14/whoosh-ng/commit/03a15aabcb32822a71635a17b99e9c9545e07962))

---

**Detailed Changes**: [v5.2.0...v5.3.0](https://github.com/dorel14/whoosh-ng/compare/v5.2.0...v5.3.0)

### Commits

### Chores

- merge master into dev [skip ci]
- améliorer la qualité du code et nettoyer la configuration
- v5.3.0 [skip ci]

### Documentation

- update changelog and API docs [skip ci]
- corriger l'exemple ConfigEngine.build() (#422)
- auto-update llms context files [skip ci]
- restructurer la documentation et déplacer les fonctionnalités classiques vers Core
- auto-update llms context files [skip ci]
- documenter la détection automatique de langue et l'indexation multilingue
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]
- mettre à jour la documentation pour le renommage en whoosh-ng
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Features

- add Wiktionary synonym provider (#425 #426 #427)
- add Wiktionary dictionary indexer (#429 #432)
- integrate Wiktionary indexer with SearchApplication (#433)
- add language auto-detection for multilingual indexing (#434)
- add language auto-detection in SearchApplication (#435)
- add HnswlibProvider for EPIC 9 Sprint VEC-1 (#406)
- add HnswlibProvider, EmbeddingProvider, ConfigEngine extensions (#406 #407)
- add EPIC 5.6 Modern N-Gram Framework Sprint NGRAM-1 (#440)
- exposer les nouvelles fonctionnalités pour la version 5.1.0

### Other

- eat(linguistics): complete EPIC 6.7 Language Auto-Detection & Multilingual Indexing (#430)
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge pull request #454 from dorel14/dev

### Code Refactoring

- améliorer le typage et nettoyer les imports

### Bug Fixes

- corriger les défauts signalés par revue et docs


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.3.0)

## v5.2.0 (2026-08-12)
**Tag**: `v5.2.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **config**: Corriger le passage de booléen à StandardAnalyzer.stoplist ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`7c3649c`](https://github.com/dorel14/whoosh-ng/commit/7c3649c268d0551793c52f5855b6f1b7cab06a01))

- **config**: Corriger les bugs et améliorer les tests et la documentation ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`377a531`](https://github.com/dorel14/whoosh-ng/commit/377a531a9e20c7534bb8c54803fd91910b8e2323))

- **config**: Corriger pyright, unused imports et StandardAnalyzer.stoplist ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`10192bb`](https://github.com/dorel14/whoosh-ng/commit/10192bbd8c7824c3ccd89807c5bc6699c52a29b7))

### Documentation

- Auto-update llms context files [skip ci] ([`d188581`](https://github.com/dorel14/whoosh-ng/commit/d188581f5ca7fd71182ac26f71d06e0d045c2f0f))

- Auto-update llms context files [skip ci] ([`599c979`](https://github.com/dorel14/whoosh-ng/commit/599c979675149203172e73efa587578ffa4dab4f))

- Auto-update llms context files [skip ci] ([`7405bd0`](https://github.com/dorel14/whoosh-ng/commit/7405bd03e8445f547830b461de274d1f73a84cb9))

- Update changelog and API docs [skip ci] ([`9bc3cfd`](https://github.com/dorel14/whoosh-ng/commit/9bc3cfd033c2999aa6dd73ff15bc992c9883dccf))

- Update changelog and API docs [skip ci] ([`2920f65`](https://github.com/dorel14/whoosh-ng/commit/2920f653921efae2075911bd0f9c9a3de43c6808))

- Update changelog and API docs [skip ci] ([`dc32e6f`](https://github.com/dorel14/whoosh-ng/commit/dc32e6fb7b16659c2757ce86ed38c6ee43b8b9df))

### Features

- **config**: Add ConfigEngine sub-engines for Sprint CFG-1 ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`47c59b4`](https://github.com/dorel14/whoosh-ng/commit/47c59b4d0d66f2105de4de3e0dee5501133ff96e))

- **config**: Add ConfigEngine.build() orchestration for Sprint CFG-1 ([#422](https://github.com/dorel14/whoosh-ng/pull/422), [`1329b42`](https://github.com/dorel14/whoosh-ng/commit/1329b4296a35e2b115580bcad95ac83a394e8911))

- **config**: Ajouter la mise en cache et valider les sources de données ([`add4bb8`](https://github.com/dorel14/whoosh-ng/commit/add4bb8cc4b8d7fcaf4ed06b5c20b93bd3fa312c))

---

**Detailed Changes**: [v5.1.0...v5.2.0](https://github.com/dorel14/whoosh-ng/compare/v5.1.0...v5.2.0)

### Commits

### Chores

- merge master into dev [skip ci]
- synchronize version from pyproject.toml [skip ci]
- merge master into dev [skip ci]
- merge master into dev [skip ci]
- merge master into dev [skip ci]
- synchronize version from pyproject.toml [skip ci]
- apply pre-commit fixes
- v5.2.0 [skip ci]

### Other

- Delete LICENSE_OLD.txt
- Add MIT License to the project
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge pull request #424 from dorel14/dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- style(codebase): uniformiser le formatage du code et améliorer la lisibilité
- .
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- .
- Merge pull request #428 from dorel14/dev

### CI/CD

- restructurer la génération du changelog et simplifier Pages
- documenter le jeton GH_TOKEN et ajouter pydoctor
- documenter le jeton GH_TOKEN et ajouter pydoctor (#422)
- ajouter pydoctor, documenter GH_TOKEN et ignorer les benchmarks JSON (#422)
- factoriser should_release et rendre l'i18n dynamique (#422)

### Documentation

- auto-update llms context files [skip ci]
- update changelog and API docs [skip ci]
- update changelog and API docs [skip ci]
- update changelog and API docs [skip ci]
- auto-update llms context files [skip ci]
- auto-update llms context files [skip ci]

### Code Refactoring

- restructurer la chaîne de déploiement et supprimer les workflows obsolètes
- supprimer le benchmark stemmer français et moderniser les chemins

### Features

- add ConfigEngine sub-engines for Sprint CFG-1 (#422)
- add ConfigEngine.build() orchestration for Sprint CFG-1 (#422)
- ajouter la mise en cache et valider les sources de données

### Bug Fixes

- corriger le passage de booléen à StandardAnalyzer.stoplist (#422)
- corriger les bugs et améliorer les tests et la documentation (#422)
- corriger pyright, unused imports et StandardAnalyzer.stoplist (#422)


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.2.0)

## v5.1.0 (2026-08-11)
**Tag**: `v5.1.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **config,linguistics**: Resolve mypy/pyright issues in config loader and yaml provider ([`3f59f96`](https://github.com/dorel14/whoosh-ng/commit/3f59f9607398547225b090a2eddc0fc7e1f62efd))

- **fastapi**: Correct WebSocket autocomplete test assertion ([`b9b1d57`](https://github.com/dorel14/whoosh-ng/commit/b9b1d57524b6f121bff60833c6b5563264bc4152))

- **storage**: Validate SnapshotStorage key before remote read ([`3ec0b43`](https://github.com/dorel14/whoosh-ng/commit/3ec0b43120e05578a4191d25e0d66b10ab06b914))

- **tests**: Import CoreStorageAdapter in test_storage_providers.py ([`18484b0`](https://github.com/dorel14/whoosh-ng/commit/18484b00c2e3f66e1baab76349d28694a3fde45a))

### Documentation

- Add Configuration Engine docs, update CHANGELOG, FastAPI WebSocket, CoreStorageAdapter, and SnapshotStorage fix ([`5e8ec4a`](https://github.com/dorel14/whoosh-ng/commit/5e8ec4ae49aaa64d66c554751f7cd67d9ca37f31))

- Auto-update llms context files ([`916bb34`](https://github.com/dorel14/whoosh-ng/commit/916bb34e16c4b5adf7cf6cc7a1449864db60873a))

- Auto-update llms context files ([`5b6b9a6`](https://github.com/dorel14/whoosh-ng/commit/5b6b9a63346559febe51c16a23bbe1602188a2c2))

- Auto-update llms context files ([`25f4477`](https://github.com/dorel14/whoosh-ng/commit/25f4477091e5506c58bfe6787e2fa7a6fcc22943))

- Auto-update llms context files [skip ci] ([`127bc4a`](https://github.com/dorel14/whoosh-ng/commit/127bc4aa3277c109f73d932e878be90807c4aafc))

- **config**: Clarify list merge behavior, refactor PyYAML import, document pre-push hook rationale ([`3d122d5`](https://github.com/dorel14/whoosh-ng/commit/3d122d58b85d10b85bf079ad9d3d15acdeab09e2))

- **config**: Clarify list merge rationale and make unsupported format error dynamic ([`25076b6`](https://github.com/dorel14/whoosh-ng/commit/25076b61ab91df44cd81327bf827732325fc1aab))

- **fastapi,config**: Clarify optional FastAPI dependency and warn on list merge behavior ([`e917567`](https://github.com/dorel14/whoosh-ng/commit/e917567509d1b1d84bb27b7ceb75b1b8c15941a6))

### Features

- Add PyYAML extra, make WebSocket limit configurable, validate ConfigEngine priority ([`5fb4a38`](https://github.com/dorel14/whoosh-ng/commit/5fb4a382ccda5e6408ec93ce1e6e2efa8fd583d7))

- **config**: Implement Configuration Engine core with Pydantic models, YAML/JSON loader, and hierarchical merging ([`de7bbca`](https://github.com/dorel14/whoosh-ng/commit/de7bbcadd384391adef090f1944865490b93d8fe))

- **fastapi**: Make WebSocket limit configurable and run autocomplete off the event loop ([`c538ea6`](https://github.com/dorel14/whoosh-ng/commit/c538ea6af2195bd292035c5de3e520577f090bc4))

- **storage**: Add CoreStorageAdapter wrapping core FileStorage for SyncStorageProvider ([`52ab7e6`](https://github.com/dorel14/whoosh-ng/commit/52ab7e614de1f92a7ac8d7afbf95bbc52aaba0e2))

- **website**: Ajouter les fichiers de configuration du site statique ([`103fcff`](https://github.com/dorel14/whoosh-ng/commit/103fcff73199a4e8e126f7f887d0f31bcd003999))

---

**Detailed Changes**: [v5.0.0...v5.1.0](https://github.com/dorel14/whoosh-ng/compare/v5.0.0...v5.1.0)

### Commits

### Code Refactoring

- Sprint D cleanup + P1-1/P3 dedup fixes
- improve WebSocket error handling and document list merge behavior

### Features

- add CoreStorageAdapter wrapping core FileStorage for SyncStorageProvider
- implement Configuration Engine core with Pydantic models, YAML/JSON loader, and hierarchical merging
- ajouter les fichiers de configuration du site statique
- add PyYAML extra, make WebSocket limit configurable, validate ConfigEngine priority
- make WebSocket limit configurable and run autocomplete off the event loop

### Bug Fixes

- correct WebSocket autocomplete test assertion
- validate SnapshotStorage key before remote read
- import CoreStorageAdapter in test_storage_providers.py
- resolve mypy/pyright issues in config loader and yaml provider

### Other

- .
- Rename LICENSE.txt to LICENSE_OLD.txt
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge pull request #418 from dorel14/dev

### Chores

- merge master into dev [skip ci]
- synchronize version from pyproject.toml [skip ci]
- apply pre-commit fixes
- apply pre-commit fixes
- v5.1.0 [skip ci]

### Documentation

- add Configuration Engine docs, update CHANGELOG, FastAPI WebSocket, CoreStorageAdapter, and SnapshotStorage fix
- auto-update llms context files
- auto-update llms context files
- clarify list merge behavior, refactor PyYAML import, document pre-push hook rationale
- auto-update llms context files
- clarify list merge rationale and make unsupported format error dynamic
- clarify optional FastAPI dependency and warn on list merge behavior
- auto-update llms context files [skip ci]

### CI/CD

- regenerate LLM context files only on documentation changes


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.1.0)

## v5.0.0 (2026-08-11)
**Tag**: `v5.0.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Ensure git push runs even when pre-commit commit is a no-op ([`b4fa710`](https://github.com/dorel14/whoosh-ng/commit/b4fa710bfb979a764373b1b9dc67e60f0a84ff0e))

- **ci**: Restore || true suppression for git pull --rebase in test workflow ([`6b8ae46`](https://github.com/dorel14/whoosh-ng/commit/6b8ae46f08908aa132b55261643589993de11ba9))

- **indexing**: Avoid NameError when ix.writer() fails in ParallelIndexBuilder ([`b629fed`](https://github.com/dorel14/whoosh-ng/commit/b629feda7398ece400636ef1ab7bf1df742c4255))

- **linguistics**: Restore constructor-style calls for language analyzers ([`8307731`](https://github.com/dorel14/whoosh-ng/commit/8307731b5958654307f6014743fe1e39700ba547))

- **s3**: Corriger l'ordre de validation des chemins dans SnapshotStorage ([`4fdf384`](https://github.com/dorel14/whoosh-ng/commit/4fdf384158249d66937f16976307db01f232ddf0))

- **storage**: Sanitize S3 keys in SnapshotStorage.read to prevent path traversal ([`b57b00d`](https://github.com/dorel14/whoosh-ng/commit/b57b00d84e2adc8d73e83a93bdc9813eeeff69bf))

### Documentation

- Auto-update llms context files ([`6318ddd`](https://github.com/dorel14/whoosh-ng/commit/6318dddda1db67f1d9ffc1492038340eafd2b62e))

- Auto-update llms context files ([`eb618ab`](https://github.com/dorel14/whoosh-ng/commit/eb618ab65aceb212b417a09d5c2ca74e3296bd0d))

### Features

- **workflows**: Amélioration des workflows CI et ajout de la section LLM Context ([`359e19a`](https://github.com/dorel14/whoosh-ng/commit/359e19a79002a1b67ea8faeef868a0cbe877612b))

---

**Detailed Changes**: [v4.3.0...v5.0.0](https://github.com/dorel14/whoosh-ng/compare/v4.3.0...v5.0.0)

### Commits

### Other

- Merge pull request #15 from dorel14/master
- Merge branch 'master' into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'master' into feat/last_updates
- Merge pull request #417 from dorel14/feat/last_updates

### Documentation

- auto-update llms context files
- rename sprint-c/d docs, add provider-integration guide, sync website docs
- auto-update llms context files
- auto-update llms context files
- auto-update llms context files
- auto-update llms context files

### Chores

- synchronize version from pyproject.toml [skip ci]
- synchronize version from pyproject.toml [skip ci]
- apply pre-commit fixes
- synchronize version from pyproject.toml [skip ci]
- v5.0.0 [skip ci]

### Code Refactoring

- modernisation architecturale et unification sur les composants core
- améliorations de la sécurité S3 et du typage statique

### CI/CD

- ajout de la détection des doublons de code

### Bug Fixes

- sanitize S3 keys in SnapshotStorage.read to prevent path traversal
- restore constructor-style calls for language analyzers
- corriger l'ordre de validation des chemins dans SnapshotStorage
- ensure git push runs even when pre-commit commit is a no-op
- restore || true suppression for git pull --rebase in test workflow
- avoid NameError when ix.writer() fails in ParallelIndexBuilder

### Features

- amélioration des workflows CI et ajout de la section LLM Context


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v5.0.0)

## v4.3.0 (2026-08-09)
**Tag**: `v4.3.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- Add actions: read permission to workflow_run triggers ([`d1cb49c`](https://github.com/dorel14/whoosh-ng/commit/d1cb49c7d5d84b4d790090d8b24250bb0bf5791b))

- Normalize line endings to LF in workflow files ([`d68513b`](https://github.com/dorel14/whoosh-ng/commit/d68513b84b97115f1708412e731c6bfcc7a2b6b1))

- Use repository_dispatch instead of workflow_run for Pages trigger ([`c601ccb`](https://github.com/dorel14/whoosh-ng/commit/c601ccbc6469b4048083ab71c334f937422b2b2f))

- **pages**: Ensure Pages deploys on all master pushes + changelog sidebar fix ([`d5d297f`](https://github.com/dorel14/whoosh-ng/commit/d5d297f17ef941e5575f7f0ac7f5c99d0c188f76))

### Features

- **website**: Ajouter des sidebars dédiées et refondre la page de référence API ([`a69d3c9`](https://github.com/dorel14/whoosh-ng/commit/a69d3c9c9093fa78c246010f79d751ad36c8b9b0))

- **website**: Ajouter des sidebars dédiées par section de documentation ([`ffaf1a9`](https://github.com/dorel14/whoosh-ng/commit/ffaf1a969c53c80fa2d968f5f733b40ae9e2cc00))

---

**Detailed Changes**: [v4.2.3...v4.3.0](https://github.com/dorel14/whoosh-ng/compare/v4.2.3...v4.3.0)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- synchronize version from pyproject.toml [skip ci]
- apply pre-commit fixes
- synchronize version from pyproject.toml [skip ci]
- v4.3.0 [skip ci]

### CI/CD

- restructurer la chaîne de déploiement CI/CD et optimiser les workflows
- ajouter des garde-fous et corriger le script de synchronisation de version
- améliorer la logique de déclenchement du déploiement GitHub Pages
- ajouter un déclenchement push pour les modifications de documentation

### Other

- Merge branch 'master' of https://github.com/dorel14/whoosh-ng

### Features

- ajouter des sidebars dédiées par section de documentation
- ajouter des sidebars dédiées et refondre la page de référence API

### Code Refactoring

- simplifier la configuration des sidebars

### Bug Fixes

- normalize line endings to LF in workflow files
- ensure Pages deploys on all master pushes + changelog sidebar fix
- add actions: read permission to workflow_run triggers
- use repository_dispatch instead of workflow_run for Pages trigger


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.3.0)

## v4.2.3 (2026-08-08)
**Tag**: `v4.2.3`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Add concurrency groups to prevent workflow race conditions ([`76e38f0`](https://github.com/dorel14/whoosh-ng/commit/76e38f03045d19b8d8032f066432af4e9d17d133))

---

**Detailed Changes**: [v4.2.2...v4.2.3](https://github.com/dorel14/whoosh-ng/compare/v4.2.2...v4.2.3)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- sync version to 4.2.1 [skip ci]
- v4.2.3 [skip ci]

### Other

- Merge: resolve sync-version conflicts (CI and local generated same changes)

### Bug Fixes

- add concurrency groups to prevent workflow race conditions


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.2.3)

## v4.2.2 (2026-08-08)
**Tag**: `v4.2.2`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Fix changelog workflow detached HEAD ([`db4b78e`](https://github.com/dorel14/whoosh-ng/commit/db4b78e6dc51a0e10fde48fd93eb2ce5d1dbecd0))

---

**Detailed Changes**: [v4.2.1...v4.2.2](https://github.com/dorel14/whoosh-ng/compare/v4.2.1...v4.2.2)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- v4.2.2 [skip ci]

### Bug Fixes

- fix changelog workflow detached HEAD


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.2.2)

## v4.2.1 (2026-08-07)
**Tag**: `v4.2.1`

_This release is published under the BSD-2-Clause License._

---

**Detailed Changes**: [v4.2.0...v4.2.1](https://github.com/dorel14/whoosh-ng/compare/v4.2.0...v4.2.1)

### Commits

### Bug Fixes

- fix sync-changelog.yml YAML syntax error

### Other

- Merge branch 'master' of https://github.com/dorel14/whoosh-ng
- i18n(fr): translate nested.md, storage-providers.md, stemming.md, ngrams.md, glossary.md

### Chores

- synchronize version to 4.2.0 [skip ci]
- synchronize version from pyproject.toml [skip ci]
- v4.2.1 [skip ci]


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.2.1)

## v4.2.0 (2026-08-07)
**Tag**: `v4.2.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Fix changelog workflow typo and pages.yml checkout depth ([`d88b82b`](https://github.com/dorel14/whoosh-ng/commit/d88b82b68f7ea2ed28c4530cbda1ecad77308acf))

### Features

- **docs**: Enable dark theme by default and remove edit button ([`2c3d98b`](https://github.com/dorel14/whoosh-ng/commit/2c3d98b27087125073729505cba156d1c2578d66))

---

**Detailed Changes**: [v4.1.0...v4.2.0](https://github.com/dorel14/whoosh-ng/compare/v4.1.0...v4.2.0)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- v4.2.0 [skip ci]

### Features

- enable dark theme by default and remove edit button

### Bug Fixes

- fix changelog workflow typo and pages.yml checkout depth


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.2.0)

## v4.1.0 (2026-08-07)
**Tag**: `v4.1.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Fix broken workflows and Docusaurus build errors after migration ([`0e86e6c`](https://github.com/dorel14/whoosh-ng/commit/0e86e6c51e3d41fec984f0f79a4457e9d5d0b1ef))

- **ci**: Fix sync_version.py NameError and missing imports ([`f809f56`](https://github.com/dorel14/whoosh-ng/commit/f809f563851b102c7220cec0371c560191bdb217))

### Features

- **docs**: Migrate Jekyll/Just the Docs to Docusaurus v3 ([`7e70791`](https://github.com/dorel14/whoosh-ng/commit/7e70791d23fb0f3097e3603ba0ff3fa5c8d822c2))

---

**Detailed Changes**: [v4.0.1...v4.1.0](https://github.com/dorel14/whoosh-ng/compare/v4.0.1...v4.1.0)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- v4.1.0 [skip ci]

### Features

- migrate Jekyll/Just the Docs to Docusaurus v3

### Bug Fixes

- fix broken workflows and Docusaurus build errors after migration
- fix sync_version.py NameError and missing imports


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.1.0)

## v4.0.1 (2026-08-07)
**Tag**: `v4.0.1`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **pages**: Pointer Bundler sur docs/Gemfile via BUNDLE_GEMFILE ([`0f3a8f1`](https://github.com/dorel14/whoosh-ng/commit/0f3a8f11087c5df910d1762f31ae1cee4017ed31))

---

**Detailed Changes**: [v4.0.0...v4.0.1](https://github.com/dorel14/whoosh-ng/compare/v4.0.0...v4.0.1)

### Commits

### Chores

- synchronize version from pyproject.toml [skip ci]
- v4.0.1 [skip ci]

### Bug Fixes

- pointer Bundler sur docs/Gemfile via BUNDLE_GEMFILE


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.0.1)

## v4.0.0 (2026-08-07)
**Tag**: `v4.0.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- **ci**: Corriger les erreurs de lint, mypy et pyright ([`4283355`](https://github.com/dorel14/whoosh-ng/commit/428335590e641870f6bc399b241b453745e4b9a3))

---

**Detailed Changes**: [v3.0.0...v4.0.0](https://github.com/dorel14/whoosh-ng/compare/v3.0.0...v4.0.0)

### Commits

### Features

- restructurer le système de middleware et étendre PluginManager
- ajouter le module linguistics avec analyseurs multilingues
- add asearch/awriter bridges and AsyncFileStorage
- enhance FastAPI models and Admin Studio modules
- add SearchApplication and FileStorage exports
- add S3Storage, HybridStorage, AsyncHybridStorage
- add SnapshotStorage, CachedObjectStorage alias, and Phase 3 roadmap
- publier la version 3.0.0 et ajouter la documentation LLM

### Documentation

- ajouter les guides Whoosh-NG 2.0 et ajuster la configuration de release
- add Gemfile.lock for reproducible Jekyll build and fix French index permalinks
- add S3 storage benchmarks and documentation
- auto-update llms context files

### Chores

- restructurer les workflows CI/CD et nettoyer le code
- apply pre-commit fixes
- v4.0.0 [skip ci]

### Other

- Merge branch 'master' into dev
- Merge pull request #14 from dorel14/dev

### Bug Fixes

- corriger les erreurs de lint, mypy et pyright


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v4.0.0)

## v3.0.0 (2026-08-06)
**Tag**: `v3.0.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- Ajouter reportAssignmentType en warning dans pyrightconfig.json ([`3259c76`](https://github.com/dorel14/whoosh-ng/commit/3259c76660a4f99135a8cda1ac26baa3f642a873))

- Corriger docstring PathTokenizer et restaurer Literal pour engine ([`b90222e`](https://github.com/dorel14/whoosh-ng/commit/b90222e5962671dfb20f496d396f546f33c95747))

- Mapper engine pyarrow vers auto pour pandas et exclure tests/ de mypy ([`dadeb91`](https://github.com/dorel14/whoosh-ng/commit/dadeb91cffd9462d0c5c2aff77fd36f4cbac8f4a))

- Ne pas yield de token vide dans RegexTokenizer gaps=True ([`6385a24`](https://github.com/dorel14/whoosh-ng/commit/6385a24cb048777aef9cc5d2bad46f2e5d2e5dfa))

- Remove unreachable dead code after build() return in parallel_builder ([`c2e03c9`](https://github.com/dorel14/whoosh-ng/commit/c2e03c97bda6ac61d78c38c6ac3ad37df4f9345a))

- Rendre test_buffered_threads deterministe en couverture des valeurs ([`77a66f6`](https://github.com/dorel14/whoosh-ng/commit/77a66f6320f9ff7bfe8a1c787c52d1bb0e3cf0d6))

- Resolve mypy errors in CI (parquet, tortoise, hnswlib) ([`514f1f6`](https://github.com/dorel14/whoosh-ng/commit/514f1f62d55edd92633654e0096caf920a9ff3a6))

- Réintégrer assert segment_reader is not None après merge distant ([`c42b065`](https://github.com/dorel14/whoosh-ng/commit/c42b065355bb0004094223748a7c9b6eca810405))

- Résoudre les erreurs pyright dans pre-commit (Token typing, reportAttributeAccessIssue) ([`eff5adf`](https://github.com/dorel14/whoosh-ng/commit/eff5adf55cbbae6169bf2efacc76fddacc1891dd))

- Résoudre les erreurs pyright reportOptionalMemberAccess et reportAssignmentType ([`572529e`](https://github.com/dorel14/whoosh-ng/commit/572529e1fb7f0828f3729ed7920e219a71df139c))

- Supprimer cast redondant et ajouter reportAssignmentType en warning ([`0834923`](https://github.com/dorel14/whoosh-ng/commit/0834923f185a4fb62ded3e5020ea6d36b90bfc42))

- **analysis**: Corriger l'indentation du RegexTokenizer et ajuster les annotations de type ([`69e9ad8`](https://github.com/dorel14/whoosh-ng/commit/69e9ad815192ed9113acea4075e21eaf9e514f8d))

- **deps**: Retirer les modules obsolètes des exclusions mypy ([`f53e157`](https://github.com/dorel14/whoosh-ng/commit/f53e15729647ac7473066f193a33fcbfb2a3dce0))

- **indexing**: Close segment_ix in ParallelIndexBuilder to prevent fd leak ([`bad2928`](https://github.com/dorel14/whoosh-ng/commit/bad2928155d424e19de24e5b00822831695e7449))

- **indexing**: Corriger les fuites de handles et erreurs de nettoyage sous Windows ([`3cb85c7`](https://github.com/dorel14/whoosh-ng/commit/3cb85c7d9f80eccdbb5d2225d270d9f4c15b79bd))

- **indexing**: Merge parallel worker segments into main index ([`6f18248`](https://github.com/dorel14/whoosh-ng/commit/6f182488b18aedaceaf4c886b1b0d87eadc02a99))

- **indexing**: Merge worker segments into main index in ParallelIndexBuilder ([`27b0541`](https://github.com/dorel14/whoosh-ng/commit/27b054140d1a99228a804b75a1d4efd3e4f300ce))

- **mypy**: Restore ignore_missing_imports for pytest, peewee, httpx, re2, psutil ([`699ee4f`](https://github.com/dorel14/whoosh-ng/commit/699ee4f2fb3007012913d5970376f97fc99a0296))

- **profiling**: Add segment_write() and sibling step context managers to CommitProfilerV2 ([`599b650`](https://github.com/dorel14/whoosh-ng/commit/599b6507149332b3e0522b753e547bae718b468e))

- **profiling**: Implement SegmentProfiler to resolve NameError in benchmark.py ([`1b03b3a`](https://github.com/dorel14/whoosh-ng/commit/1b03b3ae7fbc3d03c7223ab4f7759eb500c9c8bf))

### Documentation

- Auto-update llms context files ([`5cca243`](https://github.com/dorel14/whoosh-ng/commit/5cca243cba55d49836e89793af3ac126815b862c))

- Auto-update llms context files ([`55825c1`](https://github.com/dorel14/whoosh-ng/commit/55825c15502f0b15041aec9ac15d7f9c4bc23e6c))

- Auto-update llms context files ([`c0d74a4`](https://github.com/dorel14/whoosh-ng/commit/c0d74a4cda58a44898a0b3f67fdc009fefa565fe))

- Restructurer la documentation et ajouter les pages API et guides ([`4e9b1e2`](https://github.com/dorel14/whoosh-ng/commit/4e9b1e2ce8a494c66f1725cec3b03e5025643e8d))

- **guides**: Ajouter le guide d'indexation moderne et mettre à jour les index de documentation ([`9fbc4ff`](https://github.com/dorel14/whoosh-ng/commit/9fbc4ff41dafc184219f0b4f1da3ee4f3e0ecb71))

### Features

- Ajouter FastCSVSource, indexation par lots, infrastructure de profiling et optimisations du cœur ([`fc63f9c`](https://github.com/dorel14/whoosh-ng/commit/fc63f9c890155fa9ce0b25c03e9db733eb7f0139))

- **analysis**: Ajouter le système de stemmers, FastCSVSource et l'infrastructure de profiling des performances ([`a077319`](https://github.com/dorel14/whoosh-ng/commit/a077319a8fc7435ef283b5c2b5402538c6550819))

- **core**: Ajouter CacheMiddleware et ObservableDataSource ([`508589a`](https://github.com/dorel14/whoosh-ng/commit/508589a8c86c7d1eadeb6ffd044a340fe84363be))

- **data-sources**: Ajouter les sources de données et le pooling de connexions ([`51805d4`](https://github.com/dorel14/whoosh-ng/commit/51805d4c08109b78704f6938deb4c135f57b0674))

- **data-sources**: Améliorer la robustesse et la validation des sources de données ([`35281b5`](https://github.com/dorel14/whoosh-ng/commit/35281b534865111e30d0d1195c492d72b8769e75))

- **profiling**: Ajouter les groupes d'options profiling et fast-stemming, stream_batches et restructurer les chemins d'import des sources de données ([`152e9c4`](https://github.com/dorel14/whoosh-ng/commit/152e9c44b68380a9d238489a29ebfd52e28f97a9))

---

**Detailed Changes**: [v2.0.0...v3.0.0](https://github.com/dorel14/whoosh-ng/compare/v2.0.0...v3.0.0)

### Commits

### Other

- Remove workflows permission from test.yml
- Revise README for version 2.0.0 updates
- Merge pull request #12 from dorel14/master
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Potential fix for pull request finding 'CodeQL / Workflow does not contain permissions'
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- .
- Update src/whoosh_modern/indexing/parallel_builder.py
- codec/base: restore missing out-of-order term check in add_postings
- Update src/whoosh_modern/profiling/segment_profiler.py
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge c42b065355bb0004094223748a7c9b6eca810405 into 9988770df03a2d255a21b74843772776dbbf998a
- Merge pull request #13 from dorel14/dev
- Update commit_parser_options in pyproject.toml
- Add files via upload

### Build System

- automatiser la synchronisation de la version entre les fichiers du projet

### Chores

- apply pre-commit fixes
- simplifier la configuration type-checking et retirer les dépendances inutilisées
- apply pre-commit fixes
- apply pre-commit fixes
- trigger pre-commit workflow
- v3.0.0 [skip ci]

### Features

- ajouter CacheMiddleware et ObservableDataSource
- ajouter les sources de données et le pooling de connexions
- ajouter FastCSVSource, indexation par lots, infrastructure de profiling et optimisations du cœur
- ajouter le système de stemmers, FastCSVSource et l'infrastructure de profiling des performances
- ajouter les groupes d'options profiling et fast-stemming, stream_batches et restructurer les chemins d'import des sources de données
- améliorer la robustesse et la validation des sources de données

### Code Refactoring

- simplifier les expressions multi-lignes et optimiser Token avec __slots__
- nettoyer les annotations de type et supprimer les dépendances inutilisées

### Documentation

- auto-update llms context files
- restructurer la documentation et ajouter les pages API et guides
- auto-update llms context files
- ajouter le guide d'indexation moderne et mettre à jour les index de documentation
- auto-update llms context files

### Bug Fixes

- corriger l'indentation du RegexTokenizer et ajuster les annotations de type
- resolve mypy errors in CI (parquet, tortoise, hnswlib)
- ne pas yield de token vide dans RegexTokenizer gaps=True
- résoudre les erreurs pyright dans pre-commit (Token typing, reportAttributeAccessIssue)
- supprimer cast redondant et ajouter reportAssignmentType en warning
- ajouter reportAssignmentType en warning dans pyrightconfig.json
- corriger docstring PathTokenizer et restaurer Literal pour engine
- mapper engine pyarrow vers auto pour pandas et exclure tests/ de mypy
- remove unreachable dead code after build() return in parallel_builder
- add segment_write() and sibling step context managers to CommitProfilerV2
- implement SegmentProfiler to resolve NameError in benchmark.py
- merge parallel worker segments into main index
- merge worker segments into main index in ParallelIndexBuilder
- rendre test_buffered_threads deterministe en couverture des valeurs
- retirer les modules obsolètes des exclusions mypy
- close segment_ix in ParallelIndexBuilder to prevent fd leak
- résoudre les erreurs pyright reportOptionalMemberAccess et reportAssignmentType
- réintégrer assert segment_reader is not None après merge distant
- restore ignore_missing_imports for pytest, peewee, httpx, re2, psutil
- corriger les fuites de handles et erreurs de nettoyage sous Windows


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v3.0.0)

## v2.0.0 (2026-07-31)
**Tag**: `v2.0.0`

_This release is published under the BSD-2-Clause License._

### Bug Fixes

- Address review findings in CI/CD workflows and documentation ([`b1e0b89`](https://github.com/dorel14/whoosh-ng/commit/b1e0b89f10ad182ad0120d6d19bcac2f8a04470a))

### Documentation

- Auto-update llms context files ([`10e6c90`](https://github.com/dorel14/whoosh-ng/commit/10e6c90fb6e7ffd9ec9f1b3fa7f4e398a933077b))

- Auto-update llms context files ([`992e4d7`](https://github.com/dorel14/whoosh-ng/commit/992e4d780fd7829bd804d68b215e06f255e9cacf))

- Auto-update llms context files ([`5dfe9dc`](https://github.com/dorel14/whoosh-ng/commit/5dfe9dcfdd725d1ca12f3bba0c09a2f7d163aa88))

- Auto-update llms context files ([`aadce99`](https://github.com/dorel14/whoosh-ng/commit/aadce99460c30cd5950e44c927c07eb6fa5ffde8))

### Features

- **deps**: Add sqlalchemy and sqlmodel to models extra and configure mypy overrides ([`4486b5f`](https://github.com/dorel14/whoosh-ng/commit/4486b5feef2700fd8720a0dec1419985f9479951))

- **models**: Ajouter AutoIndexer et améliorer la génération de schémas ([`919131c`](https://github.com/dorel14/whoosh-ng/commit/919131ce7f475b8584e74d98d9cf41e04891b7c7))

- **models**: ✨ Introduce ModelIndex and SearchField for auto-mapping ([`6c202bc`](https://github.com/dorel14/whoosh-ng/commit/6c202bc6c4e20ad9dba7e4cd81deadfdaf3dcf2a))

- **whoosh_modern**: Add modern API with data sources, schema discovery, facets, validation, middleware, and SearchView ([`36bfbae`](https://github.com/dorel14/whoosh-ng/commit/36bfbaebd6acc18cda06aba83bebade7154c9972))

---

**Detailed Changes**: [v1.3.3...v2.0.0](https://github.com/dorel14/whoosh-ng/compare/v1.3.3...v2.0.0)

### Commits

### Documentation

- merge duplicate FastAPI example into fastapi-search.md
- auto-update llms context files
- auto-update llms context files
- auto-update llms context files
- auto-update llms context files

### Other

- Merge branch 'master' of https://github.com/dorel14/whoosh-ng
- ..
- Merge pull request #10 from dorel14/master
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- style(benchmark): ajouter un saut de ligne final manquant dans reuters_modern.py
- Merge branch 'dev' of https://github.com/dorel14/whoosh-ng into dev
- Potential fix for pull request finding 'CodeQL / Workflow does not contain permissions'
- Potential fix for pull request finding 'CodeQL / Workflow does not contain permissions'
- Potential fix for pull request finding 'CodeQL / Workflow does not contain permissions'
- .
- .
- .
- Merge pull request #11 from dorel14/dev

### Features

- ✨ Introduce ModelIndex and SearchField for auto-mapping
- ajouter AutoIndexer et améliorer la génération de schémas
- add modern API with data sources, schema discovery, facets, validation, middleware, and SearchView
- add sqlalchemy and sqlmodel to models extra and configure mypy overrides

### Bug Fixes

- address review findings in CI/CD workflows and documentation

### Code Refactoring

- moderniser les annotations de type avec la syntaxe union PEP 604
- moderniser les annotations de type avec Coroutine et ajouter des ignores pyright
- ajouter des annotations de retour aux méthodes replace des matchers
- moderniser la vérification isinstance avec la syntaxe union PEP 604

### CI/CD

- ajouter des extras d'installation et simplifier la couverture

### Chores

- v2.0.0 [skip ci]


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v2.0.0)

## v1.3.3 (2026-07-26)
**Tag**: `v1.3.3`

_This release is published under the BSD-2-Clause License._

---

**Detailed Changes**: [v1.3.2...v1.3.3](https://github.com/dorel14/whoosh-ng/compare/v1.3.2...v1.3.3)


[View on GitHub](https://github.com/dorel14/whoosh-ng/releases/tag/v1.3.3)
