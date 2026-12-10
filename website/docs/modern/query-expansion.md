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
