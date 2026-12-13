"""Coverage tests for whoosh_modern.models.auto."""

import asyncio
import dataclasses
import logging

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh_modern.models.auto import AutoIndexer, _find_id_field


@dataclasses.dataclass
class Doc:
    id: str
    title: str


@dataclasses.dataclass
class NoId:
    n: int


def _ix(model):
    from whoosh_modern.models.base import ModelIndex

    mi = ModelIndex(model)
    return RamStorage().create_index(mi.schema)


def _count(ix):
    with ix.searcher() as s:
        return s.doc_count()


def test_index_and_remove():
    ix = _ix(Doc)
    auto = AutoIndexer(ix)
    auto.register(Doc)
    d = Doc("1", "hello")
    auto.index(d)
    auto.index(Doc("1", "again"))  # update, not duplicate
    assert _count(ix) == 1
    auto.remove(d)
    assert _count(ix) == 0


def test_unregistered_errors():
    auto = AutoIndexer(_ix(Doc))
    with pytest.raises(ValueError, match="not registered"):
        auto.index(Doc("1", "x"))
    with pytest.raises(ValueError, match="not registered"):
        auto.remove(Doc("1", "x"))


def test_remove_no_id_field_and_none_id():
    auto = AutoIndexer(_ix(Doc))
    auto.register(NoId)
    assert _find_id_field(auto._registry[NoId]) is None
    with pytest.raises(ValueError, match="No ID field"):
        auto.remove(NoId(1))
    auto.register(Doc)
    with pytest.raises(ValueError, match="ID value is None"):
        auto.remove(Doc(None, "x"))  # type: ignore[arg-type]


def test_async():
    ix = _ix(Doc)
    auto = AutoIndexer(ix)
    auto.register(Doc)

    async def run():
        d = Doc("7", "z")
        await auto.index_async(d)
        assert _count(ix) == 1
        await auto.remove_async(d)

    asyncio.run(run())
    assert _count(ix) == 0


def test_handle_error_modes(caplog):
    auto = AutoIndexer(_ix(Doc), on_error="raise")
    with pytest.raises(RuntimeError, match="boom"):
        auto._handle_error(RuntimeError("boom"))
    auto.on_error = "log"
    with caplog.at_level(logging.ERROR):
        auto._handle_error(RuntimeError("logged"))
    assert "logged" in caplog.text
    auto.on_error = "skip"
    auto._handle_error(RuntimeError("quiet"))


def test_sqlalchemy_listeners():
    sa = pytest.importorskip("sqlalchemy")
    from sqlalchemy import Column, String, create_engine
    from sqlalchemy.orm import Session, declarative_base

    base = declarative_base()

    class Item(base):
        __tablename__ = "item"
        id = Column(String, primary_key=True)
        name = Column(String)

    from whoosh_modern.models.base import ModelIndex

    ix = RamStorage().create_index(ModelIndex(Item).schema)
    auto = AutoIndexer(ix)
    auto.register(Item)
    assert Item in auto._listeners
    engine = create_engine("sqlite://")
    base.metadata.create_all(engine)
    with Session(engine) as s:
        it = Item(id="a", name="n")
        s.add(it)
        s.commit()
        assert _count(ix) == 1
        it.name = "m"
        s.commit()
        assert _count(ix) == 1
        s.delete(it)
        s.commit()
    assert _count(ix) == 0
    assert sa


def test_dataclass_id_field_is_whoosh_id():
    """Regression: dataclass ``id: str`` used to map to TEXT, so remove() failed."""
    from whoosh.fields import ID
    from whoosh_modern.models.base import ModelIndex

    assert isinstance(ModelIndex(Doc).schema["id"], ID)
    assert _find_id_field(ModelIndex(Doc)) == "id"
    assert _find_id_field(ModelIndex(NoId)) is None  # numeric id never promoted


def test_dataclass_int_id_stays_numeric():
    from whoosh.fields import NUMERIC
    from whoosh_modern.models.base import ModelIndex

    @dataclasses.dataclass
    class IntId:
        id: int
        name: str

    assert isinstance(ModelIndex(IntId).schema["id"], NUMERIC)
