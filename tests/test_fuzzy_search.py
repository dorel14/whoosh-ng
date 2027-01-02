"""Typo tolerance: which words widen, how close spellings rank, and the application option."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import ID, KEYWORD, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import And, AndNot, DisjunctionMax, Every, Not, Or, Phrase, Prefix, Term
from whoosh_modern.application import SearchApplication
from whoosh_modern.config.models import FuzzyConfig, SearchConfig, WhooshNGConfig
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.searching.fuzzy import FuzzyOptions, fuzzy_query
from whoosh_modern.storage import FileStorage

TITLES = [
    "nivea cream",
    "nivea soap",
    "niva stick",
    "shampoo",
    "shampooing",
    "chair",
    "model x100a",
]


@pytest.fixture
def searcher() -> Iterator[Any]:
    schema = Schema(id=ID(stored=True), title=TEXT(stored=True), tag=KEYWORD)
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        for number, title in enumerate(TITLES):
            writer.add_document(id=str(number), title=title, tag="nivea")
    with index.searcher() as opened:
        yield opened


def titles(searcher: Any, query: Any, **options: Any) -> list[str]:
    return [hit["title"] for hit in searcher.search(fuzzy_query(query, searcher, **options))]


@pytest.mark.parametrize("typo", ["nivae", "nivaea", "nivea", "nvea", "nibea"])
def test_one_typo_finds_the_word(searcher: Any, typo: str) -> None:
    # dropped, added, replaced or swapped letters
    found = titles(searcher, Term("title", typo))
    assert {"nivea cream", "nivea soap"} <= set(found)


def test_the_word_as_typed_ranks_first(searcher: Any) -> None:
    # "niva" is rarer than "nivea": BM25 alone would put the other spelling too high.
    assert titles(searcher, Term("title", "niva"))[0] == "niva stick"
    assert titles(searcher, Term("title", "nivea"))[-1] == "niva stick"


def test_an_unknown_word_prefers_the_frequent_spelling(searcher: Any) -> None:
    widened = fuzzy_query(Term("title", "nivae"), searcher)
    boosts = {term.text: term.boost for term in widened.leaves()}
    assert boosts["nivea"] > boosts["niva"] > 0


def test_two_typos_only_in_a_long_word(searcher: Any) -> None:
    assert titles(searcher, Term("title", "shmpooig")) == ["shampooing"]
    assert titles(searcher, Term("title", "shmpooig"), options=FuzzyOptions(max_edits=1)) == []
    assert titles(searcher, Term("title", "chxxr")) == []


@pytest.mark.parametrize(
    "query",
    [
        Term("title", "x100b"),  # a reference
        Term("title", "cha"),  # too short
        Term("title", "hcair"),  # first letter wrong
        Term("title", "zzzzzz"),  # nothing near
        Term("tag", "nivae"),  # not a text field
        Term("nope", "nivae"),
        Phrase("title", ["nivae", "cream"]),
        Prefix("title", "nivae"),
        Not(Term("title", "nivae")),
        Every(),
    ],
)
def test_what_stays_exact(searcher: Any, query: Any) -> None:
    assert fuzzy_query(query, searcher) == query


def test_compound_queries_keep_their_shape(searcher: Any) -> None:
    near, soap = Term("title", "nivae"), Term("title", "soap")
    query = And([near, Or([soap, Term("title", "chair")])])
    widened = fuzzy_query(query, searcher)
    assert isinstance(widened, And)
    assert isinstance(widened.subqueries[0], DisjunctionMax)
    assert titles(searcher, query) == ["nivea soap"]
    assert query.subqueries[0] is near  # the query given is not modified
    excluded = fuzzy_query(AndNot(near, soap), searcher)
    assert excluded.b == soap
    assert "nivea soap" not in titles(searcher, AndNot(near, soap))


def test_variants_are_bounded(searcher: Any) -> None:
    widened = fuzzy_query(Term("title", "nivae"), searcher, FuzzyOptions(max_variants=1))
    assert [term.text for term in widened.subqueries] == ["nivae", "nivea"]


@pytest.mark.parametrize(
    "settings",
    [
        {"min_length": 0},
        {"min_length": 9},
        {"max_edits": 3},
        {"prefix": -1},
        {"max_variants": 0},
        {"penalty": 0.0},
        {"penalty": 1.5},
    ],
)
def test_options_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        FuzzyOptions(**settings)


def _application(path: Path, **kwargs: Any) -> SearchApplication:
    rows = [{"id": str(i), "title": title} for i, title in enumerate(TITLES)]
    fields = {"id": ID(stored=True, unique=True), "title": TEXT(stored=True)}
    return SearchApplication(
        fields=fields,
        source=IterableSource(lambda: rows, id_field="id"),
        storage=FileStorage(str(path)),
        **kwargs,
    ).build()


def test_application_option(tmp_path: Path) -> None:
    with _application(tmp_path) as app:
        assert len(app.search("nivae cream")) == 0
        assert [h["id"] for h in app.search("nivae cream", fuzzy=True)] == ["0"]
        assert len(app.search("nivae", fuzzy=FuzzyOptions(min_length=6))) == 0


def test_configuration_turns_it_on(tmp_path: Path) -> None:
    config = WhooshNGConfig(
        index="shop", search=SearchConfig(fuzzy=FuzzyConfig(enabled=True, distance=5))
    )
    with _application(tmp_path, config=config) as app:
        assert [h["id"] for h in app.search("nivae cream")] == ["0"]
        assert len(app.search("nivae cream", fuzzy=False)) == 0


def test_hybrid_text_side(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    from whoosh_modern.vector.numpy_provider import NumpyProvider

    provider = NumpyProvider()
    provider.add([("5", [1.0, 0.0])])
    with _application(tmp_path, vector_provider=provider) as app:

        def ids(**kwargs: Any) -> list[str]:
            hits = app.hybrid_search("nivae soap", query_vector=[1.0, 0.0], **kwargs)
            return [hit.doc_id for hit in hits]

        assert ids() == ["5"]
        assert set(ids(fuzzy=True)) == {"1", "5"}
        assert set(ids(fuzzy=True, group="or", fields=["title"])) == {"0", "1", "2", "5"}
        pairs = app.hybrid_search_explained("nivae", query_vector=[1.0, 0.0], fuzzy=True)
        assert {hit.doc_id for hit, _ in pairs} == {"0", "1", "2", "5"}
