---
title: "Bugs de Whoosh corrigés"
sidebar_position: 2
---

# Bugs de Whoosh corrigés

Le projet Whoosh d'origine n'a plus publié de version depuis 2016, et beaucoup de ses issues restent ouvertes. Nous avons vérifié chaque issue ouverte de [whoosh-community/whoosh](https://github.com/whoosh-community/whoosh/issues) et de [whoosh-reloaded](https://github.com/Sygil-Dev/whoosh-reloaded/issues) dans whoosh-NG. Chaque bug ci-dessous a été confirmé corrigé par un test ou une reproduction.

**39 bugs anciens sont corrigés dans whoosh-NG**, dont des boucles infinies dans les matchers, des plantages de la correction de requêtes, des problèmes de concurrence dans AsyncWriter et BufferedWriter, des conflits sur les fichiers temporaires et des nombres de résultats faux.

Les titres des issues sont les titres d'origine, en anglais.

| Issue d'origine | Problème | whoosh-NG |
|---|---|---|
| [Whoosh #2](https://github.com/whoosh-community/whoosh/issues/2) | Normalizing should take into account subquery boosts | déjà corrigé |
| [Whoosh #124](https://github.com/whoosh-community/whoosh/issues/124) | AndMaybeMatcher IndexError in quality | déjà corrigé |
| [Whoosh #193](https://github.com/whoosh-community/whoosh/issues/193) | StructFile('_foo_4.dag') does not seem to be a graph file | déjà corrigé |
| [Whoosh #194](https://github.com/whoosh-community/whoosh/issues/194) | query correction gives bad query string | déjà corrigé |
| [Whoosh #218](https://github.com/whoosh-community/whoosh/issues/218) | divide by zero error in ReaderCorrector._suggestions | déjà corrigé |
| [Whoosh #229](https://github.com/whoosh-community/whoosh/issues/229) | Searching on some keyword hangs | déjà corrigé |
| [Whoosh #319](https://github.com/whoosh-community/whoosh/issues/319) | correct_query error: _suggestions() takes exactly 5 arguments (4 given) | déjà corrigé |
| [Whoosh #341](https://github.com/whoosh-community/whoosh/issues/341) | single-segment buffer object expected | déjà corrigé |
| [Whoosh #359](https://github.com/whoosh-community/whoosh/issues/359) | NUMERIC.__setstate__ loses min/max values | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #363](https://github.com/whoosh-community/whoosh/issues/363) | str() of a parsed NUMERIC query shows raw bytes | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #369](https://github.com/whoosh-community/whoosh/issues/369) | LockError thrown from AsyncWriter | déjà corrigé |
| [Whoosh #380](https://github.com/whoosh-community/whoosh/issues/380) | ValueError: mmap length is too large | déjà corrigé |
| [Whoosh #382](https://github.com/whoosh-community/whoosh/issues/382) | Use of TimeLimitCollector results in an AttributeError if timeout happens early in the query process. | déjà corrigé |
| [Whoosh #383](https://github.com/whoosh-community/whoosh/issues/383) | AttributeError when attempting to invoke Searcher.correct_query() on a query with a range. | déjà corrigé |
| [Whoosh #387](https://github.com/whoosh-community/whoosh/issues/387) | extending a result doesn't update its total | déjà corrigé |
| [Whoosh #391](https://github.com/whoosh-community/whoosh/issues/391) | Race conditions with temp storage | déjà corrigé |
| [Whoosh #429](https://github.com/whoosh-community/whoosh/issues/429) | NestedParent does not honor optional score_fn | déjà corrigé |
| [Whoosh #432](https://github.com/whoosh-community/whoosh/issues/432) | Temporary files should be using the Storage class's temp_storage | déjà corrigé |
| [Whoosh #435](https://github.com/whoosh-community/whoosh/issues/435) | FunctionWeighting.FunctionScorer not implement max_quality method | déjà corrigé |
| [Whoosh #437](https://github.com/whoosh-community/whoosh/issues/437) | AsyncWriter - RuntimeError("threads can only be started once") | déjà corrigé |
| [Whoosh #441](https://github.com/whoosh-community/whoosh/issues/441) | UnicodeDecodeError on search | déjà corrigé |
| [Whoosh #446](https://github.com/whoosh-community/whoosh/issues/446) | Infinite loop in UnionMatcher#skip_to_quality | déjà corrigé |
| [Whoosh #448](https://github.com/whoosh-community/whoosh/issues/448) | Whoosh NUMERIC float fields | déjà corrigé |
| [Whoosh #449](https://github.com/whoosh-community/whoosh/issues/449) | BufferedWriter.Searcher is not thread safe | déjà corrigé |
| [Whoosh #450](https://github.com/whoosh-community/whoosh/issues/450) | RamStorage wants /tmp | déjà corrigé |
| [Whoosh #451](https://github.com/whoosh-community/whoosh/issues/451) | import whoosh; whoosh.index raises AttributeError | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #453](https://github.com/whoosh-community/whoosh/issues/453) | Collapse with reversed collapse_order reports a wrong result count | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #454](https://github.com/whoosh-community/whoosh/issues/454) | Problem with OR groups | déjà corrigé |
| [Whoosh #465](https://github.com/whoosh-community/whoosh/issues/465) | optimize=True rewrites an already optimal single segment | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #477](https://github.com/whoosh-community/whoosh/issues/477) | writer(procs>1) on RamStorage fails with an obscure pickling error | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #479](https://github.com/whoosh-community/whoosh/issues/479) | UnlimitedCollector doesn't return *all* results only top ones | déjà corrigé |
| [Whoosh #481](https://github.com/whoosh-community/whoosh/issues/481) | Block corruption? | déjà corrigé |
| [Whoosh #488](https://github.com/whoosh-community/whoosh/issues/488) | BufferedWriter causes sort order to be reversed | déjà corrigé |
| [Whoosh #489](https://github.com/whoosh-community/whoosh/issues/489) | Docs describe whoosh.filedb.fieldcache, which does not exist | [#616](https://github.com/dorel14/whoosh-ng/pull/616) |
| [Whoosh #492](https://github.com/whoosh-community/whoosh/issues/492) | Unnecessary (and leaked?) memory usage of deleted documents | déjà corrigé |
| [Whoosh #552](https://github.com/whoosh-community/whoosh/issues/552) | Date parser doesn't properly parse ISO date | déjà corrigé |
| [Whoosh #567](https://github.com/whoosh-community/whoosh/issues/567) | TimeLimitCollector breaks filter of underlying FilterCollector | déjà corrigé |
| [Whoosh #573](https://github.com/whoosh-community/whoosh/issues/573) | NestedParent query missing valid result | déjà corrigé |
| [whoosh-reloaded #99](https://github.com/Sygil-Dev/whoosh-reloaded/issues/99) | MultiFilter raises StopIteration | déjà corrigé |

## Encore ouverts

Deux bugs d'origine demandent encore du travail, car leur correction modifie les données indexées :

- Le texte hindi ne produit aucun token avec `StandardAnalyzer` ([Whoosh #440](https://github.com/whoosh-community/whoosh/issues/440)) ; la correction impose de réindexer.
- Les colonnes stockées de plus de 4 Gio lèvent `OverflowError` ([Whoosh #460](https://github.com/whoosh-community/whoosh/issues/460)) ; la correction change le format sur disque.

[Whoosh #471](https://github.com/whoosh-community/whoosh/issues/471) (les requêtes n-grammes n'utilisent que la plus grande taille) est laissé tel quel : c'est un choix de conception, et le changer modifierait les résultats des index existants.
