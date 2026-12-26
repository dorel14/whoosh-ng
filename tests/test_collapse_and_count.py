"""collapse, filter and len() agree with each other."""

from typing import Any

import pytest

from whoosh import fields, query
from whoosh.collectors import CollapseCollector, TimeLimitCollector, TopCollector
from whoosh.filedb.filestore import RamStorage

DOCS = 40


@pytest.fixture
def searcher() -> Any:
    schema = fields.Schema(
        id=fields.ID(stored=True, sortable=True),
        g=fields.ID(sortable=True),
        rank=fields.NUMERIC(sortable=True),
        t=fields.TEXT,
    )
    ix = RamStorage().create_index(schema)
    # Two segments; four collapsing groups.
    for part in (range(0, DOCS, 2), range(1, DOCS, 2)):
        w = ix.writer()
        for i in part:
            w.add_document(id=f"d{i:02}", g=f"g{i % 4}", rank=DOCS - i, t="hello")
        w.commit(merge=False)
    with ix.searcher() as s:
        yield s


def _expected(searcher: Any, allowed: set[int] | None) -> set[int]:
    """Best ``rank`` (lowest) allowed docnum of each group, by brute force."""
    best: dict[str, tuple[int, int]] = {}
    for docnum in range(searcher.doc_count_all()):
        if allowed is not None and docnum not in allowed:
            continue
        number = int(searcher.stored_fields(docnum)["id"][1:])
        key, value = f"g{number % 4}", (DOCS - number, docnum)
        best[key] = min(best.get(key, value), value)
    return {docnum for _, docnum in best.values()}


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"limit": None},
        {"limit": 2},
        {"sortedby": "id"},
        {"terms": True},
        {"scored": False},
    ],
)
@pytest.mark.parametrize("restriction", [None, "filter", "mask"])
def test_collapse(searcher: Any, options: dict, restriction: str | None) -> None:
    kwargs = dict(options)
    allowed = None
    if restriction:
        half = set(range(0, DOCS, 3))
        kwargs[restriction] = half
        allowed = half if restriction == "filter" else set(range(DOCS)) - half
    results = searcher.search(
        query.Term("t", "hello"), collapse="g", collapse_order="rank", **kwargs
    )
    expected = _expected(searcher, allowed)
    assert len(results) == len(expected)
    assert results.docs() == expected
    assert {hit.docnum for hit in results} <= expected
    assert results.scored_length() == min(len(expected), options.get("limit", 10) or DOCS)


def test_collapse_collector_by_hand(searcher: Any) -> None:
    """A manual CollapseCollector counts every match too."""
    collector = CollapseCollector(TopCollector(limit=2), "g")
    searcher.search_with_collector(query.Term("t", "hello"), collector)
    results = collector.results()
    assert len(results) == 4
    assert sum(results.collapsed_counts.values()) == DOCS - 4


@pytest.mark.parametrize("allowed", [None, set(range(0, DOCS, 3))])
def test_collapse_under_time_limit(searcher: Any, allowed: set[int] | None) -> None:
    inner = searcher.collector(collapse="g", collapse_order="rank", filter=allowed)
    collector = TimeLimitCollector(inner, 30, use_alarm=False)
    searcher.search_with_collector(query.Term("t", "hello"), collector)
    results = collector.results()
    expected = _expected(searcher, allowed)
    assert len(results) == len(expected)
    assert {hit.docnum for hit in results} == expected


@pytest.mark.parametrize("options", [{"terms": True}, {"groupedby": "g"}])
def test_len_of_filtered_results(searcher: Any, options: dict) -> None:
    results = searcher.search(query.Term("t", "hello"), filter={1, 3}, limit=1, **options)
    assert len(results) == 2
    assert results.docs() == {1, 3}
