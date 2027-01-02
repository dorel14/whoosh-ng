---
title: "Searching"
sidebar_position: 25
---

# Searching

This guide covers executing searches, working with results, scoring, sorting, and filtering.

## Basic Search

```python
from whoosh.qparser import QueryParser

qp = QueryParser("content", ix.schema)
query = qp.parse("hello world")

with ix.searcher() as searcher:
    results = searcher.search(query)
    for hit in results:
        print(hit["title"], hit.score)
```

## The Searcher

The `Searcher` is the main interface for reading the index. It is lightweight and supports context management:

```python
# Always use context manager when possible
with ix.searcher() as searcher:
    results = searcher.search(query)

# Or manage manually
searcher = ix.searcher()
try:
    results = searcher.search(query)
finally:
    searcher.close()
```

### Searcher Options

```python
searcher = ix.searcher(
    weighting=None,       # Custom weighting model
    childperm=None,       # Permutations for nested documents
    fromindex=None        # Source index for cached readers
)
```

## QueryParser

Convert query strings into query objects:

```python
from whoosh.qparser import QueryParser, OrGroup

# Default: AND between terms
qp = QueryParser("content", schema)
q = qp.parse("hello world")  # Equivalent to: content:hello AND content:world

# Change default operator
qp = QueryParser("content", schema, group=OrGroup)
q = qp.parse("hello world")  # Equivalent to: content:hello OR content:world
```

## Search Methods

### search()

```python
results = searcher.search(
    query,
    limit=10,           # Max results (None for all)
    sortedby=None,      # Sort key(s)
    reverse=False,      # Reverse sort order
    terms=False,        # Collect matched terms
    filter=None,        # Allow only these docnums
    mask=None,          # Exclude these docnums
    collapse=None,      # Collapse facet
    collapse_limit=1    # Max docs per collapse key
)
```

### search_page()

```python
# Get page 1, 10 results per page (default)
results = searcher.search_page(query, 1)

# Get page 3, 20 results per page
results = searcher.search_page(query, 3, pagelen=20)
```

### search_with_collector()

For advanced result collection:

```python
from whoosh.collectors import FacetCollector

collector = FacetCollector(facets=[sorting.FieldFacet("date")])
searcher.search_with_collector(query, collector)
```

## Results Object

`Results` acts like a list of matched documents:

```python
results = searcher.search(query)

# Slice support
first_five = results[0:5]

# Length (may trigger recount)
total = len(results)

# Scored length (usually what was actually returned)
scored = results.scored_length()

# Iteration
for hit in results:
    print(hit["title"], hit.score)
```

### Hit Object

```python
for hit in results:
    # Stored fields
    title = hit["title"]
    path = hit["path"]

    # Score
    print(hit.score)

    # Highlighting
    highlights = hit.highlights("content", top=3)

    # Matched terms (if terms=True was used)
    if results.has_matched_terms():
        print(hit.matched_terms())
```

## Scoring

The default scoring model is BM25F:

```python
from whoosh import scoring

with ix.searcher(weighting=scoring.BM25F()) as s:
    results = s.search(query)
```

### Custom Scoring

```python
class MyScorer(scoring.WeightingModel):
    def scorer(self, searcher, fieldname, text, qf=1):
        return MyCustomScorer(searcher, fieldname, text, qf)

with ix.searcher(weighting=MyScorer()) as s:
    results = s.search(query)
```

### Explaining a Score

`searcher.explain(query, docnum)` shows how a document got its score. It returns an `Explanation` tree (`whoosh.searching.explain`) with one node per matcher. Each node has `score`, `description`, `matched`, `details` and `children`. The root score equals the hit's score, including any `final()` adjustment of the weighting model.

```python
from whoosh.query import And, Term

q = And([Term("body", "blue"), Term("body", "sea")])
with ix.searcher() as s:
    hit = s.search(q)[0]
    print(s.explain(q, hit.docnum))
```

With four short documents (the top hit is "the blue sky over the blue sea"), this prints:

```text
2.4988 sum of (all required)
  0.8800 bm25 term body:'sea' [tf=1.0000, field_length=5, idf=1.0000, avg_field_length=3.7500, B=0.7500, K1=1.2000]
  1.6188 bm25 term body:'blue' [tf=2.0000, field_length=5, idf=1.2877, avg_field_length=3.7500, B=0.7500, K1=1.2000]
```

- For a report that also covers query analysis, hybrid fusion and reranking, see `SearchApplication.explain()` and `HybridSearcher.explain()` in [Search Application](../modern/search-application.md).
- BM25F leaves carry the formula inputs (`tf`, `field_length`, `idf`, `avg_field_length`, `B`, `K1`). `whoosh.scoring.bm25(idf, tf, field_length, avg_field_length, B, K1)` gives back their score. Other weighting models report `tf` and the score.
- Inner nodes name how they combine their children: `sum of (all required)` (AND), `sum of (any)` (OR), `max of` (DisjunctionMax), `boost x2.0`, and so on. Children that do not match the document have `matched=False`.
- A document that does not match gives a root with `matched=False` and a score of 0. An unknown `docnum` raises `ValueError`.
- Term nodes carry `term`, the `(fieldname, text)` pair of the term, whether it matched or not; other nodes have `None`. `to_dict()` writes it as `"term"`.
- `to_dict()` returns the tree as JSON-ready data.

## Sorting

Sort by a field or facet:

```python
from whoosh import sorting

# Sort by a single field
results = searcher.search(query, sortedby="date")

# Reverse sort
results = searcher.search(query, sortedby="date", reverse=True)

# Multi-field sort
results = searcher.search(query, sortedby=[
    sorting.FieldFacet("category"),
    sorting.ScoreFacet()
])
```

## Faceting

Used for grouping results:

```python
from whoosh import sorting

facet = sorting.FieldFacet("category")
with searcher.all_features() as features:
    facets = features.facet(facet)
    for cat, count in facets.most_common():
        print(f"{cat}: {count}")
```

## Filtering and Masking

```python
# Only show documents matching a subquery
filter_q = Term("published", True)
results = searcher.search(query, filter=filter_q)

# Exclude documents
mask_q = Term("draft", True)
results = searcher.search(query, mask=mask_q)
```

A filter that leaves less than half of the index is used inside the search, which jumps from one allowed document to the next: the fewer it leaves, the faster the search. It is fastest when the documents it keeps were indexed together. A searcher remembers its last 32 filter queries. A filter does not change the scores: BM25F counts the words of the whole index.

`filter` and `mask` take a query, a `Results` object or a collection of document numbers. Only `None` means "no filter": an empty `filter` (empty set, or a query or results matching nothing) returns no document, so a visibility rule that allows nothing stays closed. An empty `mask` excludes nothing.

## Collapsing

Remove duplicates or limit per-group:

```python
from whoosh import sorting

# Collapse by hostname, keep top 3 per host
results = searcher.search(
    query,
    collapse=sorting.FieldFacet("hostname"),
    collapse_limit=3
)

# Collapse ordering (keep highest rated per type)
results = searcher.search(
    query,
    sortedby=sorting.FieldFacet("price", reverse=True),
    collapse=sorting.FieldFacet("type"),
    collapse_order=sorting.FieldFacet("rating", reverse=True)
)
```

## Highlighting

Get highlighted snippets for query terms:

```python
results = searcher.search(query, terms=True)

for hit in results:
    print(hit.highlights("content", top=2))

# Custom fragmenter
from whoosh.highlight import highlight

fragments = hit.highlights(
    "content",
    top=3,
    fragmenter=...,
    formatter=...
)
```

## Async Search

`Index.asearch()` runs the search in a worker thread (`asyncio.to_thread`):

```python
results = await ix.asearch("title:hello", limit=10)
print(results[0]["title"])
```

A string query is parsed on the first `TEXT` field. `weighting` and `closereader` go to the searcher; the other keyword arguments (`limit`, `filter`, `sortedby`...) go to `Searcher.search()`. The searcher stays open while the results are in use, so hits and stored fields can be read; it is closed when the results are garbage collected.

## Time-Limited Searches

```python
from whoosh.collectors import TimeLimitCollector

with ix.searcher() as s:
    c = s.collector(limit=None)
    tlc = TimeLimitCollector(c, timelimit=5.0)
    try:
        s.search_with_collector(query, tlc)
    except TimeLimit:
        print("Search aborted: too slow")
    results = tlc.results()
```

## Combining Results

```python
# Run two queries
best_bet_results = s.search(best_bet_query, limit=5)
main_results = s.search(main_query, limit=10)

# Merge: duplicates go to top, then append rest
best_bet_results.upgrade_and_extend(main_results)
```
