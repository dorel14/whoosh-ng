"""Completion of the last word and correction of the unknown words of a query."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from whoosh.analysis import StemmingAnalyzer
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term
from whoosh_modern.searching.completion import complete_query, correct_query
from whoosh_modern.searching.fuzzy import FuzzyOptions

DOCS = [
    ("nivea cream", "nivea"),
    ("nivea creamy soap", "nivea"),
    ("dark chocolate", "lindt"),
    ("milk chocolate", "lindt"),
    ("chocolate chips", "chipsy"),
    ("they shampooing", "nivea"),
]
FIELDS = ["title", "brand", "stemmed", "code", "nope"]


@pytest.fixture
def searcher() -> Iterator[Any]:
    schema = Schema(
        title=TEXT, brand=TEXT, stemmed=TEXT(analyzer=StemmingAnalyzer()), code=ID(stored=True)
    )
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        for title, brand in DOCS:
            writer.add_document(title=title, brand=brand, stemmed=title, code="chocolatier")
    with index.searcher() as opened:
        yield opened


def test_the_last_word_is_completed_most_frequent_first(searcher: Any) -> None:
    assert complete_query("ch", searcher, FIELDS) == ["chocolate", "chips", "chipsy"]
    assert complete_query("ch", searcher, FIELDS, limit=1) == ["chocolate"]
    # Neither the stems ("shampoo") nor the values of an ID field are words to show.
    assert complete_query("sham", searcher, FIELDS) == ["shampooing"]


def test_the_rest_of_the_text_is_kept(searcher: Any) -> None:
    assert complete_query("Milk (CHOC", searcher, FIELDS) == ["Milk (chocolate"]


def test_a_completion_goes_with_the_words_before(searcher: Any) -> None:
    before = Term("title", "nivea")
    assert complete_query("nivea ch", searcher, FIELDS, before=before) == []
    found = complete_query("nivea cr", searcher, FIELDS, before=before)
    assert sorted(found) == ["nivea cream", "nivea creamy"]


def test_the_start_of_a_word_may_be_a_stop_word(searcher: Any) -> None:
    assert complete_query("the", searcher, FIELDS) == ["they"]  # "the" alone is not indexed


@pytest.mark.parametrize("text", ["", "c", "chocolate ", "title:ch", "chocolate", "zz"])
def test_nothing_to_complete(searcher: Any, text: str) -> None:
    assert complete_query(text, searcher, FIELDS) == []


@pytest.mark.parametrize(
    ("typed", "corrected"),
    [
        ("nivae", "nivea"),
        ("drak chocolte", "dark chocolate"),
        ("nivea chocolte", "nivea chocolate"),
        ("title:nivae OR milk", "title:nivea OR milk"),
    ],
)
def test_unknown_words_are_corrected(searcher: Any, typed: str, corrected: str) -> None:
    assert correct_query(typed, searcher, FIELDS) == corrected


@pytest.mark.parametrize("text", ["nivea", "lindt", "", "zzzzzz", "nivea2", "drk", "with milk"])
def test_nothing_to_correct(searcher: Any, text: str) -> None:
    assert correct_query(text, searcher, FIELDS) is None


def test_correction_options(searcher: Any) -> None:
    assert correct_query("nivae", searcher, FIELDS, FuzzyOptions(min_length=6)) is None


def test_a_large_limit_is_honoured() -> None:
    index = RamStorage().create_index(Schema(title=TEXT))
    with index.writer() as writer:
        writer.add_document(title=" ".join(f"ch{chr(97 + i)}{chr(97 + i)}" for i in range(26)))
    with index.searcher() as opened:
        assert len(complete_query("ch", opened, ["title"], limit=25)) == 25
