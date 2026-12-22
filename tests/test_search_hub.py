"""Tests for SearchHub."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.index import Index, create_in
from whoosh_modern.searching.hub import SearchHub


def _index(docs: list[tuple[str, str]]) -> Index:
    ix = RamStorage().create_index(Schema(key=ID(stored=True), body=TEXT))
    with ix.writer() as writer:
        for key, body in docs:
            writer.add_document(key=key, body=body)
    return ix


@pytest.fixture
def hub() -> SearchHub:
    hub = SearchHub()
    hub.register("customers", _index([("c1", "john doe from paris")]))
    hub.register("orders", _index([("o1", "order for john doe"), ("o2", "order for jane")]))
    hub.register("products", _index([("p1", "doe deer statue")]), weight=0.5)
    return hub


def test_register_and_lookup(hub: SearchHub) -> None:
    assert hub.names() == ["customers", "orders", "products"]
    assert hub.weight("products") == 0.5
    assert hub.get("orders") is not None
    with pytest.raises(ValueError, match="already registered"):
        hub.register("orders", _index([]))
    hub.register("orders", _index([]), replace=True)
    with pytest.raises(ValueError, match="negative"):
        hub.register("x", _index([]), weight=-1)
    with pytest.raises(KeyError):
        hub.get("nope")
    with pytest.raises(KeyError):
        hub.weight("nope")


def test_search_all_uses_default_weights(hub: SearchHub) -> None:
    results = hub.search("doe", limit=None)
    assert results.counts == {"customers": 1, "orders": 1, "products": 1}
    assert results[-1].index == "products"
    assert results[-1].score == pytest.approx(0.5 / 61)


def test_search_weights_override_defaults(hub: SearchHub) -> None:
    results = hub.search("doe", limit=None, weights={"products": 3.0})
    assert results[0].index == "products"


def test_collections(hub: SearchHub) -> None:
    hub.create_collection("crm", ["customers", "orders", "customers"])
    assert hub.collections() == {"crm": ["customers", "orders"]}
    results = hub.search("doe", collection="crm", limit=None)
    assert set(results.counts) == {"customers", "orders"}
    with pytest.raises(ValueError, match="already exists"):
        hub.create_collection("crm", ["orders"])
    hub.create_collection("crm", ["orders"], replace=True)
    assert hub.collections()["crm"] == ["orders"]
    with pytest.raises(KeyError, match="unknown index"):
        hub.create_collection("bad", ["nope"])
    with pytest.raises(ValueError, match="at least one"):
        hub.create_collection("empty", [])
    hub.delete_collection("crm")
    assert hub.collections() == {}
    with pytest.raises(KeyError):
        hub.delete_collection("crm")
    with pytest.raises(KeyError):
        hub.search("doe", collection="crm")


def test_unregister_removes_from_collections(hub: SearchHub) -> None:
    hub.create_collection("crm", ["customers", "orders"])
    hub.unregister("orders")
    assert hub.names() == ["customers", "products"]
    assert hub.collections() == {"crm": ["customers"]}
    with pytest.raises(KeyError):
        hub.unregister("orders")


def test_search_indexes_and_kwargs(hub: SearchHub) -> None:
    results = hub.search("doe", indexes=["orders"], fusion="raw")
    assert results.fusion == "raw"
    assert set(results.counts) == {"orders"}
    with pytest.raises(ValueError, match="not both"):
        hub.search("doe", collection="x", indexes=["orders"])


def test_empty_hub() -> None:
    with pytest.raises(ValueError, match="no index"):
        SearchHub().search("x")


def test_auto_discover(tmp_path: Path) -> None:
    schema = Schema(key=ID(stored=True), body=TEXT)
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        ix = create_in(str(tmp_path / name), schema)
        with ix.writer() as writer:
            writer.add_document(key=name, body=f"shared {name}")
    (tmp_path / "not_an_index").mkdir()
    (tmp_path / "file.txt").write_text("x")
    hub = SearchHub()
    hub.register("alpha", _index([]))
    assert hub.auto_discover(tmp_path, weight=2.0) == ["beta"]
    assert hub.weight("beta") == 2.0
    assert [hit.fields["key"] for hit in hub.search("shared")] == ["beta"]
    with pytest.raises(NotADirectoryError):
        hub.auto_discover(tmp_path / "file.txt")


def test_auto_discover_skips_an_index_that_fails_to_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import whoosh.index

    schema = Schema(key=ID(stored=True), body=TEXT)
    for name in ("alpha", "broken"):
        (tmp_path / name).mkdir()
        create_in(str(tmp_path / name), schema)
    real_open_dir = whoosh.index.open_dir

    def open_dir(path: str, *args: object, **kwargs: object) -> Index:
        if path.endswith("broken"):
            raise OSError("corrupt index")
        return real_open_dir(path, *args, **kwargs)

    monkeypatch.setattr(whoosh.index, "open_dir", open_dir)
    assert SearchHub().auto_discover(tmp_path) == ["alpha"]
    assert "broken" in caplog.text


@pytest.mark.parametrize("parallel", [False, True])
def test_search_reuses_searchers_between_calls(monkeypatch, parallel):
    a = _index([("1", "alpha beta")])
    b = _index([("2", "alpha gamma")])
    opened: list[str] = []
    pairs: list[tuple[str, int]] = []
    for name, ix in (("a", a), ("b", b)):
        original = ix.searcher

        def counting(*args, _name=name, _original=original, **kwargs):
            opened.append(_name)
            pairs.append((_name, threading.get_ident()))
            return _original(*args, **kwargs)

        monkeypatch.setattr(ix, "searcher", counting)
    hub = SearchHub()
    hub.register("a", a)
    hub.register("b", b)
    for _ in range(5):
        assert len(hub.search("alpha", parallel=parallel).hits) == 2
    # One searcher per index and thread, not one per search. The pool may use
    # a new thread for each search, so check pairs rather than a total count.
    if parallel:
        assert len(pairs) == len(set(pairs))
    else:
        assert sorted(opened) == ["a", "b"]
    hub.close()
    assert len(hub.search("alpha", parallel=parallel).hits) == 2  # usable after close
    hub.close()
