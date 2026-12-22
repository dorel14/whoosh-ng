---
title: "Field Caches"
sidebar_position: 16
---

# Field caches

Whoosh 2.x pre-computed document order in *field caches*
(`whoosh.filedb.fieldcache`). That module no longer exists, and neither do
`set_caching_policy()` and `FieldCachingPolicy`.

Sorting and faceting now read per-document *column* data written at indexing
time. To sort or facet on a field, declare it `sortable=True` in the schema:

```python
from whoosh import fields

schema = fields.Schema(title=fields.TEXT(stored=True), price=fields.NUMERIC(sortable=True))
```

Columns are stored in the index segment, so there is nothing to generate,
cache or expire at search time.

## See also

- [Sorting](/core/sorting) — Facets and sort keys
- [API: sorting](../api/sorting) — Sorting and faceting reference
