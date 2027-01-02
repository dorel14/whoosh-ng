---
title: "Search Studio"
sidebar_position: 280
---

# Search Studio

Search Studio is a NiceGUI workbench to explore whoosh-NG indexes. It is an
separate distribution, `whoosh-ng-studio`, versioned on its own from 0.1.0
(which requires whoosh-NG 8.0.0). The home page lists every index with its
document count and fields; each card opens the index explorer at
`/index/<name>`, with three tabs:

- **Schema**: every field with its type, kind (text, numeric, vector...),
  and whether it is indexed, stored, unique, sortable or scored, and its
  analyzer.
- **Statistics**: live and deleted documents, segments, and for each indexed
  text field its distinct terms, total terms and average length. The most
  frequent terms of a field are read on demand with its **Calculer** button,
  since that scans the field's term dictionary; identifiers and unique keys
  have no button (each value is in one document).
- **Documents**: the stored documents, 20 per page, in index order.

The **Datasets** section (`/datasets`) lists the dataset definitions of a
`FileDatasetStore` with their connector, id field, version and the problems
found by `Dataset.validate()`; `/dataset/<name>` shows the source (options hold
secret references only, never values), the problems and the field mapping.

The side menu groups the pages: **Explorer** (Index, Datasets), **Rechercher**
(Requête, Comparer, Évaluer) and **Administrer** (Opérations). From the page of
an index, the three search pages open on that same index.

The **Query Studio** page (`/query`, or `/query/<name>` for one index; menu
entry "Requête") runs searches. Add `?q=text` to the address to run a query at
once. Less used settings are folded under **Options**, whose label counts those
you changed. Three modes are offered:

- **Lexical** (BM25): options for the fields searched, all terms or any term,
  and a sort by a sortable field, ascending or descending.
- **Vector** and **hybrid**: they need a `SearchApplication` with a vector
  provider and an embedding provider registered in the `SearchHub` (`LocalBackend(hub)`).
  Hybrid fuses both channels with RRF or weighted fusion (`alpha`), with
  optional reranking. On a plain index these modes are disabled.

Each page shows 10 hits. The table starts with the rank, the id, up to three
telling stored fields (the title first, then short values), the score that ranks
the hits and where the query matched. **Colonnes** shows or hides any other
stored field or score, and your choice holds from page to page. The id is the
`id` field, else the only unique stored field (`product_id`...), else the
document number. For lexical search the total is shown; **Requête analysée**
unfolds the query as the engine parsed it. In hybrid mode, a stage that did not
find the document shows an empty cell, not 0. Typed queries are bounded by
`STUDIO_LIMITS` (`QueryLimits()`: no leading wildcard, bounded clauses and
nesting) and by 100 hits per page; a costly query shows a message instead of
running.

Lexical and hybrid results have a **Trouvé dans** column: for each field, the
query terms found in it (`title : python`). It comes from the engine's matched
terms, so it works even when the fields are not stored. A hybrid hit found only
by the vector search leaves it empty.
A note says when the index stores no field: stored fields then cannot be shown,
but the id, the scores and the matched terms still are.

The facets, in the side panel under the menu (the **Facettes** button opens it on a narrow screen), list the values of the `KEYWORD` and
`BOOLEAN` fields, and of the `ID` fields whose values several documents share
(a class, a category path: at most 1000 values), with the number of matching documents counted by the
engine. Each field shows its 5 most frequent values; **Afficher plus** opens the
whole list (up to 20) in a scrolling box, and **Afficher moins** goes back to the
top 5, without a new search. A click on a value
filters the results. Values of one field are alternatives, and different fields
must all match. Active filters appear as removable chips above the results, with **Tout effacer**.
Facets apply to lexical and hybrid search only (vector search takes none), and
the counts follow the active filters. A field's counts apply the filters of
the other fields but not its own, so after picking one value of a field its
other values stay listed, with the number of documents each would add.

When the application declares languages (`EcommerceSearchApplication(languages=...)`),
a **Langue** list searches the names of one language, among the documents that have it.
It applies to lexical and hybrid search; vector search covers every language, so the
list is hidden there. Your own application can offer it with the `languages` property and
`language_scope()`.

**Accepter les fautes**, under Options, also finds the close spellings of each word
(see [typo tolerance](search-application#typo-tolerance)).

The search bar helps while you type, from two letters: up to 4 completions of the last word,
taken from the fields that name a document (`title`, `product_name`...), and the first 3
documents. ↑ ↓ and Enter choose one; a document opens in its sheet. An empty bar shows the last
5 searches of the tab on this index. When a search finds nothing because of an unknown word,
**Essayez avec** offers the corrected query, only if it finds something.

### Ready-made searches

Give `run()` the searches to offer on each index. They are listed on the page before the
first search, then stay under **Exemples**:

```python
from whoosh_ng_studio import LocalBackend, Scenario, run

run(
    LocalBackend(hub),
    scenarios={
        "open-facts": [
            Scenario("En français", "shampooings cheveux secs", language="fr"),
            Scenario("Par le sens", "quelque chose pour laver mon chien", mode="vector",
                     hint="Aucun mot commun"),
        ]
    },
)
```

A scenario resets the options and the filters, then runs with its own settings. Those that the
index cannot run (no vectors, unknown language) are left out.

The index and dataset values come
from `whoosh_modern.introspection`.

> **Module:** `whoosh_ng_studio` (separate distribution `whoosh-ng-studio`, folder `studio/`)

### Names of the fields

Give `run()` the names to show in place of the field names, by index:

```python
run(
    LocalBackend(hub),
    labels={"open-facts": {"product_name": "Nom", "brands": "Marque", "brands_text": "Marque"}},
)
```

They appear in the table, the facets, the options and the sheet of a result. Labelled fields
come first, in the order given; fields that share a name are one entry in **Trouvé dans**. A
typed prefix (`brands:`) still uses the field name.

## Hit detail and comparison

Click a row, or its id, to open the sheet of the hit beside the table. Its arrows
go to the previous and next hits. It holds:

- a plain-French summary: for each field, the terms found and their share of the
  score, the terms that stand out as rare or very common, the
  stages of a hybrid search, and the rerank move when a reranker moved the hit;
- a table of the stages: score, rank in that stage (1-based), and `hors des premiers`
  for a lexical or vector stage whose first results, the ones hybrid mode fuses, do not hold the document;
- every stored field, in full, with links for https addresses; with `run(..., images=True)`, the picture at the stored `image_url` (off by default: the browser then asks it to the site that holds it);
- under **Détail technique**, the BM25 score tree as an expandable tree (each
  node: score, what it does, BM25 values), then under **Texte brut** the raw engine explanation (`SearchExplanation`: parsed query, terms, BM25 score
  tree, vector, fusion and rerank). Lexical hits get the BM25 tree; hybrid hits
  get every stage. Vector hits have no explanation, only the provider's
  similarity.

The **Comparer** page (`/compare`, or `/compare/<name>`) runs one query with two
strategies, A and B, each with its own mode, all or any terms, fusion (RRF or
weighted, with `alpha`) and reranking. Both rankings appear side by side. The
**Rang en face** column gives each document's rank in the other ranking, or
`absent` if the other ranking does not return it. Without vectors and an
embedder, both strategies are lexical, so you compare all terms with any term.

Studio computes no score: every value comes from the engine.

## Create a dataset from a file

```bash
whoosh-ng-studio --workspace my-data
```

**Datasets > Nouveau dataset** turns a file into a searchable index, on one page:

1. **File**: drop a CSV, TSV, JSON, JSON Lines or Parquet file (500 MB at most), or name a file of a `--source-root` directory. The separator, the encoding (UTF-8, UTF-16 or Windows-1252) and the decimal comma are detected; the date format is a setting, since `03/04/2026` has two readings.
2. **Fields**: Studio reads 1,000 rows and proposes what each field is for: text, values (a facet), number, date, true/false, shown only, or left out. Change what does not fit. E-mail and web addresses, phone numbers, EANs, postal codes, UUIDs and IP addresses are recognized: they stay text, keep their zeros and are [found however they are written](./structured-identifiers.md). A box adds a facet on the domain or the department, and the country of phone numbers and postal codes can be changed. **Identifier**: each row needs one. Studio proposes the key of the table, a unique column, or else the smallest group of two or three columns that are unique together, such as order and line; the document is then called `1001|2`. It says how many of the rows read share an identifier or have none, and you choose the columns in the end.
3. **Name**: choose the language of the texts if you want "chaises" to find "chaise" and accents to be optional, then **Créer et indexer**.

What was not indexed as written is said at the end: rows refused, rows that share an identifier (the last one is kept), and values that could not be read. Such a value is left out, its row is kept. If the creation fails, nothing is kept and the name stays free.

The workspace holds the definitions, the indexes and a copy of each uploaded file. Start Studio with the same `--workspace` to find them again. To take in a new version of a file of a `--source-root` directory, run a full synchronization in **Opérations**: rows are added or updated, never deleted.

### Index a database table

```bash
pip install 'whoosh-ng[sql]' 'psycopg[binary]'    # and the driver of your database
whoosh-ng-studio --workspace my-data --connection erp=env:ERP_URL
```

Each `--connection NAME=URL` gives Studio a database, as a SQLAlchemy URL. Nobody types a URL or a query in the browser: **Nouveau dataset > Base de données** offers these names, then their tables. A password in clear is refused: put the whole URL in an environment variable (`env:ERP_URL`), or only the password (`'erp=postgresql+psycopg://app:${env:ERP_PASSWORD}@host/shop'`, with quotes so that the shell leaves it alone). The dataset keeps the reference, never the value.

- The session is read-only and each page of rows may take one minute at most. Use an account that may only read the tables to index: Studio offers every table that the account sees.
- The key of the table is the identifier, even when it has several columns. If the table declares none, choose the columns that tell two rows apart: the database checks them on every row before the indexing, which is refused if some are empty or repeated. An index on these columns makes the reading faster.
- Views are not offered.
- **Date de modification** is a column that grows each time a row changes. With it, an incremental synchronization reads only what is new. Rows where it is empty need a full synchronization, and rows deleted from the table stay in the index until **Enregistrer et réindexer**.

### Index a web API

```bash
export CRM_TOKEN=...
whoosh-ng-studio --workspace my-data --api crm=https://crm.example.com/v1 --api-auth crm=bearer:env:CRM_TOKEN
```

Each `--api NAME=URL` gives Studio the address of an API. In **Nouveau dataset > API web**, choose the name, then type a path under this address, such as `products?active=1`. A path that leaves the address is refused, and so is a redirection or a next page on another server: the key is sent nowhere else. `--api-auth` takes `NAME=bearer:env:TOKEN`, `NAME=basic:USER:env:PASSWORD` or `NAME=header:X-API-Key:env:KEY`; a key in clear is refused.

Studio reads the first response with a `GET` request, then shows:

- **Liste de documents**, when the response holds several lists of objects.
- **Pagination**: a link to the next page or a cursor is recognised. A page number or an offset cannot be guessed: choose it, and give the names that the API uses (`page`, `size`, `offset`, `limit`...). Studio warns when the API announces more documents than what is read.

Nested objects become fields of their own (`brand.name` is called `brand_name`). The API is read in full at each synchronization; documents that disappeared from it stay in the index until **Enregistrer et réindexer**.

### Describe your own codes

Product references, warehouse locations, batch numbers: **Codes métier** describes them once, and Studio then recognizes them in your data. In a new dataset, **Décrire un nouveau code…**, at the end of the uses of a field, does the same with the values of the column. A workspace is needed.

- **Simple**: paste some examples. Studio proposes the parts (fixed text, digits, letters, lengths); name them, say which ones can be searched alone, and choose a facet.
- **Expert**: the cleaning steps in order, the regular expression of the whole code, more parts with their own expression, lengths, characters, check digit, and the JSON to copy or paste. An expression that could block the search is refused.

Both write the same description, and the examples are tried at every change. One that says more than the simple form can show stays in expert. An index keeps the description it was made with: after a change, change and index its dataset again. A code that a dataset uses cannot be deleted.

The descriptions are JSON files in `codes/` of the workspace. An application loads them with [`DefinitionStore`](custom-identifiers.md#from-examples-and-from-studio).

### Change or delete a dataset

On the page of a dataset created in this workspace:

- **Modifier** opens the same page with its current choices. Change the use, the name or the language of a field, or give another file: the fields found in both keep their settings, and the page lists those that appear or disappear. **Enregistrer et réindexer** builds a new index next to the current one, which answers searches until the new one is complete. If the indexing fails, the dataset stays as it was. The new index holds the rows of the file and nothing else, so this is also how rows removed from a file leave the index.
- **Supprimer** asks for a confirmation, then erases the definition, the index, the history and the uploaded file, for good. A file of a `--source-root` directory and the backups of the index are kept.

Neither is possible while the dataset is being synchronized, nor for datasets given with `--datasets`.

From Python: `LocalBackend(hub, workspace=Workspace("my-data", source_roots=[...]))`.

## Operations

The **Opérations** page (`/operations`, menu entry
"Opérations") runs the services given to `LocalBackend`, one tab each. A tab appears only if its service was
given; with none, the page says so:

- **Synchronisation** (needs `sync=SyncManager`): pick a dataset and run an
  incremental or full sync (`Incrémentale` or `Complète`). The history lists the
  latest runs with start, end, mode, trigger, status (running, succeeded,
  partial or failed), rows read, created, updated and deleted, and errors. The
  error samples of the latest run appear below it.
- **Enrichissement** (needs `enrichment=SqliteEnrichmentStore`): each queue (index
  id and kind) with its waiting, failed and total jobs, its progress, and whether
  it is paused or active. Pause or resume a queue, or refresh the list.
- **Sauvegardes** (needs `backups=<directory>`, one subdirectory per index): back
  up an index now (a `SearchApplication` backs up its state too), list its
  backups (date, generation, files, signed, id), and verify any of them end to end.

Studio never restores or deletes a backup: use `SearchApplication.restore` or the
backup CLI for that. Sync, backup and verify run off the UI event loop.

These are write operations. As for the whole Studio, `auth` is required outside
localhost.

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import FileDatasetStore
from whoosh_modern.enrichment import SqliteEnrichmentStore
from whoosh_modern.sync import FileJobStore, SyncManager
from whoosh_ng_studio import LocalBackend

backend = LocalBackend(
    hub,
    FileDatasetStore("datasets"),
    sync=SyncManager(store, index, FileJobStore("jobs"), FileCheckpointStore("checkpoints")),
    enrichment=SqliteEnrichmentStore("enrichment.sqlite"),
    backups="backups",
)
```

See [Evaluating search quality in Studio](studio-evaluation) for the **Évaluer** page.

## Install and run

```bash
pip install whoosh-ng-studio
whoosh-ng-studio [PATH ...] [--workspace DIR] [--source-root DIR] [--connection NAME=URL] [--api NAME=URL] [--api-auth NAME=AUTH] [--datasets DIR] [--eval-root DIR] [--data-dir DIR] [--port N] [--no-browser]
```

| Option | Behaviour |
|---|---|
| `PATH` | A directory holding an index is registered under its directory name. Any other directory is scanned: one index per subdirectory. |
| `--port N` | TCP port (default `8080`). |
| `--workspace DIR` | Directory where Studio creates datasets and their indexes. Without it, creation is off. |
| `--source-root DIR` | Directory whose files may be indexed in place (repeatable, with `--workspace`). |
| `--connection NAME=URL` | Database whose tables may be indexed (repeatable, with `--workspace`). No password in clear. |
| `--api NAME=URL` | Web API whose JSON documents may be indexed (repeatable, with `--workspace`). |
| `--api-auth NAME=AUTH` | How to sign in to this API. No key in clear. |
| `--datasets DIR` | Directory of a `FileDatasetStore` (dataset definitions). |
| `--eval-root DIR` | Directory evaluation query files may be read from on the server (repeatable). Without it, only uploads are offered. |
| `--data-dir DIR` | Where Studio keeps its data, such as evaluation runs (default `./.whoosh-ng-studio`). |
| `--no-browser` | Do not open a browser tab. |

## Security

- The command binds to `127.0.0.1`.
- `run(..., host=<non-loopback>)` raises `ValueError` unless you pass `auth`.
- `auth` is a fast, synchronous callable `(starlette HTTPConnection) -> bool`. It runs on every HTTP request (failure answers 401) and every WebSocket request (the socket is closed with code 1008).
- Index files use pickle: only open directories you control.

```python
from whoosh_ng_studio import LocalBackend, run

run(
    LocalBackend.from_paths(["indexes/"]),
    host="0.0.0.0",
    auth=lambda conn: conn.headers.get("authorization") == "Bearer <token>",
)
```

## Python API

| Name | Behaviour |
|---|---|
| `LocalBackend.from_paths(paths, datasets=None)` | Opens the indexes found at `paths` (rules above) and, with `datasets`, the `FileDatasetStore` in that directory. Raises `NotADirectoryError` if a path is not a directory. |
| `LocalBackend(hub, datasets=None, *, sync=None, enrichment=None, backups=None)` | Same, from a `SearchHub` and any `DatasetStore`. Keyword-only services turn on the operations: `sync` a `SyncManager`, `enrichment` a `SqliteEnrichmentStore`, `backups` the backup directory (one subdirectory per index). |
| `LocalBackend(hub)` | In-process backend over a `whoosh_modern.searching.hub.SearchHub`; its targets may be an `Index` or a `SearchApplication`. |
| `StudioBackend` | Protocol used by the pages: `indexes() -> list[IndexSummary]` (registration order), `schema(name)`, `stats(name, top_terms=10)`, `browse(name, offset=0, limit=20)`, `datasets()`, `dataset(name)`, `dataset_issues(name)`, `capabilities(name)`, `query(name, request)`, `explain(name, request, hit)` (a `SearchExplanation`, or `None`) and `close()`. Per-index methods raise `UnknownIndexError` and per-dataset methods `UnknownDatasetError` for an unknown name. Operations: `operations() -> Operations`, `sync_history(dataset, limit=20)` (newest first), `sync(dataset, mode="incremental")` (returns a `SyncRun`), `enrichment_status()`, `set_enrichment_paused(index_id, kind, paused)`, `backups(name)` (oldest first), `backup(name)` and `verify_backup(name, backup_id)` (both return a `BackupManifest`). |
| `IndexSummary` | Frozen dataclass: `name`, `doc_count`, `fields` (schema order). |
| `Operations` | Frozen dataclass of booleans `sync`, `enrichment` and `backups`: true when the matching service was given to `LocalBackend`. |
| `OperationUnavailableError` (`RuntimeError`) | Raised by an operation method whose service was not given to `LocalBackend`. |
| `QueryRequest`, `QueryResults`, `QueryHit` (module `whoosh_ng_studio.query`) | The query sent by the page (`text`, `mode`, `fields`, `group`, `limit`, `offset`, sort, fusion `method` and `alpha`, `rerank`), the page of results (`hits`, `total` for lexical search only, `parsed`) and one hit (`rank`, `doc_id`, `scores`, `fields`, `ranks` (stage to 0-based rank, hybrid) and `docnum` (lexical document number)). |
| `explain_hit(target, request, hit)` (module `whoosh_ng_studio.query`) | The explanation of one hit returned by `run_query`: a `SearchExplanation`, or `None` for a vector hit. Raises `QueryTooCostlyError` beyond the Studio limits. |
| `build_root(backend)` | Returns the root function for `ui.run` or `user_simulation`. |
| `run(backend, *, host="127.0.0.1", port=8080, auth=None, show=True)` | Starts the server and blocks. The backend is closed on shutdown. |

## Testing your own pages

NiceGUI's simulated user needs no browser. With pytest-asyncio
(`asyncio_mode = "auto"`):

```python
from nicegui.testing import user_simulation
from whoosh_ng_studio import build_root

async def test_home(backend):
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        await user.should_see(marker="index-books")
```

## Boundary

The engine never imports Studio or NiceGUI. Studio uses only the public
whoosh-NG API, and pages reach the engine through `StudioBackend`.
