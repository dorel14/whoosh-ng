---
title: "Démarrage rapide"
sidebar_position: 2
---

# Démarrage rapide

## Installation

```bash
pip install whoosh-ng
uv pip install whoosh-ng
```

## Exemple basique

```python
from whoosh import index
from whoosh.fields import Schema, TEXT, ID

schema = Schema(id=ID(stored=True), content=TEXT())
ix = index.create_in("indexdir", schema)

with ix.writer() as w:
    w.add_document(id="1", content="hello world")
    w.add_document(id="2", content="goodbye world")

with ix.searcher() as s:
    results = s.search("world")
    for hit in results:
        print(hit["id"], hit.score)
```

## Avec plugins

```bash
pip install "whoosh-ng[vector,api]"
```

```python
from whoosh.plugins.manager import PluginManager

PluginManager.load_plugins()
print(PluginManager.default.list_plugins())
```

## Sources de données

```bash
pip install whoosh-ng
```

```python
import sqlite3
from whoosh_modern.data_sources.sql import SQLSource
from whoosh_modern.views import SearchView

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, body TEXT)")
conn.execute("INSERT INTO articles VALUES (1, 'Hello', 'hello world')")
conn.commit()

source = SQLSource(
    connection=conn,
    query="SELECT * FROM articles",
    allow_free_query=True,  # la politique de requête libre doit être explicite
)

vue = SearchView(name="articles", source=source)
ix = vue.build("indexdir")
```
