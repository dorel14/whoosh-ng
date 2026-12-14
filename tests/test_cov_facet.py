"""Coverage tests for ``whoosh.sorting.facet`` (facets, categorizers, maps)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from whoosh import fields, query, sorting
from whoosh.filedb.filestore import RamStorage
from whoosh.sorting import facet as fc


def _index(schema, docs):
    ix = RamStorage().create_index(schema)
    w = ix.writer()
    for d in docs:
        w.add_document(**d)
    w.commit()
    return ix


def _everything():
    return query.Every()


def test_facettype_defaults() -> None:
    f = fc.FacetType()
    with pytest.raises(NotImplementedError):
        f.categorizer(None)
    assert f.default_name() == "facet"
    assert isinstance(f.map(), fc.OrderedList)
    assert isinstance(f.map(fc.Count), fc.Count)
    f.maptype = fc.Best
    assert isinstance(f.map(), fc.Best)
    assert isinstance(f.map(fc.Count), fc.Best)


def test_categorizer_compat_and_defaults() -> None:
    c = fc.Categorizer()
    assert c.set_searcher(None, 0) is None
    with pytest.raises(NotImplementedError):
        c.key_for(None, 0)
    with pytest.raises(NotImplementedError):
        c.keys_for(None, 0)
    assert c.key_to_name("k") == "k"

    class Legacy(fc.Categorizer):
        def key_for_id(self, docid):
            return docid * 2

        def keys_for_id(self, docid):
            return [docid]

    assert Legacy().key_for(None, 3) == 6
    assert Legacy().keys_for(None, 3) == [3]

    class LegacyMatcher(fc.Categorizer):
        def key_for_matcher(self, matcher):
            return "m"

    assert LegacyMatcher().key_for("x", 0) == "m"


def test_field_facet_sorting_forward_and_reverse() -> None:
    schema = fields.Schema(
        t=fields.ID(stored=True),
        s=fields.ID(sortable=True, stored=True),
        n=fields.NUMERIC(sortable=True, stored=True),
        txt=fields.KEYWORD(stored=True),
    )
    docs = [
        {"t": "1", "s": "b", "n": 2, "txt": "x"},
        {"t": "2", "s": "a", "n": 3, "txt": "z"},
        {"t": "3", "s": "c", "n": 1, "txt": "y"},
    ]
    ix = _index(schema, docs)
    with ix.searcher() as s:
        for field, expected in [("s", ["2", "1", "3"]), ("n", ["3", "1", "2"])]:
            r = s.search(_everything(), sortedby=field)
            assert [h["t"] for h in r] == expected
            r = s.search(_everything(), sortedby=sorting.FieldFacet(field, reverse=True))
            assert [h["t"] for h in r] == expected[::-1]
        # Non column field uses PostingCategorizer (cached across calls)
        for _ in range(2):
            r = s.search(_everything(), sortedby="txt")
            assert [h["t"] for h in r] == ["1", "3", "2"]
        r = s.search(_everything(), sortedby=sorting.FieldFacet("txt", reverse=True))
        assert [h["t"] for h in r] == ["2", "3", "1"]
        r = s.search(_everything(), groupedby="txt")
        assert sorted(r.groups().keys()) == ["x", "y", "z"]


def test_reversed_column_categorizer() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), s=fields.ID(sortable=True))
    ix = _index(schema, [{"t": "1", "s": "b"}, {"t": "2", "s": "a"}, {"t": "3", "s": "c"}])
    with ix.searcher() as s:
        cat = fc.FieldFacet("s", reverse=True).categorizer(s)
        assert isinstance(cat, fc.ColumnCategorizer)
        r = s.search(_everything(), sortedby=sorting.FieldFacet("s", reverse=True))
        assert [h["t"] for h in r] == ["3", "1", "2"]
        rc = fc.ReversedColumnCategorizer(s, "s")
        rc.set_searcher(s, 0)
        keys = [rc.key_for(None, i) for i in range(3)]
        assert [rc.key_to_name(k) for k in keys] == [b"b", b"a", b"c"] or [
            rc.key_to_name(k) for k in keys
        ] == ["b", "a", "c"]


def test_overlapping_categorizer_posting_path() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), tag=fields.KEYWORD)
    ix = _index(
        schema,
        [{"t": "1", "tag": "a b"}, {"t": "2", "tag": "b"}, {"t": "3", "tag": ""}],
    )
    with ix.searcher() as s:
        r = s.search(_everything(), groupedby=sorting.FieldFacet("tag", allow_overlap=True))
        g = r.groups()
        assert sorted(g[("a")]) == [0]
        assert sorted(g["b"]) == [0, 1]
        assert g[None] == [2]
        cat = fc.OverlappingCategorizer(s, "tag")
        cat.set_searcher(s, 0)
        assert cat.key_for(None, 0) == "a"
        assert cat.key_for(None, 2) is None


def test_overlapping_categorizer_sortable_keyword_uses_postings() -> None:
    # A sortable KEYWORD stores one VarBytesColumn value per document, not a
    # list, so the categorizer reads the postings instead of the column.
    schema = fields.Schema(t=fields.ID(stored=True), tag=fields.KEYWORD(sortable=True))
    ix = _index(schema, [{"t": "1", "tag": "a b"}, {"t": "2", "tag": "b"}])
    with ix.searcher() as s:
        cat = fc.OverlappingCategorizer(s, "tag")
        assert not cat._use_column
        cat.set_searcher(s, 0)
        assert sorted(cat.keys_for(None, 0)) == ["a", "b"]
        assert cat.key_for(None, 1) == "b"
        r = s.search(_everything(), groupedby=sorting.FieldFacet("tag", allow_overlap=True))
        assert sorted(r.groups()["b"]) == [0, 1]


def test_overlapping_categorizer_vectors() -> None:
    schema = fields.Schema(
        t=fields.ID(stored=True), body=fields.TEXT(vector=True), plain=fields.TEXT(vector=True)
    )
    ix = _index(schema, [{"t": "1", "body": "red blue"}, {"t": "2", "plain": "x"}])
    with ix.searcher() as s:
        cat = fc.OverlappingCategorizer(s, "body")
        assert cat._use_vectors
        cat.set_searcher(s, 0)
        assert sorted(cat.keys_for(None, 0)) == ["blue", "red"]
        assert cat.key_for(None, 0) in ("blue", "red")
        # Document without a vector for this field
        assert cat.keys_for(None, 1) == []
        assert cat.key_for(None, 1) is None


def test_query_facet() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), a=fields.KEYWORD)
    ix = _index(schema, [{"t": "1", "a": "x y"}, {"t": "2", "a": "y"}, {"t": "3", "a": "z"}])
    qd = {"x": query.Term("a", "x"), "y": query.Term("a", "y")}
    with ix.searcher() as s:
        r = s.search(_everything(), groupedby=sorting.QueryFacet(qd, other="rest"))
        g = r.groups()
        assert g["x"] == [0]
        assert g["y"] == [1]
        assert g["rest"] == [2]
        r = s.search(_everything(), groupedby=sorting.QueryFacet(qd, allow_overlap=True))
        g = r.groups()
        assert sorted(g["y"]) == [0, 1]
        r = s.search(_everything(), groupedby=sorting.QueryFacet(qd, allow_overlap=True, other="o"))
        assert r.groups()["o"] == [2]
        r = s.search(_everything(), sortedby=sorting.QueryFacet(qd, other="rest"))
        assert len(r) == 3


def test_range_facets() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), n=fields.NUMERIC(stored=True))
    ix = _index(schema, [{"t": str(i), "n": i} for i in (1, 5, 11, 25)])
    with ix.searcher() as s:
        rf = sorting.RangeFacet("n", 0, 30, 10, hardend=True)
        assert rf.default_name() == "n"
        g = s.search(_everything(), groupedby=rf).groups()
        assert g[(0, 10)] == [0, 1]
        assert g[(10, 20)] == [2]
        assert g[(20, 30)] == [3]
        rf = sorting.RangeFacet("n", 0, 30, [5, 10])
        assert list(rf.querydict)[:3] == [(0, 5), (5, 15), (15, 25)]
    with pytest.raises(Exception, match="No gap"):
        sorting.RangeFacet("n", 0, 10, 0)


def test_date_range_facet() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), d=fields.DATETIME(stored=True))
    base = datetime(2020, 1, 1)
    ix = _index(
        schema,
        [{"t": "1", "d": base}, {"t": "2", "d": base + timedelta(days=12)}],
    )
    with ix.searcher() as s:
        f = sorting.DateRangeFacet("d", base, base + timedelta(days=20), timedelta(days=10))
        g = s.search(_everything(), groupedby=f).groups()
        assert g == {
            (base, base + timedelta(days=10)): [0],
            (base + timedelta(days=10), base + timedelta(days=20)): [1],
        }


def test_score_facet_and_multi() -> None:
    schema = fields.Schema(t=fields.ID(stored=True), a=fields.TEXT, b=fields.ID(sortable=True))
    ix = _index(
        schema,
        [
            {"t": "1", "a": "xx", "b": "k"},
            {"t": "2", "a": "xx xx xx", "b": "k"},
            {"t": "3", "a": "xx", "b": "a"},
        ],
    )
    with ix.searcher() as s:
        r = s.search(query.Term("a", "xx"), sortedby=sorting.ScoreFacet())
        assert len(r) == 3
        mf = sorting.MultiFacet().add_field("b").add_score()
        mf.add_query({"q": query.Term("a", "xx")}).add_facet(sorting.FieldFacet("b"))
        assert len(mf.facets) == 4
        r = s.search(query.Term("a", "xx"), sortedby=mf)
        assert len(r) == 3
        mf2 = sorting.MultiFacet(["b", sorting.ScoreFacet()])
        r = s.search(query.Term("a", "xx"), sortedby=mf2)
        assert r[0]["t"] == "3"
        with pytest.raises(TypeError):
            mf.add_facet("b")
        with pytest.raises(Exception, match="Don't know"):
            sorting.MultiFacet([1])
        with pytest.raises(Exception, match="No facets"):
            sorting.MultiFacet().categorizer(s)
        # Multi categorizer with overlap
        mf3 = sorting.MultiFacet([sorting.FieldFacet("b")])
        assert mf3.categorizer(s) is not None


def test_function_translate_stored_facets() -> None:
    schema = fields.Schema(
        t=fields.ID(stored=True), s=fields.STORED, n=fields.NUMERIC(sortable=True, stored=True)
    )
    ix = _index(
        schema,
        [
            {"t": "1", "s": "a b", "n": 1},
            {"t": "2", "s": "b", "n": 5},
            {"t": "3", "s": "c", "n": 3},
        ],
    )
    with ix.searcher() as s:
        ff = sorting.FunctionFacet(lambda sr, docid: -docid)
        r = s.search(_everything(), sortedby=ff)
        assert [h["t"] for h in r] == ["3", "2", "1"]
        tf = sorting.TranslateFacet(lambda v: -v, sorting.FieldFacet("n"))
        r = s.search(_everything(), sortedby=tf)
        assert [h["t"] for h in r] == ["2", "3", "1"]
        sf = sorting.StoredFieldFacet("s")
        r = s.search(_everything(), sortedby=sf)
        assert [h["t"] for h in r] == ["1", "2", "3"]
        g = s.search(
            _everything(), groupedby=sorting.StoredFieldFacet("s", allow_overlap=True)
        ).groups()
        assert sorted(g["b"]) == [0, 1]
        g = s.search(
            _everything(),
            groupedby=sorting.StoredFieldFacet("s", allow_overlap=True, split_fn=lambda v: [v[0]]),
        ).groups()
        assert sorted(g["a"]) == [0]


def test_facets_collection() -> None:
    f = sorting.Facets()
    assert f.add_field("a") is f
    f.add_query("q", {"x": query.Term("a", "x")})
    assert set(f.names()) == {"a", "q"}
    assert dict(f.items()).keys() == f.facets.keys()
    assert f.facets["a"].fieldname == "a"
    with pytest.raises(Exception, match="not a facet"):
        f.add_facet("z", "nope")
    with pytest.raises(Exception, match="not a Facets"):
        f.add_facets(5)
    g = sorting.Facets({"a": sorting.FieldFacet("other")})
    f.add_facets(g, replace=False)
    assert f.facets["a"].fieldname == "a"
    f.add_facets(g)
    assert f.facets["a"].fieldname == "other"

    assert "f" in sorting.Facets.from_groupedby("f").facets
    assert "x" in sorting.Facets.from_groupedby(sorting.FieldFacet("x")).facets
    both = sorting.Facets.from_groupedby(["a", ("b", sorting.FieldFacet("c"))[:1]])
    assert set(both.facets) == {"a", "b"}
    assert "d" in sorting.Facets.from_groupedby({"d": sorting.FieldFacet("d")}).facets
    assert sorting.Facets.from_groupedby(both).facets.keys() == both.facets.keys()
    with pytest.raises(Exception, match="Don't know"):
        sorting.Facets.from_groupedby(3)


def test_facet_maps() -> None:
    for cls in (fc.OrderedList, fc.UnorderedList, fc.Count, fc.Best):
        m = cls()
        m.add("g", 5, 2)
        m.add("g", 3, 1)
        m.add("h", 9, 0)
        assert cls.__name__ in repr(m)
        d = m.as_dict()
        assert set(d) == {"g", "h"}
    m = fc.OrderedList()
    m.add("g", 5, 2)
    m.add("g", 3, 1)
    assert m.as_dict()["g"] == [3, 5]
    m = fc.Count()
    m.add("g", 1, 1)
    m.add("g", 2, 1)
    assert m.as_dict() == {"g": 2}
    m = fc.Best()
    m.add("g", 5, 2)
    m.add("g", 3, 1)
    m.add("g", 4, 9)
    assert m.as_dict() == {"g": 3}
    with pytest.raises(NotImplementedError):
        fc.FacetMap().add("g", 1, 1)
    with pytest.raises(NotImplementedError):
        fc.FacetMap().as_dict()
