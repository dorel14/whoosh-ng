"""Tests for sparse (SPLADE-style) results fused into HybridSearcher."""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("numpy")

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh.query import Term
from whoosh_modern.fields.vector import VECTOR
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.sparse import SPARSE
from whoosh_modern.vector.numpy_provider import NumpyProvider

DOCS = [
    ("doc1", "python search", {"python": 1.5, "code": 0.5}, [1.0, 0.0]),
    ("doc2", "java search", {"java": 1.2, "code": 0.9}, [0.0, 1.0]),
    ("doc3", "python java", {"python": 0.4, "java": 0.4}, [0.707, 0.707]),
    ("doc4", "rust systems", {"rust": 2.0, "code": 1.8}, [0.6, 0.8]),
]
SPARSE_QUERY = {"code": 1.0, "rust": 0.5}


def _build(tmp_path: Any, native: bool = False) -> HybridSearcher:
    fields: dict[str, Any] = {"id": ID(stored=True), "title": TEXT(stored=True), "splade": SPARSE()}
    if native:
        fields["embedding"] = VECTOR(dimension=2, dtype="float32", normalized=True)
    ix = create_in(str(tmp_path), Schema(**fields))
    with ix.writer() as writer:
        for doc_id, title, sparse, vec in DOCS:
            extra = {"embedding": vec} if native else {}
            writer.add_document(id=doc_id, title=title, splade=sparse, **extra)
    if native:
        return HybridSearcher(ix.searcher(), vector_column="embedding", sparse_field="splade")
    provider = NumpyProvider()
    provider.add([(doc_id, vec) for doc_id, _, _, vec in DOCS])
    return HybridSearcher(ix.searcher(), provider, sparse_field="splade")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("method", ["weighted", "rrf"])
def test_sparse_list_is_fused_and_explained(tmp_path: Any, native: bool, method: str) -> None:
    hybrid = _build(tmp_path, native)
    kwargs: dict[str, Any] = {
        "query_vector": [1.0, 0.0],
        "method": method,
        "sparse_vector": SPARSE_QUERY,
        "sparse_weight": 0.8,
        "limit": 4,
    }
    results = hybrid.search("python", **kwargs)
    # doc4 matches neither "python" nor the top of the dense list, but leads the sparse list.
    assert "doc4" in [r.doc_id for r in results]
    for result in results:
        explanation = hybrid.explain("python", result.doc_id, **kwargs)
        fusion = explanation.fusion
        assert fusion is not None
        assert explanation.sparse is not None
        assert fusion.score == pytest.approx(result.score)
        total = fusion.lexical_part + fusion.vector_part + fusion.sparse_part
        assert total == pytest.approx(result.score)
        assert explanation.rank == result.rank
        json.dumps(explanation.to_dict())
    top = hybrid.explain("python", "doc4", **kwargs)
    assert top.sparse is not None
    assert top.sparse.rank == 0
    assert "sparse:" in str(top)
    assert "+ sparse" in str(top)


def test_weighted_sparse_part(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    explanation = hybrid.explain(
        "python", "doc4", sparse_vector=SPARSE_QUERY, sparse_weight=0.25, method="weighted"
    )
    fusion = explanation.fusion
    assert fusion is not None
    assert fusion.sparse_norm == pytest.approx(1.0)
    assert fusion.sparse_part == pytest.approx(0.25)
    assert fusion.params["sparse_weight"] == 0.25
    assert explanation.vector is None


def test_rrf_sparse_part(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    explanation = hybrid.explain(
        "python", "doc2", sparse_vector=SPARSE_QUERY, method="rrf", rrf_k=10
    )
    assert explanation.sparse is not None
    assert explanation.sparse.rank is not None
    assert explanation.fusion is not None
    assert explanation.fusion.sparse_part == pytest.approx(1 / (10 + explanation.sparse.rank))


def test_sparse_k_and_top_terms(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    one = hybrid.explain("python", "doc2", sparse_vector=SPARSE_QUERY, sparse_k=1)
    assert one.sparse is not None
    assert one.sparse.rank is None  # doc4 is the only sparse candidate
    # Only the heaviest query term ("code") is kept: doc4, doc2, doc1 have it, doc3 not.
    kept = {"python": 0.1, "code": 1.0}
    doc1 = hybrid.explain("python", "doc1", sparse_vector=kept, sparse_top_terms=1, method="rrf")
    doc3 = hybrid.explain("python", "doc3", sparse_vector=kept, sparse_top_terms=1, method="rrf")
    assert doc1.sparse is not None
    assert doc1.sparse.rank == 2
    assert doc3.sparse is not None
    assert doc3.sparse.rank is None


def test_sparse_respects_filter(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    results = hybrid.search(
        "python OR java", sparse_vector=SPARSE_QUERY, filter=Term("id", "doc2"), method="rrf"
    )
    assert [r.doc_id for r in results] == ["doc2"]


def test_without_sparse_vector_nothing_changes(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    explanation = hybrid.explain("python", "doc1", query_vector=[1.0, 0.0])
    assert explanation.sparse is None
    assert explanation.fusion is not None
    assert explanation.fusion.sparse_part == 0.0
    assert "sparse" not in str(explanation)


def test_sparse_errors(tmp_path: Any) -> None:
    hybrid = _build(tmp_path)
    with pytest.raises(ValueError, match="sparse_weight"):
        hybrid.search("python", sparse_vector=SPARSE_QUERY, sparse_weight=-1)
    plain = HybridSearcher(hybrid._searcher, hybrid._vector_provider)
    with pytest.raises(ValueError, match="needs a HybridSearcher built with sparse_field"):
        plain.search("python", sparse_vector=SPARSE_QUERY)
    with pytest.raises(ValueError, match="Sparse field 'nope'"):
        HybridSearcher(hybrid._searcher, hybrid._vector_provider, sparse_field="nope")
