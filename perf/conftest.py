"""Fixtures for the CI micro-benchmark suite (run explicitly: ``pytest perf``)."""

from __future__ import annotations

import random

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage

N_DOCS = 2000
SEED = 1234
VOCAB = [f"w{i}" for i in range(300)]


def make_schema() -> fields.Schema:
    """Build the benchmark schema."""
    return fields.Schema(
        id=fields.ID(stored=True),
        title=fields.TEXT(stored=True),
        body=fields.TEXT,
        price=fields.NUMERIC(int, stored=True, sortable=True),
    )


def make_docs(n: int = N_DOCS, seed: int = SEED) -> list[dict]:
    """Return ``n`` deterministic synthetic documents."""
    rng = random.Random(seed)
    docs = []
    for i in range(n):
        body = " ".join(rng.choice(VOCAB) for _ in range(60))
        if i % 10 == 0:
            body += " alpha beta gamma"
        docs.append(
            {
                "id": str(i),
                "title": " ".join(rng.choice(VOCAB) for _ in range(5)),
                "body": body,
                "price": rng.randint(1, 10_000),
            }
        )
    return docs


def build_index(docs: list[dict]):
    """Index ``docs`` into a fresh RamStorage index and return it."""
    ix = RamStorage().create_index(make_schema())
    w = ix.writer()
    for d in docs:
        w.add_document(**d)
    w.commit()
    return ix


@pytest.fixture(scope="session")
def docs() -> list[dict]:
    """Synthetic documents."""
    return make_docs()


@pytest.fixture(scope="session")
def index(docs):
    """Prebuilt index shared by the search benchmarks."""
    return build_index(docs)


@pytest.fixture
def searcher(index):
    """Fresh searcher per test."""
    with index.searcher() as s:
        yield s
