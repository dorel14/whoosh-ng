---
title: "Installation"
sidebar_position: 10
---

# Installation

## Prérequis

- Python 3.10+
- Aucune dépendance obligatoire (pur Python)
- Extras optionnels pour les fonctionnalités avancées

## pip install

```bash
pip install whoosh-ng
```

## Extras

| Extra | Description |
|-------|-------------|
| `models` | Intégration Pydantic, msgspec, SQLAlchemy et SQLModel (modèles et sources SQL de `whoosh_modern`) |
| `vector` | Providers vectoriels NumPy |
| `hnsw` / `faiss` | Index vectoriels approchés HNSW (hnswlib) et Faiss |
| `embeddings` | Providers d'embeddings : libembedding-ng et fastembed |
| `libembedding` / `fastembed` | Un seul backend d'embeddings |
| `embeddings-onnx` / `embeddings-sentence-transformers` | Backends ONNX Runtime ou sentence-transformers |
| `api` | Plugin FastAPI (`whoosh_fastapi`, `whoosh_admin`) |
| `metrics` | Métriques Prometheus |
| `postgres` | Drivers PostgreSQL (psycopg 3, asyncpg) pour `SQLAlchemyDataSource` ; aucun code de Whoosh-NG ne les importe |
| `s3` | Stockage S3 (boto3) |
| `lmdb` | Backend LMDB |
| `linguistic` / `fuzzy` / `phonetic` | Détection de langue, correspondance approchée, encodeurs phonétiques |
| `fast-stemming` | PyStemmer (stemmers en C) |
| `watch` / `yaml` | Surveillance de fichiers (watchdog), configuration YAML |

Il n'existe pas d'extra `all` : listez ceux dont vous avez besoin.

```bash
pip install "whoosh-ng[models,vector,embeddings,api]"
```

## Installation pour le développement

```bash
git clone https://github.com/your-org/whoosh-NG.git
cd whoosh-NG
uv sync --extra dev
```

## Vérification

```bash
uv run pytest tests/ -q
uv run ruff check .
uv run ruff format --check .
uv run pyright src/
```

## Prochaines étapes

- [Démarrage rapide](/core/quickstart)
- [Concepts fondamentaux](/core/core-concepts)
