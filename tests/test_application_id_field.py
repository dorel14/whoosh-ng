"""Vector and hybrid search of an application whose documents are not keyed on ``id``."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from whoosh.fields import ID, TEXT
from whoosh_modern.application import SearchApplication
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.storage import FileStorage
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    {"sku": "A1", "name": "leather chair"},
    {"sku": "B2", "name": "wooden table"},
]
FIELDS = {"sku": ID(stored=True, unique=True), "name": TEXT(stored=True)}


class _Embedder:
    def embed(self, text: str) -> Sequence[float]:
        return [1.0, 0.0]


def _provider() -> NumpyProvider:
    provider = NumpyProvider()
    provider.add([("A1", [1.0, 0.0]), ("B2", [0.0, 1.0])])
    return provider


@pytest.fixture
def built(tmp_path: Path) -> Iterator[SearchApplication]:
    path = tmp_path / "docs.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in DOCS), encoding="utf-8")
    app = SearchApplication(
        source=JSONSource(str(path), id_field="sku"),
        storage=FileStorage(str(tmp_path / "ix")),
        fields=FIELDS,
        vector_provider=_provider(),
        embedding_provider=_Embedder(),
    ).build()
    yield app
    app.close()


def test_vector_search_reads_the_source_id_field(built: SearchApplication) -> None:
    hits = built.vector_search("anything", limit=2)
    assert [h.doc_id for h in hits] == ["A1", "B2"]
    assert hits[0].fields["name"] == "leather chair"


def test_hybrid_fuses_both_channels_on_the_source_id_field(built: SearchApplication) -> None:
    best = built.hybrid_search("leather", limit=2, fields=["name"])[0]
    assert best.doc_id == "A1"
    assert {"lexical", "vector"} <= set(best.channels)


def test_opened_application_uses_the_unique_field(built: SearchApplication, tmp_path: Path) -> None:
    built.close()
    app = SearchApplication(
        storage=FileStorage(str(tmp_path / "ix")),
        vector_provider=_provider(),
        embedding_provider=_Embedder(),
    ).open()
    try:
        assert app.vector_search("anything", limit=1)[0].fields["name"] == "leather chair"
    finally:
        app.close()
