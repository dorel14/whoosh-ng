"""Tests for SPLADE-style sparse retrieval (whoosh_modern.sparse)."""

from __future__ import annotations

import math
import os
import random
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import create_in, open_dir
from whoosh.qparser import QueryParser
from whoosh.query import Or, Term
from whoosh_modern.sparse import (
    SPARSE,
    LibEmbeddingSparseEncoder,
    SparseEncoder,
    SparseQuery,
    to_sparse_dict,
)

DOCS = {
    "a": {"cat": 1.2, "pet": 0.4},
    "b": {"dog": 1.1, "pet": 0.9},
    "c": {"car": 2.0},
}


def _dot(q: dict[str, float], d: dict[str, float]) -> float:
    return sum(w * d[t] for t, w in q.items() if t in d)


def _index(docs: dict[str, dict[str, float]], **field_kwargs: Any) -> Any:
    schema = Schema(id=ID(stored=True), terms=SPARSE(**field_kwargs), body=TEXT)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for doc_id, vec in docs.items():
            w.add_document(id=doc_id, terms=vec, body=f"document {doc_id * 3}")
    return ix


class TestToSparseDict:
    def test_mapping_and_int_keys(self) -> None:
        assert to_sparse_dict({"a": 1, 7: 0.5}) == {"a": 1.0, "7": 0.5}

    def test_pairs_and_objects(self) -> None:
        assert to_sparse_dict(([3, 9], [0.2, 0.7])) == {"3": 0.2, "9": 0.7}
        emb = types.SimpleNamespace(indices=[1, 2], values=[0.5, 0.25])
        assert to_sparse_dict(emb) == {"1": 0.5, "2": 0.25}

    def test_drops_non_positive_and_sums_duplicates(self) -> None:
        assert to_sparse_dict(([1, 1, 2, 3], [0.5, 0.25, 0.0, -1.0])) == {"1": 0.75}

    def test_top_terms(self) -> None:
        assert to_sparse_dict({"a": 0.1, "b": 0.9, "c": 0.5}, top_terms=2) == {"b": 0.9, "c": 0.5}

    @pytest.mark.parametrize("bad", [math.nan, math.inf])
    def test_rejects_non_finite(self, bad: float) -> None:
        with pytest.raises(ValueError, match="finite"):
            to_sparse_dict({"a": bad})

    def test_rejects_mismatch_and_bad_type(self) -> None:
        with pytest.raises(ValueError, match="indices"):
            to_sparse_dict(([1, 2], [0.5]))
        with pytest.raises(TypeError, match="sparse vector"):
            to_sparse_dict("cat dog")
        with pytest.raises(TypeError, match="integer index"):
            to_sparse_dict(([1.5j], [0.5]))


class TestSearch:
    def test_scores_are_dot_products(self) -> None:
        ix = _index(DOCS)
        q = {"pet": 1.0, "cat": 0.5, "unknown": 3.0}
        with ix.searcher() as s:
            hits = s.search(SparseQuery("terms", q))
            got = {h["id"]: h.score for h in hits}
        assert set(got) == {"a", "b"}
        for doc_id, score in got.items():
            assert score == pytest.approx(_dot(q, DOCS[doc_id]))
        assert [h for h in got] == ["a", "b"]  # 1.0 > 0.9

    def test_ranking_matches_brute_force_on_many_docs(self, tmp_path: Path) -> None:
        rng = random.Random(7)
        vocab = [str(i) for i in range(300)]
        docs = {
            f"d{i}": {t: round(rng.uniform(0.05, 3.0), 4) for t in rng.sample(vocab, 25)}
            for i in range(400)
        }
        schema = Schema(id=ID(stored=True), terms=SPARSE())
        ix = create_in(str(tmp_path), schema)
        items = list(docs.items())
        for start in range(0, len(items), 100):  # several segments
            with ix.writer() as w:
                for doc_id, vec in items[start : start + 100]:
                    w.add_document(id=doc_id, terms=vec)
        query = {t: rng.uniform(0.1, 2.0) for t in rng.sample(vocab, 12)}
        expected = sorted(docs, key=lambda d: (-_dot(query, docs[d]), d))[:10]

        for optimize in (False, True):
            if optimize:
                ix.optimize()
            ix = open_dir(str(tmp_path))
            with ix.searcher() as s:
                hits = s.search(SparseQuery("terms", query), limit=10)
                got = [(h["id"], h.score) for h in hits]
            assert [score for _, score in got] == pytest.approx(
                [_dot(query, docs[d]) for d in expected]
            )

    def test_query_top_terms(self) -> None:
        q = SparseQuery("terms", {"pet": 1.0, "cat": 0.1, "car": 0.05}, top_terms=1)
        assert q.vector == {"pet": 1.0}
        with _index(DOCS).searcher() as s:
            assert sorted(h["id"] for h in s.search(q)) == ["a", "b"]

    def test_field_top_terms_and_boost(self) -> None:
        ix = _index({"a": {"x": 1.0, "y": 0.1}}, top_terms=1, field_boost=2.0)
        with ix.searcher() as s:
            assert len(s.search(SparseQuery("terms", {"y": 1.0}))) == 0
            [hit] = s.search(SparseQuery("terms", {"x": 1.5}))
            assert hit.score == pytest.approx(1.5 * 1.0 * 2.0)

    def test_combines_with_text_queries(self) -> None:
        ix = _index(DOCS)
        with ix.searcher() as s:
            hits = s.search(Or([SparseQuery("terms", {"car": 1.0}), Term("body", "aaa")]))
            assert sorted(h["id"] for h in hits) == ["a", "c"]

    def test_query_boost_and_empty_query(self) -> None:
        ix = _index(DOCS)
        with ix.searcher() as s:
            [hit] = s.search(SparseQuery("terms", {"car": 1.0}, boost=3.0))
            assert hit.score == pytest.approx(6.0)
            assert len(s.search(SparseQuery("terms", {}))) == 0
        assert repr(SparseQuery("terms", {"a": 1})) == "SparseQuery('terms', 1 terms)"

    def test_query_parser(self) -> None:
        ix = _index(DOCS)
        q = QueryParser("terms", ix.schema).parse("pet")
        assert isinstance(q, SparseQuery)
        assert q.vector == {"pet": 1.0}
        with ix.searcher() as s:
            assert sorted(h["id"] for h in s.search(q)) == ["a", "b"]
        q = ix.schema["terms"].parse_query("terms", "pet cat:0.5 pet", boost=2.0)
        assert (q.vector, q.boost) == ({"pet": 2.0, "cat": 0.5}, 2.0)
        with pytest.raises(ValueError, match="cat:abc"):
            ix.schema["terms"].parse_query("terms", "pet cat:abc")

    def test_stored_value_and_tokenize(self) -> None:
        schema = Schema(id=ID(stored=True), terms=SPARSE(stored=True))
        ix = RamStorage().create_index(schema)
        with ix.writer() as w:
            w.add_document(id="a", terms={"cat": 1.0})
        with ix.searcher() as s:
            assert s.document(id="a")["terms"] == {"cat": 1.0}
        with pytest.raises(TypeError, match="sparse"):
            list(schema["terms"].tokenize("cat"))

    def test_update_document_replaces_postings(self) -> None:
        schema = Schema(id=ID(stored=True, unique=True), terms=SPARSE())
        ix = RamStorage().create_index(schema)
        with ix.writer() as w:
            w.add_document(id="a", terms={"cat": 1.0})
        with ix.writer() as w:
            w.update_document(id="a", terms={"dog": 1.0})
        with ix.searcher() as s:
            assert len(s.search(SparseQuery("terms", {"cat": 1.0}))) == 0
            assert len(s.search(SparseQuery("terms", {"dog": 1.0}))) == 1


class _FakeModel:
    def __init__(self, model_name: str, **kwargs: Any) -> None:
        self.model_name = model_name
        self.kwargs = kwargs
        self.closed = False

    def embed(self, texts: list[str], **options: Any) -> list[Any]:
        self.embed_options = options
        return [types.SimpleNamespace(indices=[len(t), 1], values=[1.0, 0.5]) for t in texts]

    def query_embed(self, texts: list[str]) -> list[Any]:
        return [types.SimpleNamespace(indices=[7, 8], values=[0.5, 2.0]) for _ in texts]

    def close(self) -> None:
        self.closed = True


class TestEncoder:
    def test_lazy_load_and_encode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = types.ModuleType("libembedding")
        fake.SparseTextEmbedding = _FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "libembedding", fake)

        encoder = LibEmbeddingSparseEncoder("m", top_terms=1, min_weight=0.2, threads=2)
        assert isinstance(encoder, SparseEncoder)
        assert encoder.encode([]) == []
        assert encoder._model is None  # pyright: ignore[reportPrivateUsage]
        assert encoder.encode(["abc", "hello"]) == [{"3": 1.0}, {"5": 1.0}]
        model = encoder._model  # pyright: ignore[reportPrivateUsage]
        assert model.kwargs == {"top_terms": 1, "min_weight": 0.2, "threads": 2}
        encoder.close()
        assert model.closed
        assert encoder._model is None  # pyright: ignore[reportPrivateUsage]

    def test_encode_query_uses_query_embed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = types.ModuleType("libembedding")
        fake.SparseTextEmbedding = _FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "libembedding", fake)

        encoder = LibEmbeddingSparseEncoder("m", top_terms=1, prune_ratio=0.1)
        assert encoder.encode_query([]) == []
        assert encoder._model is None  # pyright: ignore[reportPrivateUsage]
        (vector,) = encoder.encode_query(["abc"])
        assert vector == {"8": 2.0}
        assert vector.model_id == "m"  # type: ignore[attr-defined]
        encoder.encode(["abc"])
        model = encoder._model  # pyright: ignore[reportPrivateUsage]
        assert model.embed_options == {"prune_ratio": 0.1}
        assert "prune_ratio" not in model.kwargs

    def test_encode_query_on_old_libembedding(self) -> None:
        encoder = LibEmbeddingSparseEncoder("m")
        encoder._model = types.SimpleNamespace(embed=None)  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(RuntimeError, match="2.5"):
            encoder.encode_query(["abc"])

    def test_concurrent_first_use_loads_one_model(self, monkeypatch: pytest.MonkeyPatch) -> None:
        created: list[Any] = []
        barrier = threading.Barrier(8)

        class _SlowModel(_FakeModel):
            def __init__(self, model_name: str, **kwargs: Any) -> None:
                time.sleep(0.05)
                super().__init__(model_name, **kwargs)
                created.append(self)

        fake = types.ModuleType("libembedding")
        fake.SparseTextEmbedding = _SlowModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "libembedding", fake)
        encoder = LibEmbeddingSparseEncoder("m")

        def _encode() -> None:
            barrier.wait()
            encoder.encode(["abc"])

        threads = [threading.Thread(target=_encode) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(created) == 1


@pytest.mark.skipif(
    os.environ.get("WHOOSH_NG_RUN_MODEL_TESTS") != "1",
    reason="downloads a SPLADE model; set WHOOSH_NG_RUN_MODEL_TESTS=1",
)
def test_real_splade_model() -> None:  # pragma: no cover - opt-in
    pytest.importorskip("libembedding")
    encoder = LibEmbeddingSparseEncoder(top_terms=64)
    texts = ["the cat sleeps on the sofa", "stock markets fell sharply today"]
    vectors = encoder.encode(texts)
    ix = _index({str(i): v for i, v in enumerate(vectors)})
    with ix.searcher() as s:
        hits = s.search(SparseQuery("terms", encoder.encode_query(["a kitten napping"])[0]))
        assert hits[0]["id"] == "0"
