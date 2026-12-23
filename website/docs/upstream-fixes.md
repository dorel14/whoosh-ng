---
title: "Upstream Whoosh bugs fixed"
sidebar_position: 2
---

# Upstream Whoosh bugs fixed

The original Whoosh project has had no release since 2016, and many of its issues are still open. We checked every open issue of [whoosh-community/whoosh](https://github.com/whoosh-community/whoosh/issues) and [whoosh-reloaded](https://github.com/Sygil-Dev/whoosh-reloaded/issues) against whoosh-NG. Each bug below was confirmed fixed by a test or a reproduction.

**39 long-standing bugs are fixed in whoosh-NG**, including infinite loops in matchers, crashes in query correction, AsyncWriter and BufferedWriter thread-safety problems, temporary-file races, and wrong result counts.

The issue titles are the original ones.

| Upstream issue | Problem | whoosh-NG |
|---|---|---|
| [Whoosh #2](https://github.com/whoosh-community/whoosh/issues/2) | Normalizing should take into account subquery boosts | already fixed |
| [Whoosh #124](https://github.com/whoosh-community/whoosh/issues/124) | AndMaybeMatcher IndexError in quality | already fixed |
| [Whoosh #193](https://github.com/whoosh-community/whoosh/issues/193) | StructFile('_foo_4.dag') does not seem to be a graph file | already fixed |
| [Whoosh #194](https://github.com/whoosh-community/whoosh/issues/194) | query correction gives bad query string | already fixed |
| [Whoosh #218](https://github.com/whoosh-community/whoosh/issues/218) | divide by zero error in ReaderCorrector._suggestions | already fixed |
| [Whoosh #229](https://github.com/whoosh-community/whoosh/issues/229) | Searching on some keyword hangs | already fixed |
| [Whoosh #319](https://github.com/whoosh-community/whoosh/issues/319) | correct_query error: _suggestions() takes exactly 5 arguments (4 given) | already fixed |
| [Whoosh #341](https://github.com/whoosh-community/whoosh/issues/341) | single-segment buffer object expected | already fixed |
| [Whoosh #359](https://github.com/whoosh-community/whoosh/issues/359) | NUMERIC.__setstate__ loses min/max values | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #363](https://github.com/whoosh-community/whoosh/issues/363) | str() of a parsed NUMERIC query shows raw bytes | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #369](https://github.com/whoosh-community/whoosh/issues/369) | LockError thrown from AsyncWriter | already fixed |
| [Whoosh #380](https://github.com/whoosh-community/whoosh/issues/380) | ValueError: mmap length is too large | already fixed |
| [Whoosh #382](https://github.com/whoosh-community/whoosh/issues/382) | Use of TimeLimitCollector results in an AttributeError if timeout happens early in the query process. | already fixed |
| [Whoosh #383](https://github.com/whoosh-community/whoosh/issues/383) | AttributeError when attempting to invoke Searcher.correct_query() on a query with a range. | already fixed |
| [Whoosh #387](https://github.com/whoosh-community/whoosh/issues/387) | extending a result doesn't update its total | already fixed |
| [Whoosh #391](https://github.com/whoosh-community/whoosh/issues/391) | Race conditions with temp storage | already fixed |
| [Whoosh #429](https://github.com/whoosh-community/whoosh/issues/429) | NestedParent does not honor optional score_fn | already fixed |
| [Whoosh #432](https://github.com/whoosh-community/whoosh/issues/432) | Temporary files should be using the Storage class's temp_storage | already fixed |
| [Whoosh #435](https://github.com/whoosh-community/whoosh/issues/435) | FunctionWeighting.FunctionScorer not implement max_quality method | already fixed |
| [Whoosh #437](https://github.com/whoosh-community/whoosh/issues/437) | AsyncWriter - RuntimeError("threads can only be started once") | already fixed |
| [Whoosh #441](https://github.com/whoosh-community/whoosh/issues/441) | UnicodeDecodeError on search | already fixed |
| [Whoosh #446](https://github.com/whoosh-community/whoosh/issues/446) | Infinite loop in UnionMatcher#skip_to_quality | already fixed |
| [Whoosh #448](https://github.com/whoosh-community/whoosh/issues/448) | Whoosh NUMERIC float fields | already fixed |
| [Whoosh #449](https://github.com/whoosh-community/whoosh/issues/449) | BufferedWriter.Searcher is not thread safe | already fixed |
| [Whoosh #450](https://github.com/whoosh-community/whoosh/issues/450) | RamStorage wants /tmp | already fixed |
| [Whoosh #451](https://github.com/whoosh-community/whoosh/issues/451) | import whoosh; whoosh.index raises AttributeError | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #453](https://github.com/whoosh-community/whoosh/issues/453) | Collapse with reversed collapse_order reports a wrong result count | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #454](https://github.com/whoosh-community/whoosh/issues/454) | Problem with OR groups | already fixed |
| [Whoosh #465](https://github.com/whoosh-community/whoosh/issues/465) | optimize=True rewrites an already optimal single segment | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #477](https://github.com/whoosh-community/whoosh/issues/477) | writer(procs>1) on RamStorage fails with an obscure pickling error | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #479](https://github.com/whoosh-community/whoosh/issues/479) | UnlimitedCollector doesn't return *all* results only top ones | already fixed |
| [Whoosh #481](https://github.com/whoosh-community/whoosh/issues/481) | Block corruption? | already fixed |
| [Whoosh #488](https://github.com/whoosh-community/whoosh/issues/488) | BufferedWriter causes sort order to be reversed | already fixed |
| [Whoosh #489](https://github.com/whoosh-community/whoosh/issues/489) | Docs describe whoosh.filedb.fieldcache, which does not exist | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #492](https://github.com/whoosh-community/whoosh/issues/492) | Unnecessary (and leaked?) memory usage of deleted documents | already fixed |
| [Whoosh #552](https://github.com/whoosh-community/whoosh/issues/552) | Date parser doesn't properly parse ISO date | already fixed |
| [Whoosh #567](https://github.com/whoosh-community/whoosh/issues/567) | TimeLimitCollector breaks filter of underlying FilterCollector | already fixed |
| [Whoosh #573](https://github.com/whoosh-community/whoosh/issues/573) | NestedParent query missing valid result | already fixed |
| [whoosh-reloaded #99](https://github.com/Sygil-Dev/whoosh-reloaded/issues/99) | MultiFilter raises StopIteration | already fixed |

## Still open

Two upstream bugs still need work, because their fix changes indexed data:

- Hindi text produces no tokens with `StandardAnalyzer` ([Whoosh #440](https://github.com/whoosh-community/whoosh/issues/440)); the fix requires reindexing.
- Stored columns over 4 GiB raise `OverflowError` ([Whoosh #460](https://github.com/whoosh-community/whoosh/issues/460)); the fix changes the on-disk format.

[Whoosh #471](https://github.com/whoosh-community/whoosh/issues/471) (n-gram queries use only the largest gram size) is left as is: it is a deliberate design choice, and changing it would alter the results of existing indexes.
