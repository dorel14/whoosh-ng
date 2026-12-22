"""Tests for DocumentationSearchApplication on a tiny synthetic fixture."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from whoosh_modern.apps import TEMPLATES, DocumentationSearchApplication
from whoosh_modern.apps.documentation import CODE_ANALYZER, FACETS
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.storage import FileStorage

PAGES = [
    {
        "id": "dom/getelementbyid",
        "title": "Document.getElementById()",
        "headings": "Syntax Parameters",
        "body": "Returns the element whose id matches. Call document.getElementById(name).",
        "section": "dom",
        "product": "web",
        "version": "2.0",
        "language": "en-US",
        "url": "https://example.org/dom/getelementbyid",
    },
    {
        "id": "js/map",
        "title": "Array.prototype.map()",
        "headings": "Syntax",
        "body": "Creates a new array with the results of a callback. See also my_helper_fn.",
        "section": "javascript",
        "product": "web",
        "version": "2.0",
        "language": "en-US",
        "url": "https://example.org/js/map",
    },
    {
        "id": "js/map-old",
        "title": "Old mapping guide",
        "headings": "History",
        "body": "Array.prototype.map arrived early; this guide covers the old API.",
        "section": "javascript",
        "product": "web",
        "version": "1.0",
        "language": "fr",
        "url": "https://example.org/js/map-old",
    },
]


def tokens(text: str) -> list[str]:
    return [t.text for t in CODE_ANALYZER(text)]


@pytest.fixture
def app(tmp_path: Path):
    jsonl = tmp_path / "pages.jsonl"
    jsonl.write_text("\n".join(json.dumps(p) for p in PAGES), encoding="utf-8")
    built = DocumentationSearchApplication(
        source=JSONSource(str(jsonl), id_field="id"), storage=FileStorage(str(tmp_path / "ix"))
    ).build()
    yield built
    built.close()


def ids(hits) -> list[str]:
    return [h["id"] for h in hits]


def test_registry() -> None:
    assert TEMPLATES["documentation"] is DocumentationSearchApplication


def test_identifier_tokenisation() -> None:
    assert tokens("getElementById") == ["get", "element", "by", "id", "getelementbyid"]
    assert tokens("Array.prototype.map()") == ["array", "prototype", "map"]
    assert tokens("my_helper_fn") == ["my", "helper", "fn", "myhelperfn"]


def test_identifier_search(app: DocumentationSearchApplication) -> None:
    for query in ("getElementById", "getelementbyid", "element by id"):
        assert ids(app.search(query))[0] == "dom/getelementbyid"
    assert "js/map" in ids(app.search("Array.prototype.map"))
    assert ids(app.search("my_helper_fn")) == ["js/map"]


def test_schema_and_title_boost(app: DocumentationSearchApplication) -> None:
    schema = app.index.schema
    assert schema["title"].format.field_boost == 3.0
    assert schema["url"].stored
    # "map" is in the title of js/map and only in the body of js/map-old.
    assert ids(app.search("map", group="or"))[:2] == ["js/map", "js/map-old"]


def test_facets_and_version_filter(app: DocumentationSearchApplication) -> None:
    res = app.faceted_search("map", facets=FACETS)
    assert res.facets["version"] == {"2.0": 1, "1.0": 1}
    assert res.facets["section"] == {"javascript": 2}
    filtered = app.faceted_search("map", facets=["version"], filters={"version": "1.0"})
    assert ids(filtered.hits) == ["js/map-old"]
    fr = app.faceted_search("map", facets=["language"], filters={"language": "fr"})
    assert ids(fr.hits) == ["js/map-old"]
