---
title: "Application Templates"
sidebar_position: 76
---

# Application Templates

A template is a `SearchApplication` pre-configured for a business domain. Three exist: `EcommerceSearchApplication` searches a product catalog, `DocumentationSearchApplication` searches technical documentation, `LogSearchApplication` searches logs.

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

`TEMPLATES` maps a template name to its class (`"ecommerce"`, `"documentation"`, `"logs"`).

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

## Log search

`LogSearchApplication` (`"logs"`) searches log lines. The raw line is kept (`raw`, stored); parsed fields are `timestamp` (`DATETIME`), `host`, `service`, `component`, `level` (facets: `FACETS = ("level", "component", "host")`), `message`, `log_template`, `exception` and `trace_id`. A line the parser does not understand is still indexed, with its raw text as `message`.

```python
from datetime import datetime
from whoosh_modern.apps import LogSearchApplication
from whoosh_modern.apps.logs import FACETS, date_range

app = LogSearchApplication.from_lines(lines, "openssh", year=2015).build()
app.search("173.234.31.186")
app.faceted_search("failed", facets=FACETS, filter=date_range(datetime(2015, 12, 10), None))
```

**Parsers.** A `LogFormat` is a regex with named groups (`timestamp` required; `level`, `host`, `component`, `message`... optional) and a `strptime` layout. `FORMATS` holds `"apache"` (Apache error log) and `"openssh"` (syslog; the line has no level, so failures, invalid users and refusals are `warning`, the rest `info`). A format whose timestamp has no year takes `year=`. Pass your own `LogFormat` to `from_lines` for another format.

**Tokenisation.** `LOG_ANALYZER` splits on spaces, brackets, quotes and commas, then indexes each token whole and in parts: `173.234.31.186` is also `173 234 31 186`, `/etc/httpd/conf/x.properties` also `etc httpd conf x properties`, `org.apache.Foo` also `org apache foo`, `rhost=10.0.0.1` also `rhost 10.0.0.1 10 0 0 1`, and a UUID also its blocks. A query goes through the same analyzer, so both forms match. This is not a structured log engine: log templates and exceptions are fields you fill with your own parser.

### LogHub baseline (research and academic data)

> **Terms.** LogHub is not under an open license: its data is "freely available for research or academic work", and any use must refer to <https://github.com/logpai/loghub> and cite the paper. Commercial use is not granted. `examples/datasets/loghub/fetch_loghub.py` prints the terms and downloads only with `--accept-loghub-terms`. No log is stored in this repository.

The manifest pins commit `dd61d0952749ee7963bde24220d1be5ede023033` and checksums the Apache and OpenSSH 2,000-line samples. There are no relevance judgments: `queries/demo_queries.tsv` holds 20 queries we wrote, each with a regex a matching line must satisfy; the script reports precision and recall against it.

```bash
python examples/datasets/loghub/fetch_loghub.py --cache loghub-cache --accept-loghub-terms
```

**Baseline, not a benchmark.** Run on 2026-12-22 on branch `feat/app-log` (from `dev` at `93d24baf`), Windows 11, Intel Core i7-1065G7 (4 cores), 16 GB RAM, Python 3.12 (machine in light use, so latencies are indicative): 20 queries on 2 x 2,000 lines, precision 1.000 and recall 1.000 on all 20 (before the `key=value` parts, `rhost=173.234.31.186` was not found by its IP: recall 0.80 on two IP queries). Query latency 0.6 to 31 ms (median about 6 ms), returning all hits.

## Attribution

Data: [Wayfair WANDS](https://github.com/wayfair/WANDS), MIT License, Copyright (c) 2021 ecir2022. Please cite Chen et al., "WANDS: Dataset for Product Search Relevance Assessment", ECIR 2022.

Documentation data: [MDN Web Docs](https://developer.mozilla.org/) content by [Mozilla Contributors](https://github.com/mdn/content/graphs/contributors), prose under [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/), code examples CC0 (MIT before 2010-08-20). An index built from these pages is a derivative work: share it under CC-BY-SA with this credit.

LogHub data: [LogHub](https://github.com/logpai/loghub), for research or academic use under its own terms (see above). Please cite Zhu et al., "Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics", ISSRE 2023 ([arXiv 2008.06448](https://arxiv.org/abs/2008.06448)).
