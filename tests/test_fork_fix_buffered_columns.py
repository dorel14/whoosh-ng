"""Regression test: BufferedWriter must keep sortable-column values (whoosh3 fork bug)."""

from whoosh import fields, query
from whoosh.filedb.filestore import RamStorage
from whoosh.writing import BufferedWriter


def test_buffered_writer_sortable_column_values():
    schema = fields.Schema(id=fields.ID(stored=True), n=fields.NUMERIC(sortable=True, stored=True))
    ix = RamStorage().create_index(schema)
    # period=None: no timer thread, which would keep the process alive.
    w = BufferedWriter(ix, period=None, limit=1000)
    try:
        for i in range(10):
            w.add_document(id=str(i), n=100 - i)
        w.commit()
        with ix.searcher() as s:
            res = s.search(query.Every(), sortedby="n", limit=None)
            assert [h["id"] for h in res] == [str(i) for i in range(9, -1, -1)]
    finally:
        w.close()
