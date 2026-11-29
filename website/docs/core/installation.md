---
title: "Installation"
sidebar_position: 10
---

# Installation

## Requirements

- Python 3.10+
- No mandatory dependencies (pure Python)
- Optional extras for advanced features

## pip install

```bash
pip install whoosh-ng
```

## Extras

| Extra | Description |
|-------|-------------|
| `models` | Pydantic, msgspec, SQLAlchemy and SQLModel integration (`whoosh_modern` models and SQL sources) |
| `vector` | NumPy vector providers |
| `hnsw` / `faiss` | HNSW (hnswlib) and Faiss approximate vector indexes |
| `embeddings` | Embedding providers: libembedding-ng and fastembed |
| `libembedding` / `fastembed` | A single embedding backend |
| `embeddings-onnx` / `embeddings-sentence-transformers` | ONNX Runtime or sentence-transformers backends |
| `api` | FastAPI plugin (`whoosh_fastapi`, `whoosh_admin`) |
| `metrics` | Prometheus metrics |
| `postgres` | PostgreSQL drivers (psycopg 3, asyncpg) for `SQLAlchemyDataSource`; no Whoosh-NG code imports them |
| `s3` | S3 storage (boto3) |
| `lmdb` | LMDB backend |
| `linguistic` / `fuzzy` / `phonetic` | Language detection, fuzzy matching, phonetic encoders |
| `fast-stemming` | PyStemmer (C stemmers) |
| `watch` / `yaml` | File watching (watchdog), YAML configuration |

There is no `all` extra: list the ones you need.

```bash
pip install "whoosh-ng[models,vector,embeddings,api]"
```

## Development install

```bash
git clone https://github.com/your-org/whoosh-NG.git
cd whoosh-NG
uv sync --extra dev
```

## Verification

```bash
uv run pytest tests/ -q
uv run ruff check .
uv run ruff format --check .
uv run pyright src/
```

## Next Steps

- [Quick Start](/core/quickstart)
- [Core Concepts](/core/core-concepts)
