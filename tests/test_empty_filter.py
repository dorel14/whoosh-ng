"""An empty filter allows no document; only None means "no filter" (#668)."""

from typing import Any

import pytest

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh.idsets import BitSet

DOCS = 20

EMPTY = {
    "set": lambda s: set(),
    "frozenset": lambda s: frozenset(),
    "list": lambda s: [],
    "tuple": lambda s: (),
    "bitset": lambda s: BitSet(size=DOCS),
    "results": lambda s: s.search(query.Term("id", "none")),
    "results_page": lambda s: s.search_page(query.Term("id", "none"), 1),
    "query_without_match": lambda s: query.Term("id", "none"),
    "empty_or": lambda s: query.Or([]),
}

OPTIONS: list[dict[str, Any]] = [
    {},
    {"limit": None},
    {"sortedby": "id"},
    {"groupedby": "id"},
    {"collapse": "id"},
    {"terms": True},
    {"scored": False},
]


@pytest.fixture
def searcher() -> Any:
    ix = RamStorage().create_index(fields.Schema(id=fields.ID(stored=True), t=fields.TEXT))
    with ix.writer() as w:
        for i in range(DOCS):
            w.add_document(id=f"d{i:02}", t="hello")
    with ix.searcher() as s:
        yield s


@pytest.mark.parametrize("options", OPTIONS)
@pytest.mark.parametrize("name", list(EMPTY))
def test_empty_filter_allows_nothing(searcher: Any, name: str, options: dict) -> None:
    results = searcher.search(query.Term("t", "hello"), filter=EMPTY[name](searcher), **options)
    assert len(results) == 0
    assert results.scored_length() == 0
    assert results.docs() == set()


@pytest.mark.parametrize("name", list(EMPTY))
def test_empty_mask_excludes_nothing(searcher: Any, name: str) -> None:
    results = searcher.search(query.Term("t", "hello"), mask=EMPTY[name](searcher), limit=None)
    assert len(results) == DOCS


@pytest.mark.parametrize("kind", [list, tuple, frozenset])
def test_docnum_collections(searcher: Any, kind: type) -> None:
    q = query.Term("t", "hello")
    allowed = searcher.search(q, filter=kind([1, 3]), limit=None)
    assert sorted(hit.docnum for hit in allowed) == [1, 3]
    masked = searcher.search(q, mask=kind([1, 3]), limit=None)
    assert len(masked) == DOCS - 2


def test_empty_filter_on_hybrid_search(searcher: Any) -> None:
    """The lexical leg of HybridSearcher goes through Searcher.search."""
    pytest.importorskip("numpy")
    from whoosh_modern.searching.hybrid import HybridSearcher

    assert HybridSearcher(searcher).search(query.Term("t", "hello"), filter=set()) == []


@pytest.mark.parametrize("option", ["filter", "mask"])
@pytest.mark.parametrize(
    "value", [[query.Term("t", "hello")], {query.Term("t", "hello")}, ("1",), [None]]
)
def test_collection_of_other_things_is_refused(searcher: Any, value: Any, option: str) -> None:
    with pytest.raises(ValueError, match="docnums"):
        searcher.search(query.Term("t", "hello"), **{option: value})
