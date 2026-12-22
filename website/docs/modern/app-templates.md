---
title: "Application Templates"
sidebar_position: 76
---

# Application Templates

A template is a `SearchApplication` pre-configured for a business domain. Two exist: `EcommerceSearchApplication` searches a product catalog, `DocumentationSearchApplication` searches technical documentation.

> **Module:** `whoosh_modern.apps`

```python
from whoosh_modern.apps import TEMPLATES, EcommerceSearchApplication
from whoosh_modern.apps.ecommerce import FACETS

app = EcommerceSearchApplication(
    source=source,                       # any DataSource with WANDS-like columns
    storage=storage,
    synonyms={"sofa": ["couch"]},        # one-way, single words
).build()

hits = app.search("sofa", group="or")
facets = app.faceted_search("sofa", facets=FACETS).facets
titles = app.suggest("oak")              # autocomplete on product titles
```

`TEMPLATES` maps a template name to its class (`"ecommerce"`, `"documentation"`).

## What the template sets

| Field | Type | Role |
|---|---|---|
| `product_id` | `ID`, stored, unique | document id |
| `product_name` | `TEXT`, stored, `field_boost=3.0` | title, weighs three times a description term |
| `product_description`, `product_features` | `TEXT` | searched text |
| `product_class`, `category_hierarchy` | `ID`, stored | facets (`FACETS`) |
| `rating_count`, `average_rating`, `review_count` | `NUMERIC`, stored, sortable | sorting and ranges |

Pass `fields={...}` to add or replace types (price, brand...). Pass `vector_provider` (see [Hybrid search](hybrid-search.md)) to use `hybrid_search`. Empty cells in a numeric column are rejected by the field: drop them before indexing (unrated products).

## Wayfair WANDS baseline

The repository holds the WANDS manifest and a script, not the data: `examples/datasets/wands/` (`manifest.yaml` pins commit `3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5`, with the sha256 of each file; the three files are tab-separated with a header).

```bash
python examples/datasets/wands/run_wands.py --cache wands-cache --tier full
```

The script downloads the files, checks their checksum, indexes the tier, runs the queries and prints nDCG@10, MRR@10 and Recall@100 with [`whoosh_modern.evaluation`](evaluation.md). Labels map to grades Exact = 2, Partial = 1, Irrelevant = 0.

**Baseline, not a benchmark.** BM25F defaults, no tuning, OR group, no synonyms. Run on 2026-12-22 on branch `feat/app-ecom` (from `dev` at `a15229ca`), Windows 11, Intel Core i7-1065G7 (4 cores), 16 GB RAM, Python 3.12, machine idle:

| Tier | Documents | Queries | nDCG@10 | MRR@10 | Recall@100 |
|---|---|---|---|---|---|
| `full` | 42,994 | 479 | 0.6506 | 0.8512 | 0.3576 |

One of the 480 queries has no relevant product and is skipped. Recall@100 is low because many queries have hundreds of relevant products.

## Documentation search

`DocumentationSearchApplication` (`"documentation"`) targets technical documentation. Fields: `id` (unique), `title` (`field_boost=3.0`), `headings` (`2.0`), `body`, and `section`, `product`, `version`, `language` as facets (`FACETS`); `url` is stored.

```python
from whoosh_modern.apps import DocumentationSearchApplication
from whoosh_modern.apps.documentation import FACETS

app = DocumentationSearchApplication(source=source, storage=storage).build()
app.search("getElementById")             # also finds "element by id"
app.faceted_search("map", facets=FACETS, filters={"version": "2.0"})
```

Text fields use `CODE_ANALYZER` (a `FancyAnalyzer` with merged words): `getElementById` is indexed as `get element by id getelementbyid`, `my_var` as `my var myvar`, and `Array.prototype.map` as `array prototype map`. The query goes through the same analyzer, so an identifier matches by its parts or as a whole.

### MDN baseline

`examples/datasets/mdn/` holds a manifest, a README and `fetch_mdn.py`, not the content. The script does a shallow sparse git clone of [mdn/content](https://github.com/mdn/content) pinned to commit `c67af599f32b9df8bb049572d2b7e58736e15a5f` (the JavaScript reference, 1,311 pages, about 13 MB), checks the git tree id, indexes the pages and runs 36 known-item lookups (query, the page that documents it) that we wrote in `queries/known_items.tsv`. MDN has no relevance judgments, so only MRR@10 and success@1 are reported.

```bash
python examples/datasets/mdn/fetch_mdn.py --cache mdn-cache
```

**Baseline, not a benchmark.** BM25F defaults, OR group, no tuning. Run on 2026-12-22 on branch `feat/app-doc` (from `dev` at `67c7775b`), Windows 11, Intel Core i7-1065G7 (4 cores), 16 GB RAM, Python 3.12, machine idle:

| Pages | Queries | MRR@10 | success@1 |
|---|---|---|---|
| 1,311 | 36 | 0.8829 | 0.8333 |

## Attribution

Data: [Wayfair WANDS](https://github.com/wayfair/WANDS), MIT License, Copyright (c) 2021 ecir2022. Please cite Chen et al., "WANDS: Dataset for Product Search Relevance Assessment", ECIR 2022.

Documentation data: [MDN Web Docs](https://developer.mozilla.org/) content by [Mozilla Contributors](https://github.com/mdn/content/graphs/contributors), prose under [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/), code examples CC0 (MIT before 2010-08-20). An index built from these pages is a derivative work: share it under CC-BY-SA with this credit.
