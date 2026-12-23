---
title: "Index Introspection"
sidebar_position: 75
---

# Index Introspection

Describe an index as plain data: its fields, its statistics and its stored documents, page by page. It is meant for tools that show an index, such as Search Studio or an admin page. Everything is read-only and no score is computed.

> **Module:** `whoosh_modern.introspection`

## API

| Function | Returns | Behaviour |
|---|---|---|
| `describe_schema(schema)` | `list[FieldInfo]` | One entry per field, in schema order, then the dynamic (glob) fields. |
| `index_stats(index, top_terms=0)` | `IndexStats` | Document and segment counts, plus term statistics of the indexed text fields. |
| `browse(index, offset=0, limit=20)` | `DocumentPage` | A page of stored documents, in index order. Deleted documents are skipped. |

### FieldInfo

| Field | Meaning |
|---|---|
| `name` | Field name, or the glob (`"tag_*"`) for a dynamic field. |
| `type` | Field type class name (`TEXT`, `NUMERIC`, `VECTOR`...). |
| `kind` | `text`, `numeric` (dates too), `boolean`, `vector`, `sparse`, `stored` (stored only) or `other`. |
| `indexed`, `stored`, `unique` | Searchable, returned with hits, unique key. |
| `sortable` | The field has a column (fast sort and facets). |
| `scorable` | Field lengths are kept, so BM25 can score it. |
| `analyzer` | Analyzer class name, or `None`. |
| `dynamic` | `True` for a glob field. |
| `dimension` | Dimension of a dense vector field, when declared. |

`VECTOR` and `SPARSE` fields are detected by class name, so describing a schema never imports numpy.

### IndexStats

- `doc_count`, `deleted_count` (deleted but not merged away yet) and `segment_count`.
- `fields`: one `FieldStats` per indexed text field, in schema order: `distinct_terms`, `total_terms` and `average_length` (only for scorable fields, otherwise `None`), and `top_terms` as `(term, frequency)` pairs when `top_terms > 0`.
- Numeric fields are skipped: they index several terms per value, so their counts would mislead.
- Counting reads the whole term dictionary of each text field. Cache the result on large indexes.

### DocumentPage

`total` (live documents), `offset`, and `documents`, a list of `(docnum, stored fields)`. `limit` must be between 1 and `MAX_PAGE` (1000) and `offset` must not be negative, otherwise `ValueError` is raised. Reaching a page walks the document numbers before it, without reading their stored fields.

## Example

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.introspection import browse, describe_schema, index_stats

schema = Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True))
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(id="1", title="hello world")
    w.add_document(id="2", title="hello again")

for info in describe_schema(ix.schema):
    print(info.name, info.kind, info.stored)

stats = index_stats(ix, top_terms=3)
print(stats.doc_count, stats.fields[0].top_terms)

page = browse(ix, offset=0, limit=10)
print(page.total, page.documents)
```

## Dynamic fields in the core

`describe_schema` relies on the new core method `Schema.glob_items()`, which returns the `(glob, field_object)` pairs of the dynamic fields, sorted by glob.
