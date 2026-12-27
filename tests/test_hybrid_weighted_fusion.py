"""Weighted fusion: a list that did not return a document adds nothing (issue #680)."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("numpy")

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term
from whoosh_modern.fields import VECTOR
from whoosh_modern.searching import HybridSearcher, VectorCache


def _search(**options: Any) -> list:
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True),
        t=fields.TEXT,
        e=VECTOR(dimension=2, normalized=True),
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(id="both", t="apple apple apple", e=[1.0, 0.0])
        w.add_document(id="words_weak", t="apple pear plum kiwi fig date lime", e=[0.0, 1.0])
        w.add_document(id="vector_only", t="nothing here", e=[0.9, 0.436])
        for i in range(5):
            w.add_document(id=f"other{i}", t="filler text", e=[-1.0, 0.0])

    with ix.searcher() as s:
        hybrid = HybridSearcher(s, id_field="id", vector_column="e", vector_cache=VectorCache())
        return hybrid.search(
            Term("t", "apple"), query_vector=[1.0, 0.0], method="weighted", **options
        )


def test_documents_found_by_one_list_are_not_penalised() -> None:
    results = _search(alpha=0.5, vector_k=2)

    # The other two are the weakest of their only list: 0, not a negative value
    assert {r.doc_id: r.score for r in results} == {
        "both": pytest.approx(1.0),
        "vector_only": 0.0,
        "words_weak": 0.0,
    }


def test_single_hit_gets_the_full_weight_of_its_list() -> None:
    results = _search(alpha=0.3, vector_k=1, limit=1)

    # "both" is the only vector hit and the best lexical one
    assert results[0].doc_id == "both"
    assert results[0].score == pytest.approx(1.0)
