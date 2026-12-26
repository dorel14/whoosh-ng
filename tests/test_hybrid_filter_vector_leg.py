"""Check that hybrid search applies filter and mask to the vector leg too."""

from typing import Any

import numpy as np
import pytest

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.fields import VECTOR
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.searching.vector_searcher import VectorSearcher
from whoosh_modern.vector.numpy_provider import NumpyProvider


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


def test_filter_accepts_results_and_sets() -> None:
    """A Results object or a set of docnums filters the vector leg too."""
    with _searcher() as s:
        hybrid = HybridSearcher(s, vector_provider=_Provider())
        red = s.search(query.Term("tag", "red"), limit=None)
        found = hybrid.search("nothing", query_vector=[0.0], method="rrf", filter=red)
        assert sorted(r.doc_id for r in found) == ["a", "c"]
        found = hybrid.search("nothing", query_vector=[0.0], method="rrf", filter={0, 2})
        assert sorted(r.doc_id for r in found) == ["a", "c"]


def test_docnums_rejects_non_iterable() -> None:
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


DIM = 16
PUBLIC, PRIVATE = 300, 30


def _tenant_index() -> tuple[Any, list[float], dict[str, list[float]]]:
    """Index many public documents near the query and few private ones far away.

    Private documents are spread over two segments, one of them holding a
    deleted private document.
    """
    rng = np.random.default_rng(0)

    def unit(v: np.ndarray) -> list[float]:
        return (v / np.linalg.norm(v)).tolist()

    query_vector = rng.normal(size=DIM)
    vectors = {f"pub{i}": unit(query_vector + 0.1 * rng.normal(size=DIM)) for i in range(PUBLIC)}
    vectors |= {f"priv{i}": unit(rng.normal(size=DIM)) for i in range(PRIVATE)}
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True),
        scope=fields.ID,
        t=fields.TEXT,
        e=VECTOR(dimension=DIM, normalized=True),
    )
    ix = RamStorage().create_index(schema)
    ids = list(vectors)
    for part in (ids[::2], ids[1::2]):
        w = ix.writer()
        for doc_id in part:
            scope = "private" if doc_id.startswith("priv") else "public"
            w.add_document(id=doc_id, scope=scope, t="x", e=vectors[doc_id])
        w.commit(merge=False)
    w = ix.writer()
    w.delete_by_term("id", "priv0")
    w.commit(merge=False)
    return ix, unit(query_vector), vectors


def _nearest_private(query_vector: list[float], vectors: dict[str, list[float]]) -> list[str]:
    """Return the live private ids, nearest first (brute force)."""
    private = [d for d in vectors if d.startswith("priv") and d != "priv0"]
    return sorted(private, key=lambda d: -float(np.dot(vectors[d], query_vector)))


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("restriction", ["filter", "mask"])
@pytest.mark.parametrize("vector_k", [1, 20, 1000])
def test_selective_filter_returns_vector_k_hits(
    native: bool, restriction: str, vector_k: int
) -> None:
    """The vector leg gives the vector_k nearest accepted documents (#665)."""
    ix, query_vector, vectors = _tenant_index()
    expected = _nearest_private(query_vector, vectors)[:vector_k]
    provider = None
    if not native:
        provider = NumpyProvider()
        provider.add(vectors.items())  # priv0 is stale: deleted from the index
    scope = "private" if restriction == "filter" else "public"
    kwargs = {restriction: query.Term("scope", scope)}
    with ix.searcher() as s:
        hybrid = HybridSearcher(s, provider, vector_column="e" if native else None)
        found = hybrid.search(
            query.Term("t", "nomatch"),
            query_vector=query_vector,
            limit=1000,
            method="rrf",
            vector_k=vector_k,
            **kwargs,
        )
    assert [r.doc_id for r in found] == expected
    assert [r.channels["vector"].rank for r in found] == list(range(len(expected)))


def test_broad_filter_on_a_provider() -> None:
    """A filter accepting most documents gives the nearest of them."""
    ix, query_vector, vectors = _tenant_index()
    nearest = sorted(vectors, key=lambda d: -float(np.dot(vectors[d], query_vector)))
    provider = NumpyProvider()
    provider.add(vectors.items())
    with ix.searcher() as s:
        top = {s.document_number(id=doc_id) for doc_id in nearest[:50]}
        found = HybridSearcher(s, provider).search(
            query.Term("t", "nomatch"),
            query_vector=query_vector,
            method="rrf",
            vector_k=5,
            filter=set(s.reader().all_doc_ids()) - top,
        )
    assert [r.doc_id for r in found] == nearest[50:55]


class _CountingProvider(_Provider):
    """Provider that records each k and refuses a k above its size."""

    def __init__(self) -> None:
        self.calls: list[int] = []

    def search(self, vector: Any, k: int = 10) -> list[_Hit]:
        self.calls.append(k)
        if k > 3:
            raise RuntimeError("k is larger than the index")
        return super().search(vector, k)


def test_provider_calls() -> None:
    """One call without a filter; a provider refusing a larger k keeps its hits."""
    with _searcher() as s:
        provider: Any = _CountingProvider()
        hybrid = HybridSearcher(s, vector_provider=provider)
        hybrid.search("nothing", query_vector=[0.0], method="rrf", vector_k=2)
        assert provider.calls == [2]
        found = hybrid.search(
            "nothing",
            query_vector=[0.0],
            method="rrf",
            vector_k=2,
            filter=query.Term("tag", "blue"),
        )
        assert [r.doc_id for r in found] == ["b"]
        assert provider.calls == [2, 2, 8]
        # Every allowed document found, or none to find: no further call.
        provider.calls.clear()
        red = query.Term("tag", "red")
        hybrid.search("nothing", query_vector=[0.0], method="rrf", vector_k=3, filter=red)
        assert provider.calls == [3]
        none = query.Term("tag", "green")
        assert hybrid.search("nothing", query_vector=[0.0], method="rrf", filter=none) == []
        assert provider.calls == [3]


def test_vector_searcher_allowed_and_excluded() -> None:
    """Docnums restrict the search before the top-k; unknown ones are ignored."""
    ix, query_vector, _ = _tenant_index()
    with ix.reader() as reader:
        searcher = VectorSearcher(reader, "e")
        every = [docnum for docnum, _ in searcher.search(query_vector, k=1000)]
        last = every[-3:]
        hits = searcher.search(query_vector, k=2, allowed=[*last, -1, 10**6])
        assert [docnum for docnum, _ in hits] == last[:2]
        hits = searcher.search(query_vector, k=2, allowed=last, excluded=last[:1])
        assert [docnum for docnum, _ in hits] == last[1:]
        hits = searcher.search(query_vector, k=2, excluded=every[:4])
        assert [docnum for docnum, _ in hits] == every[4:6]
        assert searcher.search(query_vector, k=2, allowed=[]) == []


@pytest.mark.parametrize(
    "path",
    ["whoosh.providers.hnsw:HNSWProvider", "whoosh_modern.vector.hnswlib_provider:HnswlibProvider"],
)
def test_selective_filter_with_hnsw(path: str) -> None:
    """HNSW indexes give the accepted documents too, however far they are."""
    pytest.importorskip("hnswlib")
    from importlib import import_module

    module, name = path.split(":")
    ix, query_vector, vectors = _tenant_index()
    provider = getattr(import_module(module), name)(DIM, space="cosine")
    provider.add(list(vectors.items()))
    with ix.searcher() as s:
        found = HybridSearcher(s, provider).search(
            query.Term("t", "nomatch"),
            query_vector=query_vector,
            limit=1000,
            method="rrf",
            vector_k=1000,
            filter=query.Term("scope", "private"),
        )
    assert {r.doc_id for r in found} == set(_nearest_private(query_vector, vectors))
