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

## International catalogs

Pass `languages` to switch to the canonical product schema, made for catalogs in several languages:

```python
from whoosh_modern.apps import EcommerceSearchApplication
from whoosh_modern.apps.products import PRODUCT_FACETS

app = EcommerceSearchApplication(
    source=source, storage=storage, languages=["fr", "en", "de"]
).build()

app.search("creme hydratante")                    # every language, accents optional
app.search("shampooings", language="fr")          # French names only, French stemming
app.search("3017620422003")                       # a whole barcode: that product only
app.faceted_search("shampoo", facets=PRODUCT_FACETS).facets
```

- **Names**: `product_name` (main name), one `product_name_<code>` per language with its stemmer, `product_name_other` for the other languages, and the original names in `names_by_language`.
- **Facets**: `brands`, `categories`, `countries`, `languages`, `source`, `labels`, comma-separated. `PRODUCT_FACETS` counts a product under each of its values; a plain field name would count the first one only.
- **Barcodes**: a query that is an EAN-8, UPC-A, EAN-13 or GTIN-14 with a right check digit searches the `gtin` field, whatever its leading zeros. A cut or wrong code finds nothing by accident.
- **Price and availability**: not in the schema; add `COMMERCE_FIELDS` through `fields=` when your source has them.
- `language` cannot be combined with `fields` or `filter`.

Without `languages`, the template keeps the fields above.

### Open Facts catalog

`examples/datasets/open_facts` builds a demo catalog of 50,000 real products (food, beauty, pet food) from the official [Open Food Facts export](https://huggingface.co/datasets/openfoodfacts/product-database), at a pinned revision and without terms to accept, and opens it in [Search Studio](studio):

```bash
python examples/datasets/open_facts/run_open_facts.py --cache open-facts-cache --studio
```

The sample is deterministic and spread over sources, languages and categories; a product present in two databases is kept once. A multilingual model computes the vectors, so "something to wash my dog" finds "shampooing chien". The source has no description, no price and no relevance judgment: measure relevance on WANDS, below.

`whoosh_modern.appdata.open_facts` turns any Open Facts file (Parquet or JSONL, Open Products Facts included) into canonical documents. It never reads contributor names.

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

## Amazon Video Games and Shopify catalogue

Two more product datasets, as manifests and scripts only (no data in the repository). Neither has relevance judgments, so the scripts print facet counts and filtered demo queries (price, rating, category, second-hand), not an nDCG.

### Amazon Reviews 2023, Video Games (terms not stated)

> **Terms.** The McAuley Lab pages state no license, only "Copyright (c) 2024, McAuley Lab", and the product data comes from Amazon. Treat it as research or demo data; commercial use is not granted. `examples/datasets/amazon_videogames/run_amazon.py` prints the terms and the citation, and downloads only with `--accept-amazon-terms`.

The manifest pins the 103 MB `meta_Video_Games.jsonl.gz` by sha256 (`ced9696b...fc9`, Last-Modified 2025-01-16). `parent_asin` becomes `product_id`, `title` the name, `description` and `features` (lists) are joined, `store` is `brand`, `main_category` is `product_class`, `categories` is the `category_hierarchy` path, plus `average_rating` and `rating_number` (`rating_count`). The price is nullable: only 61,972 of the 137,269 products (45.1 %) have a numeric price; the others have no `price` field, and the 36 text prices ("from 29.99") are skipped.

```bash
python examples/datasets/amazon_videogames/run_amazon.py --cache amazon-cache --accept-amazon-terms --size 20000
```

The sample is deterministic (`sample_documents`, seed 42; default 20,000 products, 45.7 % priced). The script adds `brand` and `price` through `fields=` and facets on price and rating buckets, for example `filters={"price": (0, 25), "average_rating": (4, 5)}`.

### Shopify product catalogue (Apache-2.0)

[Shopify/product-catalogue](https://huggingface.co/datasets/Shopify/product-catalogue) is under Apache-2.0, which allows redistribution; the repository still stores no data. The parquet shards also hold the product images (about 9.5 GB), so `examples/datasets/shopify_catalogue/run_shopify.py` reads only the five text columns over HTTP range requests (`pyarrow` and `huggingface_hub`), at the revision pinned in the manifest (`002ca15536bb015ebc47b99cc2d716d7040bb09e`), and keeps them as JSON lines in the cache (48,289 rows).

```bash
python examples/datasets/shopify_catalogue/run_shopify.py --cache shopify-cache --size 5000
```

`ground_truth_category` ("Electronics > Computers > Laptops") is indexed as every prefix in the `category_path` keyword field. Facet it with `FieldFacet("category_path", allow_overlap=True)`: each level is a value, and `filters={"category_path": "Electronics > Computers"}` selects a subtree. `ground_truth_is_secondhand` is a `BOOLEAN` facet and `ground_truth_brand` is `brand`. Commas in category names are replaced by spaces.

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

`LogSearchApplication` (`"logs"`) searches log lines. The raw line is kept (`raw`, stored); parsed fields are `timestamp` (`DATETIME`), `host`, `service`, `component`, `level` (facets: `FACETS = ("level", "service", "component", "host")`), `message`, `log_template`, `exception`, `attributes` and `trace_id`. A line the parser does not understand is still indexed, with its raw text as `message`.

```python
from datetime import datetime
from whoosh_modern.apps import LogSearchApplication
from whoosh_modern.apps.logs import FACETS, date_range

app = LogSearchApplication.from_lines(lines, "openssh", year=2015).build()
app.search("198.51.100.23")
app.faceted_search("failed", facets=FACETS, filter=date_range(datetime(2015, 12, 10), None))
```

**Parsers.** A `LogFormat` is a regex with named groups (`timestamp` required; `level`, `host`, `component`, `message`... optional) and a `strptime` layout. `FORMATS` holds `"apache"` (Apache error log) and `"openssh"` (syslog; the line has no level, so failures, invalid users and refusals are `warning`, the rest `info`). A format whose timestamp has no year takes `year=`. Pass your own `LogFormat` to `from_lines` for another format.

**OpenTelemetry.** `LogSearchApplication.from_otlp("logs.json")` reads OTLP JSON lines, as the `file` exporter of the OpenTelemetry Collector writes them. `service` is `service.name`, `host` is `host.name` (else `service.instance.id`), `component` is the scope name, `level` comes from the severity number (`trace` to `fatal`), `exception` joins the `exception.*` attributes, and times are UTC. `attributes` holds the other attributes as `key=value` lines, searched like the message; decimal numbers (timings) are left out. A message sent as a template (`user {id}`) gets its values, and `log_template` keeps the template. `raw` keeps the whole record as JSON. A line that is not OTLP raises `ValueError` with its number. `parse_otlp(lines)` gives the documents alone.

```python
app = LogSearchApplication.from_otlp("logs.json", storage=FileStorage("log-index")).build()
app.search("service:checkout level:error charge")
```

**Tokenisation.** `LOG_ANALYZER` splits on spaces, brackets, quotes and commas, then indexes each token whole and in parts: `198.51.100.23` is also `173 234 31 186`, `/etc/httpd/conf/x.properties` also `etc httpd conf x.properties x properties`, `org.apache.Foo` also `org apache foo`, `rhost=10.0.0.1` also `rhost 10.0.0.1 10 0 0 1`, and a UUID also its blocks. Hosts, file names and codes inside a longer token are kept whole too: `net::ERR_CONNECTION_REFUSED` is found by `ERR_CONNECTION_REFUSED`. A query goes through the same analyzer, so both forms match. This is not a structured log engine: log templates and exceptions are fields you fill with your own parser.

### OpenTelemetry Demo logs

`examples/datasets/otel_demo` indexes the logs of the [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo), an online shop made of a dozen services. The demo ships no log file: its README explains how to run it with Docker and have its collector write the logs to `logs.json`, with the `otelcol-logs-to-file.yml` given there.

```bash
python examples/datasets/otel_demo/index_otel_logs.py --logs logs.json --out otel-index --studio
```

The script prints the services, the levels and, for a few queries we wrote, the precision and recall against a regex. `--studio` then opens [Search Studio](studio) on the index. Each capture is different, so there is no reference baseline.

## Attribution

Open Facts data: [Open Food Facts](https://world.openfoodfacts.org), Open Beauty Facts and Open Pet Food Facts contributors, [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Credit the source, and share a derived database that you publish under the same license. Product pictures have their own license.

Data: [Wayfair WANDS](https://github.com/wayfair/WANDS), MIT License, Copyright (c) 2021 ecir2022. Please cite Chen et al., "WANDS: Dataset for Product Search Relevance Assessment", ECIR 2022.

Documentation data: [MDN Web Docs](https://developer.mozilla.org/) content by [Mozilla Contributors](https://github.com/mdn/content/graphs/contributors), prose under [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/), code examples CC0 (MIT before 2010-08-20). An index built from these pages is a derivative work: share it under CC-BY-SA with this credit.

OpenTelemetry Demo: [open-telemetry/opentelemetry-demo](https://github.com/open-telemetry/opentelemetry-demo), Apache-2.0, The OpenTelemetry Authors.

Amazon data: [Amazon Reviews 2023](https://amazon-reviews-2023.github.io/), Copyright (c) 2024 McAuley Lab, no license stated (see above). Please cite Hou et al., "Bridging Language and Items for Retrieval and Recommendation", arXiv:2403.03952 (2024).

Shopify data: [Shopify/product-catalogue](https://huggingface.co/datasets/Shopify/product-catalogue), Apache-2.0, Shopify.
