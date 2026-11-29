"""Golden-fixture tests for on-disk index format compatibility.

Each directory under ``tests/fixtures/indexes`` holds a tiny index produced by
``scripts/make_compat_fixtures.py`` run with a given whoosh version (current
checkout, ``whoosh-ng`` 5.3.1, original ``Whoosh`` 2.7.4). The current code
must read them, return correct results and accept further writes.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import datetime
import shutil
from pathlib import Path

import pytest

from whoosh import index
from whoosh.fields import Schema
from whoosh.qparser import QueryParser
from whoosh.query import DateRange, NumericRange, Term

FIXTURES = Path(__file__).parent / "fixtures" / "indexes"
FIXTURE_NAMES = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())

LIVE_IDS = {"a1", "a2", "b1", "b3"}


@pytest.fixture(params=FIXTURE_NAMES)
def ix(request: pytest.FixtureRequest, tmp_path: Path) -> index.Index:
    """Open a writable copy of a fixture index."""
    dest = tmp_path / "ix"
    shutil.copytree(FIXTURES / request.param, dest)
    return index.open_dir(str(dest))


def _ids(searcher, q, **kw) -> set[str]:
    return {h["id"] for h in searcher.search(q, limit=None, **kw)}


def test_fixtures_present() -> None:
    assert len(FIXTURE_NAMES) >= 1
    assert "current" in FIXTURE_NAMES


def test_open_and_counts(ix: index.Index) -> None:
    assert isinstance(ix.schema, Schema)
    assert set(ix.schema.names()) >= {
        "id",
        "title",
        "tags",
        "num",
        "score",
        "when",
        "flag",
        "body",
        "name",
    }
    with ix.searcher() as s:
        assert s.doc_count() == 4
        assert s.doc_count_all() == 6
        assert len(s.reader().readers) == 2 if hasattr(s.reader(), "readers") else True


def test_text_stemmed_and_exact(ix: index.Index) -> None:
    qp = QueryParser("title", ix.schema)
    with ix.searcher() as s:
        # Stemming: query term is stemmed like the indexed one.
        assert _ids(s, qp.parse("running")) == {"a1"}  # a3 deleted
        assert _ids(s, qp.parse("library")) == {"b1"}
        assert _ids(s, qp.parse("index")) == {"b1"}
        assert _ids(s, qp.parse("searches")) == {"b3"}
        assert _ids(s, qp.parse("forests")) == {"a1"}


def test_keyword_and_id(ix: index.Index) -> None:
    with ix.searcher() as s:
        assert _ids(s, Term("tags", "alpha")) == {"a1", "b1"}
        assert _ids(s, Term("tags", "delta")) == {"b1"}  # b2 deleted
        assert _ids(s, Term("id", "a2")) == {"a2"}
        assert _ids(s, Term("id", "a3")) == set()
        assert _ids(s, Term("id", "b2")) == set()


def test_numeric_ranges(ix: index.Index) -> None:
    with ix.searcher() as s:
        assert _ids(s, NumericRange("num", 15, 45)) == {"a2", "b1"}
        assert _ids(s, NumericRange("score", 4.0, 7.0)) == {"b1", "b3"}
        assert _ids(s, NumericRange("num", 25, 55)) == {"b1"}  # a3, b2 deleted


def test_date_range(ix: index.Index) -> None:
    dt = datetime.datetime
    with ix.searcher() as s:
        assert _ids(s, DateRange("when", dt(2021, 1, 1), dt(2023, 12, 31))) == {"a2", "b1"}
        assert _ids(s, DateRange("when", dt(2022, 1, 1), dt(2024, 12, 31, 23, 59, 59))) == {"b1"}


def test_boolean_and_ngram(ix: index.Index) -> None:
    with ix.searcher() as s:
        assert _ids(s, Term("flag", True)) == {"a1", "b1"}
        assert _ids(s, Term("flag", False)) == {"a2", "b3"}
        assert _ids(s, Term("name", "hoo")) == {"a1"}
        assert _ids(s, Term("name", "arch")) == {"a2", "b3"}


def test_stored_fields(ix: index.Index) -> None:
    with ix.searcher() as s:
        docs = {d["id"]: d for d in s.all_stored_fields()}
        assert set(docs) == LIVE_IDS
        d = docs["a1"]
        assert d["title"] == "Running quickly through forests"
        assert d["num"] == 10
        assert d["score"] == pytest.approx(1.5)
        assert d["when"] == datetime.datetime(2020, 1, 1, 12, 0, 0)
        assert d["flag"] is True
        assert d["body"] == "stored-a1"
        assert d["name"] == "whoosh"
        assert docs["b3"]["flag"] is False


def test_add_commit_optimize_reopen(ix: index.Index) -> None:
    w = ix.writer()
    w.add_document(
        id="c1",
        title="Running again",
        tags="zeta",
        num=70,
        score=7.5,
        when=datetime.datetime(2026, 1, 1),
        flag=True,
        body="stored-c1",
        name="newdoc",
    )
    w.update_document(
        id="a2",
        title="Runners updated",
        tags="beta",
        num=21,
        score=2.6,
        when=datetime.datetime(2021, 6, 15),
        flag=False,
        body="stored-a2b",
        name="search",
    )
    w.commit()
    ix.optimize()

    ix2 = index.open_dir(ix.storage.folder)
    qp = QueryParser("title", ix2.schema)
    with ix2.searcher() as s:
        assert s.doc_count() == 5
        assert s.doc_count_all() == 5  # optimize purged deletions
        assert _ids(s, qp.parse("running")) == {"a1", "c1"}
        assert _ids(s, Term("id", "a2")) == {"a2"}
        assert _ids(s, NumericRange("num", 70, 70)) == {"c1"}
        assert _ids(s, Term("id", "a3")) == set()
        assert {d["id"]: d["body"] for d in s.all_stored_fields()}["a2"] == "stored-a2b"
