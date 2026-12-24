"""Check that hybrid search applies filter and mask to the vector leg too."""

from typing import Any

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.searching.hybrid import HybridSearcher


class _Hit:
    def __init__(self, doc_id: str, score: float) -> None:
        self.doc_id = doc_id
        self.score = score


class _Provider:
    """Vector provider that ranks every document, whatever the query."""

    def search(self, vector: Any, k: int = 10) -> list[_Hit]:
        return [_Hit(doc_id, 1.0 - i / 10) for i, doc_id in enumerate(["a", "b", "c"])][:k]


def _searcher() -> Any:
    schema = fields.Schema(id=fields.ID(stored=True, unique=True), tag=fields.KEYWORD)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(id="a", tag="red")
        w.add_document(id="b", tag="blue")
        w.add_document(id="c", tag="red")
    return ix.searcher()


def test_filter_and_mask_restrict_vector_hits() -> None:
    """Vector-only hits outside the filter, or inside the mask, are dropped."""
    with _searcher() as s:
        hybrid = HybridSearcher(s, vector_provider=_Provider())
        red = query.Term("tag", "red")
        found = hybrid.search("nothing", query_vector=[0.0], method="rrf", filter=red)
        assert sorted(r.doc_id for r in found) == ["a", "c"]
        assert {r.channels["vector"].rank for r in found} == {0, 1}
        masked = hybrid.search("nothing", query_vector=[0.0], method="rrf", mask=red)
        assert [r.doc_id for r in masked] == ["b"]


def test_filter_accepts_results_and_lists() -> None:
    """A Results object or a list of docnums filters the vector leg too."""
    with _searcher() as s:
        hybrid = HybridSearcher(s, vector_provider=_Provider())
        red = s.search(query.Term("tag", "red"), limit=None)
        found = hybrid.search("nothing", query_vector=[0.0], method="rrf", filter=red)
        assert sorted(r.doc_id for r in found) == ["a", "c"]
        assert hybrid._restrict({"b": (1.0, 0)}, False, {"filter": [0, 2]}) == {}


def test_docnums_rejects_non_iterable() -> None:
    import pytest

    from whoosh_modern.searching.hybrid import HybridSearcher

    hs = HybridSearcher.__new__(HybridSearcher)
    with pytest.raises(TypeError, match="filter/mask"):
        hs._docnums(42)
    with pytest.raises(TypeError, match="filter/mask"):
        hs._docnums("tag:red")  # a string is iterable, but not a docnum collection


def test_results_carry_their_docnum() -> None:
    """Each fused result gives the docnum of its document in the searcher."""
    with _searcher() as s:
        hybrid = HybridSearcher(s, vector_provider=_Provider())
        found = hybrid.search("nothing", query_vector=[0.0], method="rrf")
        assert {r.doc_id: r.docnum for r in found} == {"a": 0, "b": 1, "c": 2}
