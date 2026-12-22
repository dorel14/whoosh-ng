"""Regression test: NestedParent must not drop results after an orphan child."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage


def test_nested_parent_skips_orphan_child():
    schema = fields.Schema(kind=fields.ID, name=fields.KEYWORD(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(kind="method", name="add")  # orphan: no parent before it
        with w.group():
            w.add_document(kind="class", name="Accumulator")
            w.add_document(kind="method", name="add")
        with w.group():
            w.add_document(kind="class", name="Calculator")
            w.add_document(kind="method", name="add")
    with ix.searcher() as s:
        q = query.NestedParent(query.Term("kind", "class"), query.Term("name", "add"))
        assert sorted(h["name"] for h in s.search(q, limit=None)) == ["Accumulator", "Calculator"]
