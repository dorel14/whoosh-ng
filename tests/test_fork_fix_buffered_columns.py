"""Regression test: BufferedWriter must keep sortable-column values (whoosh3 fork bug)."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh.writing import BufferedWriter


def test_buffered_writer_sortable_column_values():
    schema = fields.Schema(id=fields.ID(stored=True), n=fields.NUMERIC(sortable=True, stored=True))
    ix = RamStorage().create_index(schema)
    w = BufferedWriter(ix, period=1000, limit=1000)
    for i in range(10):
        w.add_document(id=str(i), n=100 - i)
    w.commit()
    with ix.searcher() as s:
        res = s.search(query.Every(), sortedby="n", limit=None)
        assert [h["id"] for h in res] == [str(i) for i in range(9, -1, -1)]
