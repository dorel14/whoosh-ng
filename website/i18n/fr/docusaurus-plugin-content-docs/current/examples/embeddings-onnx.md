---
title: "Embeddings avec ONNX"
sidebar_position: 261
---

# Embeddings avec ONNX

Cet exemple montre comment utiliser **ONNX** pour produire des embeddings vectoriels denses dans Whoosh‑NG.

## 1. Installer les dépendances

```bash
pip install "whoosh-ng[embeddings-onnx]" onnx
```

## 2. Installer un modèle (via EmbeddingModelManager)

Avant d'utiliser un fournisseur ONNX, téléchargez et mettez en cache les fichiers du modèle
avec `EmbeddingModelManager`. Il gère pour vous les téléchargements depuis le HuggingFace Hub
et la gestion du cache :

```python
from whoosh_modern.embeddings import EmbeddingModelManager

manager = EmbeddingModelManager()
model_dir = manager.download("multilingual-e5-small")
print(manager.is_installed("multilingual-e5-small"))  # True
print(sorted(model_dir.glob("*.onnx")))               # [model.onnx]
```

Vous pouvez aussi gérer les modèles via la CLI :

```bash
whoosh-ng-models install multilingual-e5-small
whoosh-ng-models list
```

## 3. Vectorisation d'un seul champ

```python
from pathlib import Path

from whoosh.fields import Schema, TEXT
from whoosh_modern import SearchApplication
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.embeddings import EmbeddingModelManager, ONNXEmbeddingProvider

# Télécharger le modèle (ignoré s'il est déjà en cache)
manager = EmbeddingModelManager()
model_dir = manager.download("multilingual-e5-small")

# Résoudre le chemin du fichier .onnx
onnx_path = str(next(model_dir.glob("*.onnx")))

provider = ONNXEmbeddingProvider(
    model_path=onnx_path,
    tokenizer_dir=str(model_dir),
    pooling="mean",
    normalize=True,
)
source = IterableSource(
    lambda: [
        {"title": "Whoosh-NG", "body": "Modern Python full-text search."},
        {"title": "ONNX", "body": "Lightweight model runtime."},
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

## 4. Vectorisation de plusieurs champs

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

## 5. Inspecter les vecteurs stockés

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
