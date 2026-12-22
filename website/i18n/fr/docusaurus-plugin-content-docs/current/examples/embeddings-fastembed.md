---
title: "Embeddings avec FastEmbed"
sidebar_position: 260
---

# Embeddings avec FastEmbed

Cet exemple montre comment utiliser **FastEmbed** pour produire des embeddings vectoriels denses dans Whoosh‑NG.

## 1. Installer les dépendances

```bash
pip install "whoosh-ng[embeddings]"
```

## 2. Vectorisation d'un seul champ

```python
from whoosh.fields import Schema, TEXT
from whoosh_modern import SearchApplication
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.embeddings.fastembed_provider import FastEmbedProvider

provider = FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5")
source = IterableSource(
    lambda: [
        {"title": "Whoosh-NG", "body": "Modern Python full-text search."},
        {"title": "FastEmbed", "body": "Lightweight embedding models."},
    ],
    schema=Schema(title=TEXT(stored=True), body=TEXT),
)

app = SearchApplication(
    source=source,
    embedding_provider=provider,
    embedding_fields=[{"source_field": "body", "target_field": "body_vector"}],
)
app.build()
```

## 3. Vectorisation de plusieurs champs

Chaque entrée de `embedding_fields` est traitée indépendamment : vous pouvez
vectoriser plusieurs champs dans la même exécution :

```python
app = SearchApplication(
    source=source,
    embedding_provider=provider,
    embedding_fields=[
        {"source_field": "title", "target_field": "title_vector"},
        {"source_field": "body", "target_field": "body_vector"},
    ],
)
app.build()
```

## 4. Inspecter les vecteurs stockés

```python
with app.index.searcher() as searcher:
    for stored in searcher.all_stored_fields():
        print(stored.get("title_vector"))
        print(stored.get("body_vector"))
```

## Notes

- Les champs vectoriels cibles sont ajoutés automatiquement au schéma comme champs `VECTOR`.
- Si un champ source est absent ou n'est pas une chaîne, il est ignoré silencieusement.
- Les erreurs du fournisseur sont absorbées pour ne pas casser le pipeline d'indexation.
  Voir le [guide des embeddings](/modern/embeddings#error-handling) pour la configuration
  des journaux.
