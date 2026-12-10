"""Per-searcher cache of filter doc sets (Searcher._query_to_comb)."""

from __future__ import annotations

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh.query import NumericRange, Or, Term


def _index(n: int = 300):
    schema = fields.Schema(
        id=fields.ID(stored=True), body=fields.TEXT, cat=fields.KEYWORD, price=fields.NUMERIC
    )
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        for i in range(n):
            w.add_document(id=str(i), body=f"alpha w{i % 5}", cat=f"c{i % 4}", price=i)
    return ix


def _ids(results):
    return sorted(int(h["id"]) for h in results)


def test_cached_filter_gives_same_results_and_is_reused() -> None:
    ix = _index()
    f = NumericRange("price", 10, 120)
    with ix.searcher() as s:
        first = _ids(s.search(Term("body", "alpha"), filter=f, limit=None))
        assert first == list(range(10, 121))
        comb = s._comb_cache[f]
        again = _ids(
            s.search(Term("body", "w2"), filter=NumericRange("price", 10, 120), limit=None)
        )
        assert again == [i for i in range(10, 121) if i % 5 == 2]
        assert s._comb_cache[f] is comb  # equal query hits the cache
        masked = _ids(s.search(Term("body", "w1"), mask=Term("cat", "c1"), limit=None))
        assert masked == [i for i in range(300) if i % 5 == 1 and i % 4 != 1]


def test_cache_is_bounded_lru() -> None:
    ix = _index()
    with ix.searcher() as s:
        s.FILTER_CACHE_SIZE = 3
        for c in ("c0", "c1", "c2"):
            s.search(Term("body", "alpha"), filter=Term("cat", c))
        s.search(Term("body", "alpha"), filter=Term("cat", "c0"))  # c0 becomes most recent
        s.search(Term("body", "alpha"), filter=Term("cat", "c3"))  # evicts c1
        assert list(s._comb_cache) == [Term("cat", "c2"), Term("cat", "c0"), Term("cat", "c3")]


def test_unhashable_filter_is_not_cached(monkeypatch) -> None:
    ix = _index()
    f = Or([Term("cat", "c0"), Term("cat", "c1")])
    monkeypatch.setattr(type(f), "__hash__", None)
    with ix.searcher() as s:
        hits = _ids(s.search(Term("body", "alpha"), filter=f, limit=None))
        assert hits == [i for i in range(300) if i % 4 in (0, 1)]
        assert s._comb_cache == {}


def test_new_searcher_after_index_change_starts_empty() -> None:
    ix = _index()
    f = Term("cat", "c0")
    s = ix.searcher()
    assert len(s.search(Term("body", "alpha"), filter=f, limit=None)) == 75
    with ix.writer() as w:
        w.add_document(id="999", body="alpha", cat="c0", price=1)
    s2 = s.refresh()
    assert s2 is not s
    assert s2._comb_cache == {}
    assert len(s2.search(Term("body", "alpha"), filter=f, limit=None)) == 76
    s2.close()
