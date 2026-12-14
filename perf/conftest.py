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


# Zipf corpus: frequent terms have long posting lists and repeat inside a
# document, so AND/phrase queries exercise skip_to() and position decoding
# (position deltas >= 46 included, see #497).
ZIPF_DOCS = 6000
ZIPF_VOCAB = [f"z{i}" for i in range(5000)]
_ZIPF_WEIGHTS = [1.0 / (i + 1) for i in range(len(ZIPF_VOCAB))]


def make_zipf_docs(n: int = ZIPF_DOCS, seed: int = SEED) -> list[dict]:
    """Return ``n`` deterministic documents with a Zipf-like vocabulary."""
    rng = random.Random(seed)
    return [
        {
            "id": str(i),
            "title": " ".join(rng.choices(ZIPF_VOCAB, _ZIPF_WEIGHTS, k=6)),
            "body": " ".join(rng.choices(ZIPF_VOCAB, _ZIPF_WEIGHTS, k=100)),
            "price": rng.randint(1, 10_000),
        }
        for i in range(n)
    ]


@pytest.fixture(scope="session")
def zipf_docs() -> list[dict]:
    """Zipf documents."""
    return make_zipf_docs()


@pytest.fixture(scope="session")
def zipf_index(zipf_docs):
    """Prebuilt Zipf index."""
    return build_index(zipf_docs)


@pytest.fixture
def zipf_searcher(zipf_index):
    """Fresh searcher on the Zipf index."""
    with zipf_index.searcher() as s:
        yield s
