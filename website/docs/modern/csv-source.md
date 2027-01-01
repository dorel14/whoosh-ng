---
title: "CSV source: options, types and checkpoints"
sidebar_position: 75
---

# CSV source: options, types and checkpoints

> **Module:** `whoosh_modern.data_sources.fast_csv` (`FastCSVSource`), `csv_options` (`CSVOptions`), `checkpoint` (`Checkpoint`, `FileCheckpointStore`)

`FastCSVSource` reads delimited files. The defaults behave as before (header on
the first row, no conversion, every value a string). The options below make it
fit real-world files: no header, quoting, null markers, typed columns, invalid
lines, resumable scans and lookups by id.

## Options

```python
from whoosh_modern.data_sources.csv_options import CSVOptions
from whoosh_modern.data_sources.fast_csv import FastCSVSource

source = FastCSVSource(
    "orders.csv",
    delimiter=";",
    id_field="id",
    options=CSVOptions(null_values=("", "NULL"), on_bad_line="report", infer_types=True),
)
```

| Option | Default | Meaning |
|---|---|---|
| `delimiter` (source argument) | `","` | One character, or `"auto"` to detect `,` `;` tab or `|`. `.tsv` and `.tab` files default to tab. |
| `decimal_separator` | `"."` | `","` reads `3,14` as 3.14; `"auto"` means `","` when the delimiter is `;`. |
| `has_header` | `True` | First row holds the column names. Without it, columns are `column_1`, `column_2`... |
| `quotechar` | `"` | Quote character (one character). |
| `escapechar` | `None` | Escape character (one character). |
| `null_values` | `()` | Cells equal to one of these strings become `None`. |
| `date_format` | `None` | `strptime` format of dates; `None` means ISO 8601. |
| `on_bad_line` | `"lenient"` | `"lenient"` keeps uneven rows (extra cells as `extra_N`) and lists them; `"error"` raises; `"skip"` drops the row; `"report"` drops it and lists it. |
| `on_bad_value` | `"reject"` | With `infer_types`, a value of the wrong type drops its row (`"reject"`) or stays as text in a row that is kept (`"keep"`). |
| `type_tolerance` | `0.0` | Share of the sampled values that may not match the type of their column. `0.1` keeps a column of numbers with a few `n/a`. |
| `infer_types` | `False` | Detect bool, int, float, date and datetime columns and convert them. |
| `discovery_sample_size` | `None` | Rows used for discovery; `None` uses `sample_size` (5 by default). |

With `DataSourceConfig`, put the same keys in `options`:

```python
DataSourceConfig(type="csv", path="orders.csv", options={"has_header": False, "on_bad_line": "skip"}).create()
```

An invalid option raises `ConnectorConfigError` when the source is built.

## French / European CSV files

Files exported in France and much of Europe use `;` as delimiter and `,` as
decimal mark; English-language files use `,` and `.`.

```python
source = FastCSVSource(
    "export.csv",
    delimiter="auto",            # detects ; here
    encoding="cp1252",           # Excel "CSV" export; use "utf-8" for UTF-8 files
    options=CSVOptions(decimal_separator="auto", infer_types=True),  # "3,14" -> 3.14
)
source.delimiter_info()
# {'configured': 'auto', 'delimiter': ';', 'method': 'sniffer', 'ambiguous': False}
```

- **`delimiter="auto"`** reads the first 64 KB (up to 100 lines) and asks
  `csv.Sniffer` to choose among `,` `;` tab and `|`. Its answer is kept only if
  the sample splits into the same number of columns (at least two) on 80 % of
  lines and no other candidate does as well; otherwise the candidate with the most
  consistent column count wins. If none is consistent (one-column file, empty
  file, tie such as `a,b;c`), the source falls back to `,` and
  `delimiter_info()["ambiguous"]` is `True`: show it to the user and let them
  set the delimiter. `metadata()` gives `delimiter` (in use),
  `delimiter_configured` and `delimiter_detected`.
- The default stays `","` so existing configurations are unchanged; `"auto"` is
  opt-in. For a `DataSourceConfig`, the default `","` yields to a `.tsv` or `.tab`
  extension; any other explicit delimiter wins.
- **TSV:** use a `.tsv` / `.tab` file, `delimiter="\t"`, or `type="tsv"` in a
  configuration (same class, tab delimiter, same options).
- **Decimal comma:** with `decimal_separator=","`, `3,14` is a float and a cell
  containing a dot (`1.5`, `1.234,5`) is not read as a number. Thousands
  separators are not supported.
- **Encoding:** Excel's "CSV" export is usually `cp1252`. A UTF-8 byte order
  mark is skipped transparently with `encoding="utf-8"` (or `"utf-8-sig"`).

## Invalid lines

A row is invalid when its number of fields differs from the header, when it
cannot be parsed (for example a stray quote), or, with `infer_types`, when a
value does not fit its column. The default `"lenient"` mode keeps the historical
behaviour: the header defines the columns. A short row yields only the
columns present (the others are absent, not empty). A long row is kept in full:
each cell beyond the header becomes a field `extra_1`, `extra_2`... in order
(no leading underscore, since Whoosh forbids it). If the header already has a
column named `extra_1`, the next free number is used, so a real column is never
overwritten. `get`, `iter_changes` and `discover_schema` (as text, when the
sample has long rows) include these fields. Nothing is raised, and both kinds of
row are counted and listed in the report. For new pipelines prefer `"report"` or `"error"`. Blank lines are ignored. After a scan,
`source.bad_line_report()` gives `rows_read`, `bad_count` and, with
`on_bad_line="report"` or `"lenient"`, the first 1000 offending rows (`line`, `reason`, `raw`).
`document_count()`, sampling and the `get` index skip invalid rows silently.

A file that cannot be decoded with `encoding` always raises `DataSourceError`.

## Type discovery

With `infer_types=True`, `discover_schema()` looks at `discovery_sample_size`
rows (raise it to 100 or more for files whose first rows are not typical) and
gives each column the narrowest type all its values accept:

| Values | Type | Whoosh field |
|---|---|---|
| `true` / `false` | bool | `BOOLEAN` |
| `12`, `-3` | int | `NUMERIC(int)` |
| `1.5`, `2e3`, ints and floats mixed | float | `NUMERIC(float)` |
| `2024-01-02` | date | `DATETIME` |
| `2024-01-02T10:00:00`, or `date_format` with a time | datetime | `DATETIME` |
| anything else | text | as before |

Numbers with a leading zero (`007`) stay text, so identifiers and zip codes are
not corrupted. Empty cells are ignored when inferring and become `None`. Dates
are returned as `datetime` (midnight for a date). `source.column_types()` returns
the discovered kind of each column. Columns listed in `overrides` always win
and are not converted. A value that no longer fits its column further down the
file is an invalid line.

## Lookup by id

`get(doc_id)` builds, on first use, an index from id to byte offset (one pass,
memory proportional to the number of ids), then seeks directly to the row.
The index is rebuilt when the file changes. Ids are compared as strings. For a
duplicated id the first row wins; `duplicate_ids()` lists them.

## Resumable scans and checkpoints

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore

store = FileCheckpointStore(".checkpoints")
for doc in source.scan_from(store=store, key="orders"):
    writer.add(doc)
```

A `Checkpoint` holds the byte `offset`, the `line` number, the last incremental
`cursor`, a `tie_break` and free `extra` data. `FileCheckpointStore` writes one
JSON file per key atomically (temporary file, flush, `os.replace`), so a crash
never leaves a half-written file. Implement the `CheckpointStore` protocol
(`load`, `save`, `delete`) to keep checkpoints elsewhere.

`scan_from` resumes after the stored checkpoint, saves every `save_every`
documents (1000 by default) and when the generator ends or is closed. The
checkpoint covers the documents you have finished with: the one being handled
at a crash is delivered again (at-least-once), so make indexing idempotent, for
example with `id_field`. A checkpoint is refused with `DataSourceError` if the
file was replaced (its first line changed) or truncated; appending rows is fine.
Offsets need an encoding where a newline is one byte (UTF-8, Latin-1... but not
UTF-16); `capabilities_of` reports `CHECKPOINT` and `GET_BY_ID` accordingly.

## Incremental reads

Set `incremental_field`, then call `iter_changes(since)`. `since` is `None`
(everything), a value (strictly after it) or a `(value, line)` tuple or a
`Checkpoint` (strictly after that position). Numbers, ISO dates and
`date_format` dates compare as such, other values as text. Rows that share the
same value are ordered by line, so a run that stopped in the middle of a group of
equal timestamps loses and repeats nothing:

```python
changes = list(source.iter_changes(None))
saved = source.checkpoint          # highest (value, line) seen
later = list(source.iter_changes(saved))
```

The whole file is read each time and rows need not be sorted. A CSV file cannot
show deletions, so none are reported. `incremental_field` must be a column
(`DataSourceError` otherwise) and `validate()` checks it.

## Behaviour notes

- Uneven rows are still tolerated by default (`on_bad_line="lenient"`); long rows
  now keep their extra cells as `extra_N` fields instead of dropping them.
- Fixes: blank lines no longer produce empty documents, and `iter_changes`
  used to yield nothing; it now filters on `incremental_field`. `INCREMENTAL` is
  only reported when `incremental_field` is set.
- `FastCSVSource` now implements `get`, so it reports `GET_BY_ID`; ids are
  strings unless `infer_types` converts them.

## See also

- [Data source contract and connector registry](./data-source-manager.md) — contract shared by all sources
- [Async SQLAlchemy source](./data-sources-async.md) — async database source
- [Data Sources](../examples/data-sources.md) — examples for every source
