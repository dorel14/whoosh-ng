"""Tests for the ``group`` and ``fields`` options of string queries."""

from __future__ import annotations

from typing import Any

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.searching.parsing import parse_query


@pytest.fixture
def index(tmp_path: Any) -> Any:
    schema = fields.Schema(
        id=fields.ID(stored=True),
        title=fields.TEXT(stored=True),
        body=fields.TEXT(stored=True),
        note=fields.STORED(),
    )
    ix = create_in(str(tmp_path), schema)
    with ix.writer() as w:
        w.add_document(id="1", title="red shoes", body="nice")
        w.add_document(id="2", title="red hat", body="warm")
        w.add_document(id="3", title="blue shoes", body="cheap")
        w.add_document(id="5", title="plain", body="red")
        w.add_document(id="4", title="green coat", body="long")
    return ix


class TestParseQuery:
    def test_default_is_and(self, index: Any) -> None:
        with index.searcher() as s:
            assert len(s.search(parse_query("red shoes", index.schema))) == 1

    def test_or_matches_any_term(self, index: Any) -> None:
        with index.searcher() as s:
            hits = s.search(parse_query("red shoes", index.schema, group="or"), limit=None)
            assert {h["id"] for h in hits} == {"1", "2", "3", "5"}
            assert hits[0]["id"] == "1"  # both terms: best score

    def test_fields_restrict(self, index: Any) -> None:
        with index.searcher() as s:
            hits = s.search(parse_query("red", index.schema, fields=["body"]))
            assert [h["id"] for h in hits] == ["5"]

    def test_bad_group(self, index: Any) -> None:
        with pytest.raises(ValueError, match="group"):
            parse_query("a", index.schema, group="xor")  # type: ignore[arg-type]

    def test_query_object_unchanged(self, index: Any) -> None:
        from whoosh.query import Term

        q = Term("title", "red")
        assert parse_query(q, index.schema, group="or") is q


class TestApplication:
    def test_search_group_and_fields(self, index: Any) -> None:
        from whoosh_modern.application import SearchApplication

        app = SearchApplication()
        app._index = index
        try:
            assert len(app.search("red shoes")) == 1
            assert len(app.search("red shoes", group="or", limit=None)) == 4
            assert [h["id"] for h in app.search("red", fields=["body"])] == ["5"]
        finally:
            app.close()


class TestHybrid:
    def test_search_and_explain(self, index: Any) -> None:
        with index.searcher() as s:
            hs = HybridSearcher(s, id_field="id")
            assert len(hs.search("red shoes", limit=10)) == 1
            assert {r.doc_id for r in hs.search("red shoes", limit=10, group="or")} == {
                "1",
                "2",
                "3",
                "5",
            }
            assert [r.doc_id for r in hs.search("red", limit=10, fields=["body"])] == ["5"]
            exp = hs.explain("red shoes", "2", limit=10, group="or")
            assert exp.rank is not None


class TestApi:
    @staticmethod
    def _client(index: Any) -> Any:
        pytest.importorskip("fastapi")
        pytest.importorskip("httpx")
        from fastapi.testclient import TestClient

        from whoosh_fastapi import create_app

        return TestClient(create_app(index))

    def test_group_or(self, index: Any) -> None:
        client = self._client(index)
        assert client.post("/api/v1/search", json={"q": "red shoes"}).json()["total"] == 1
        body = client.post("/api/v1/search", json={"q": "red shoes", "group": "or"}).json()
        assert body["total"] == 4

    def test_group_or_with_facets(self, index: Any) -> None:
        client = self._client(index)
        body = client.post(
            "/api/v1/search", json={"q": "red shoes", "group": "or", "facets": ["id"]}
        ).json()
        assert body["total"] == 4

    def test_fields(self, index: Any) -> None:
        client = self._client(index)
        body = client.post("/api/v1/search", json={"q": "red", "fields": ["body"]}).json()
        assert body["total"] == 1

    def test_invalid_group(self, index: Any) -> None:
        client = self._client(index)
        assert client.post("/api/v1/search", json={"q": "a", "group": "xor"}).status_code == 422

    def test_unknown_field(self, index: Any) -> None:
        client = self._client(index)
        r = client.post("/api/v1/search", json={"q": "a", "fields": ["nope"]})
        assert r.status_code == 422
        assert "nope" in r.json()["detail"]

    def test_stored_only_field_is_rejected(self, index: Any) -> None:
        client = self._client(index)
        r = client.post("/api/v1/search", json={"q": "a", "fields": ["note"]})
        assert r.status_code == 422
        assert "note" in r.json()["detail"]

    def test_empty_fields_is_rejected(self, index: Any) -> None:
        client = self._client(index)
        assert client.post("/api/v1/search", json={"q": "a", "fields": []}).status_code == 422


def test_parse_query_rejects_empty_fields() -> None:
    from whoosh.fields import TEXT, Schema
    from whoosh_modern.searching.parsing import parse_query

    with pytest.raises(ValueError, match="fields must not be empty"):
        parse_query("red", Schema(body=TEXT), fields=[])
