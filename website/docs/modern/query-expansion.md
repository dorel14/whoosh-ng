---
title: "Query Expansion"
sidebar_position: 56
---

# Query Expansion

Module: `whoosh_modern.query_expansion`
Version: 1.0.0

Query expansion adds related terms to a query so that documents using other words for the same idea are also found. Three strategies are provided: synonym dictionary, pseudo-relevance feedback (PRF) and a multi-source combiner. No extra dependency is needed.

## Minimal example

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term
from whoosh_modern.query_expansion import DictionaryExpander, QueryExpander

schema = Schema(id=ID(stored=True), body=TEXT(stored=True, vector=True))
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    for i, t in enumerate(["car engine repair", "automobile engine maintenance",
                           "car engine oil change", "fruit salad recipe"]):
        w.add_document(id=str(i), body=t)

qe = QueryExpander(DictionaryExpander({"car": ["automobile"]}), "body")
with ix.searcher() as s:
    results, explanation = qe.search(s, Term("body", "car"))
    print([h["id"] for h in results])  # ['0', '2', '1']
    print(explanation)                 # automobile (source=dictionary, weight=0.500)
```

Document `1` only contains "automobile": the original query alone would miss it.

## Intermediate example

Combine a dictionary and PRF, and boost the original query:

```python
from whoosh_modern.query_expansion import (
    DictionaryExpander, MultiSourceExpander, PseudoRelevanceFeedbackExpander, QueryExpander)

multi = MultiSourceExpander(
    [DictionaryExpander({"car": ["automobile"]}),
     PseudoRelevanceFeedbackExpander(top_docs=3, max_terms=2)],
    max_terms=3,
)
qe = QueryExpander(multi, "body", original_boost=2.0)
with ix.searcher() as s:
    q, explanation = qe.expand_query(Term("body", "car"), searcher=s)
    print(q)
    print(explanation.to_dict())
```

The rewritten query is `Or([original, Term(field, t, boost=weight), ...])`. When nothing is added, the original query is returned unchanged.

## Presets

`QueryExpansionPresets` returns a ready-made `QueryExpander` for one field.
Pass `synonyms` (a dict or a provider) to add dictionary terms.

| Preset | Setup | Use when |
|---|---|---|
| `fast(field, synonyms=None)` | PRF on the top 5 hits, 3 terms (Bo1) | Low latency matters |
| `precise(field, synonyms=None)` | PRF on the top 10 hits, 3 terms (KL, `min_score=0.1`), original query boosted x2 | Precision matters more than recall |
| `semantic(field, synonyms)` | Synonyms (weight 0.8), then PRF (Bo2) on the top 10 hits | You have a good synonym dictionary |
| `aggressive(field, synonyms=None)` | PRF on the top 20 hits, 10 terms (Bo1), up to 15 added terms | Recall matters most; expect some drift |

```python
from whoosh_modern.query_expansion import QueryExpansionPresets

expander = QueryExpansionPresets.precise("body", {"car": ["automobile"]})
with ix.searcher() as searcher:
    results, explanation = expander.search(searcher, query)
```

## Expansion as middleware

`QueryExpansionMiddleware` adds an `expand` keyword to a wrapped searcher.
The keyword is removed before the real search runs.

```python
from whoosh.middleware.integration import apply_middleware_to_searcher
from whoosh_modern.query_expansion import QueryExpansionMiddleware

middleware = QueryExpansionMiddleware(QueryExpansionPresets.fast("body"))
with apply_middleware_to_searcher(ix.searcher(), [middleware]) as searcher:
    results = searcher.search(query, expand=True)
    print(results.expansion)        # ExpansionExplanation
    plain = searcher.search(query)  # not expanded
```

- `default=True` expands every search unless the call passes `expand=False`.
- `kwarg="qe"` renames the keyword.
- Only query objects are expanded. `find()` query strings and
  `search_with_collector()` pass through unchanged.
- Put it before `CacheMiddleware`, so the cache keys on the expanded query.

## Expansion in hybrid search

`HybridSearcher` takes a `QueryExpander` with `query_expander=`. It expands
the lexical (BM25) query only; the vector search and the reranker keep the
original query. `HybridSearcher.explain()` reports the added terms in its
`expansion` attribute.

```python
from whoosh_modern.query_expansion import QueryExpansionPresets
from whoosh_modern.searching.hybrid import HybridSearcher

hybrid = HybridSearcher(
    searcher, provider, query_expander=QueryExpansionPresets.fast("body")
)
results = hybrid.search("car", query_vector=vector)
print(hybrid.explain("car", results[0].doc_id, query_vector=vector).expansion)
```

## Advanced: custom expander

Subclass `BaseExpander` and return only the added terms, with weights in `(0, 1]`:

```python
from whoosh_modern.query_expansion import BaseExpander, ExpandedTerm

class PluralExpander(BaseExpander):
    def expand(self, terms, *, searcher=None, fieldname=None):
        return [ExpandedTerm(t + "s", 0.4, "plural", t) for t in terms]
```

## Measuring an expander

`ExpansionProfiler` runs judged queries with and without expansion and
reports what changed. Judgments map each query (a string or a query object)
to the ids of its relevant documents, read from a stored id field.

```python
from whoosh_modern.profiling import ExpansionProfiler

profiler = ExpansionProfiler(expander, k=10, id_field="id")
with ix.searcher() as searcher:
    report = profiler.profile(searcher, {"car": {"1", "4"}, "soup": {"7"}})

print(report.recall_gain, report.precision_gain)  # absolute gains at k
print(report.latency_overhead_ms)                 # extra time per query
print(report.source_attribution)                  # {"dictionary": 3, "prf": 5}
report.to_dict()                                  # summary plus per-query details
```

Precision at `k` divides by `k`; recall at `k` divides by the number of
relevant documents. A query with no relevant document raises `ValueError`.

## Reference

- `ExpandedTerm(term, weight, source, original)`: frozen dataclass; `original` is `None` for PRF.
- `ExpansionExplanation(original_terms, added)`: `to_dict()` and a readable `str()`.
- `DictionaryExpander(provider, weight=0.5, max_per_term=None, lowercase=True)`: `provider` is any object with `get_synonyms(word)` or a plain `dict`. Output is deduplicated, sorted, and never repeats an original term.
- `PseudoRelevanceFeedbackExpander(top_docs=10, max_terms=5, model=Bo1Model, weight=0.5, min_score=0.0)`: needs `searcher` and `fieldname` (else `ValueError`). The field must be vectored or stored.
- `MultiSourceExpander(expanders, max_terms=None)`: a term found by several sources keeps the highest weight and the first source; sorted by weight descending, then term.
- `QueryExpander(expander, fieldname, original_boost=1.0)`: `expand_query(query, searcher=None)` and `search(searcher, query, **kwargs)`.
- Added terms are used as-is: they do not go through the field analyzer. On a stemmed field, give the expander stemmed forms.
