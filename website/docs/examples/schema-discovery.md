---
title: "Schema Discovery"
sidebar_position: 247
---

# Schema Discovery

Schema discovery infers Whoosh `Schema` from data source results. It operates on **actual result metadata and sample documents**, not SQL syntax.

## How It Works

### From Result Sets

```python
from whoosh_modern.schema_discovery import SchemaDiscovery
import sqlite3

conn = sqlite3.connect("benchmark/benchmark_data.db")
cursor = conn.cursor()
cursor.execute("PRAGMA table_info(reuters_articles)")
columns = [(row[1], row[2]) for row in cursor.fetchall()]
# [("id", "INTEGER"), ("article_date", "TEXT"), ("headline", "TEXT"), ...]

schema = SchemaDiscovery.from_result_set(columns)
```

### From Sample Documents

```python
from whoosh_modern.data_sources.sql import SQLSource

source = SQLSource(
    connection=conn,
    query="SELECT * FROM reuters_articles LIMIT 10",
    allow_free_query=True,
)

# Get a few documents
docs = list(source.iter_documents())[:10]

# Infer schema from document values
schema = SchemaDiscovery.from_sample(docs)
```

### Detect ID Field

```python
id_field = SchemaDiscovery.detect_id_field(dict(schema))
# Returns "id" if an ID field is found, otherwise None
```

### Optimized Schema Discovery

```python
# Infer schema with optimization rules applied
# - drops non-searchable TEXT fields
# - converts TEXT fields ending in "id" to ID
# - converts boolean-like TEXT fields to BOOLEAN
schema = SchemaDiscovery.from_sample_optimized(
    docs, searchable_text=["title", "content"]
)
```

### Field options

By default `from_sample` returns fields with default options (nothing stored).
The keyword-only options build every inferred field with the settings you need,
so the schema can be used as is to create the index:

```python
from whoosh.analysis import CharsetFilter, StandardAnalyzer
from whoosh.support.charset import accent_map

schema = SchemaDiscovery.from_sample(
    docs,
    stored=True,                                      # every field is stored
    text_analyzer=StandardAnalyzer() | CharsetFilter(accent_map),  # TEXT fields
    keyword_options={"commas": True, "lowercase": True},           # KEYWORD fields
)
```

With any of these options, `NUMERIC` fields keep the inferred number type
(`2.5` gives `NUMERIC(float)`). `from_sample_optimized` accepts the same
options. `overrides` still win over inference.

## SQL Type Mapping

| SQL Type | Whoosh Field |
|----------|-------------|
| `VARCHAR`, `TEXT`, `CHAR`, `STRING_AGG` | `TEXT` |
| `INTEGER`, `BIGINT`, `SMALLINT`, `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `NUMERIC` |
| `FLOAT`, `DOUBLE`, `DECIMAL` | `NUMERIC` |
| `BOOLEAN` | `BOOLEAN` |
| `DATE`, `TIMESTAMP` | `DATETIME` |
| `UUID` | `ID` |
| `JSON`, `ENUM` | `KEYWORD` |

## Duplicate Column Detection

`from_result_set` raises `SchemaDiscoveryError` on duplicate column names.

```python
columns = [
    ("id", "INTEGER"),
    ("headline", "TEXT"),
    ("id", "INTEGER"),  # Duplicate!
]

try:
    schema = SchemaDiscovery.from_result_set(columns)
except SchemaDiscoveryError as e:
    print(f"Duplicate column: {e.field}")
```

Use explicit SQL aliases to avoid duplicates:

```sql
SELECT
    p.id AS product_id,
    c.id AS category_id
FROM products p
JOIN categories c ON p.category_id = c.id
```

## Contractual schema

Inference guesses; a contract states. Declare the types you care about and let
discovery handle the rest. Overrides always win over inference.

```python
from whoosh_modern.data_sources.json import JSONSource

source = JSONSource(
    "songs.json",
    overrides={"genre": "text", "year": "numeric"},  # aliases or field instances
    exclude=["internal_notes"],
)
```

Aliases: `text`, `keyword`, `id`, `numeric`, `datetime`, `boolean`, `stored`. An
override naming an unknown column raises `ValueError` listing the available
columns. `SchemaDiscovery.from_sample`, `from_result_set` and `apply_contract`
accept the same `overrides` / `exclude` arguments; `SearchApplication(fields=...)`
and `SearchView(fields=...)` accept aliases too.

At indexing time every value is coerced to the declared field type
(`"1999"` becomes `1999` for NUMERIC, ISO strings become `datetime` for
DATETIME), so numeric ranges work. A value that cannot be coerced raises
`ValidationError`.

### Detecting schema drift

```python
from whoosh_modern.schema_discovery import compare_schemas, schema_fingerprint

schema_fingerprint(schema)          # stable sha256, independent of field order
diff = compare_schemas(old, new)    # SchemaDiff(added, removed, changed)
print(diff.summary())
```

When `SearchApplication` opens an existing index whose schema differs from the
configured one, `on_schema_change` decides what happens:

| Value | Behaviour |
|---|---|
| `"error"` (default) | raise `SchemaMismatchError` (the diff is in `exc.diff`) |
| `"rebuild"` | recreate the index with the new schema |
| `"warn"` | log a warning and keep the existing index |
| `"ignore"` | keep the existing index silently |
