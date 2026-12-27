"""Check that a SPARSE field refuses vectors from another encoder (#677).

Author: dorel14
Version: 1.0.0
"""

import copy
import pickle
from pathlib import Path
from typing import Any

import pytest

from whoosh import fields, query
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh.writing import BufferedWriter
from whoosh_modern.searching.hybrid import HybridSearcher
from whoosh_modern.sparse import (
    SPARSE,
    EncodedSparse,
    LibEmbeddingSparseEncoder,
    SparseModelMismatchError,
    SparseQuery,
)

FP32 = EncodedSparse({"cat": 1.0}, "splade")
INT8 = EncodedSparse({"cat": 1.0}, "splade-int8")


def _schema(model: str | None = "splade") -> fields.Schema:
    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        body=fields.TEXT(stored=True),
        terms=SPARSE(stored=True, model=model),
    )


@pytest.fixture(params=["ram", "file"])
def ix(request: pytest.FixtureRequest, tmp_path: Path) -> Any:
    storage = RamStorage() if request.param == "ram" else FileStorage(str(tmp_path))
    storage.create_index(_schema())
    index = storage.open_index()  # the identifier survives a reopen
    with index.writer() as w:
        w.add_document(id="a", body="first", terms=FP32)
    return index


def _ids(ix: Any, q: Any) -> list[str]:
    with ix.searcher() as s:
        return sorted(hit["id"] for hit in s.search(q, limit=None))


def test_matching_and_plain_vectors_are_accepted(ix: Any) -> None:
    with ix.writer() as w:
        w.add_document(id="b", terms={"cat": 2.0})
    assert ix.schema["terms"].model == "splade"
    assert _ids(ix, SparseQuery("terms", FP32)) == ["a", "b"]
    assert _ids(ix, SparseQuery("terms", {"cat": 1.0})) == ["a", "b"]
    with ix.searcher() as s:
        stored = s.document(id="a")["terms"]
    assert type(stored) is dict  # the index never holds the custom class


@pytest.mark.parametrize("method", ["add_document", "update_document"])
def test_refused_document_changes_nothing(ix: Any, method: str) -> None:
    w = ix.writer()
    with pytest.raises(SparseModelMismatchError, match="splade-int8"):
        getattr(w, method)(id="a", body="ghost", terms=INT8)
    w.add_document(id="c", body="next", terms=FP32)
    w.commit()
    # The replaced document is still there, and nothing leaked to the next one
    assert _ids(ix, query.Every()) == ["a", "c"]
    assert _ids(ix, query.Term("body", "ghost")) == []


def test_batch_and_buffered_writers_check(ix: Any) -> None:
    w = ix.writer()
    with pytest.raises(SparseModelMismatchError):
        w.add_batch([{"id": "b", "terms": INT8}])
    w.cancel()
    buffered = BufferedWriter(ix, period=None, limit=10)
    with pytest.raises(SparseModelMismatchError):
        buffered.add_document(id="b", terms=INT8)
    with pytest.raises(SparseModelMismatchError):
        buffered.update_document(id="a", terms=INT8)
    buffered.close()
    assert _ids(ix, query.Every()) == ["a"]


@pytest.mark.parametrize(
    "search",
    [
        lambda s: s.search(SparseQuery("terms", INT8)),
        lambda s: s.search(SparseQuery("terms", {"cat": 1.0}, model_id="splade-int8")),
        lambda s: s.search(query.Every(), filter=SparseQuery("terms", INT8)),
        lambda s: HybridSearcher(
            s, sparse_field="terms", vector_column=None, vector_provider=_None()
        ).search("first", sparse_vector=INT8),
    ],
    ids=["query", "explicit-id", "filter", "hybrid"],
)
def test_query_from_another_encoder_is_refused(ix: Any, search: Any) -> None:
    with ix.searcher() as s, pytest.raises(SparseModelMismatchError, match="rebuild"):
        search(s)


class _None:
    def search(self, vector: Any, k: int = 10) -> list:
        return []


def test_field_without_model_is_not_checked() -> None:
    ix = RamStorage().create_index(_schema(model=None))
    with ix.writer() as w:
        w.add_document(id="a", terms=INT8)
    assert _ids(ix, SparseQuery("terms", FP32)) == ["a"]


def test_schema_saved_without_the_attribute_still_opens() -> None:
    field = SPARSE()
    del field.__dict__["model"]
    old = pickle.loads(pickle.dumps(field))
    assert old.model is None
    old.check_value("terms", INT8)


def test_encoded_vector_copies_and_pickles() -> None:
    assert copy.copy(INT8).model_id == copy.deepcopy(INT8).model_id == "splade-int8"
    assert type(pickle.loads(pickle.dumps(INT8))) is dict


def test_encoder_tags_its_vectors() -> None:
    class Model:
        def embed(self, texts: list) -> list:
            return [{"cat": 1.0} for _ in texts]

    for options, expected in (({}, "name"), ({"model_id": "mine"}, "mine")):
        encoder = LibEmbeddingSparseEncoder("name", **options)
        encoder._model = Model()
        assert encoder.encode(["x"])[0].model_id == expected


def test_only_schemas_with_a_declared_model_are_checked() -> None:
    assert not _schema(model=None).checks_values
    added = fields.Schema(id=fields.ID)
    assert not added.checks_values
    added.add("terms", SPARSE(model="splade"))
    assert added.checks_values
    assert pickle.loads(pickle.dumps(added)).checks_values


def test_dynamic_sparse_field_is_checked() -> None:
    schema = fields.Schema(id=fields.ID)
    schema.add("*_terms", SPARSE(model="splade"), glob=True)
    ix = RamStorage().create_index(schema)
    w = ix.writer()
    with pytest.raises(SparseModelMismatchError):
        w.add_document(id="a", title_terms=INT8)
    w.cancel()
