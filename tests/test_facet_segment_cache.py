"""Tests for the per-segment cache of OverlappingCategorizer value lists."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh.sorting import Count, FieldFacet
from whoosh.sorting import facet as facet_mod


def _groups(ix):
    with ix.searcher() as s:
        r = s.search(
            query.Every(),
            groupedby={"tag": FieldFacet("tag", allow_overlap=True)},
            maptype=Count,
        )
        return dict(r.groups("tag"))


def test_lists_are_reused_and_follow_new_segments(monkeypatch):
    facet_mod._LISTS_CACHE.clear()
    schema = fields.Schema(tag=fields.KEYWORD)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(tag="a b")
        w.add_document(tag="b")

    calls = []
    original = fields.KEYWORD.sortable_terms
    monkeypatch.setattr(
        fields.KEYWORD,
        "sortable_terms",
        lambda self, *a: calls.append(1) or original(self, *a),
    )

    assert _groups(ix) == {"a": 1, "b": 2}
    assert _groups(ix) == {"a": 1, "b": 2}
    assert len(calls) == 1  # second search read the cache

    with ix.writer() as w:  # a new segment gets its own list
        w.add_document(tag="c")
    assert _groups(ix) == {"a": 1, "b": 2, "c": 1}

    with ix.writer() as w:  # deletions keep the cached list valid
        w.delete_by_term("tag", "a")
    assert _groups(ix) == {"b": 1, "c": 1}
