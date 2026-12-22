# type: ignore
"""Misc regressions also fixed in the whoosh3 fork."""

import io
import pickle

from whoosh import fields, query
from whoosh.collectors import TimeLimitCollector
from whoosh.filedb.filestore import RamStorage
from whoosh.filedb.structfile import StructFile
from whoosh.lang.phonetic import soundex_ar, soundex_en


def test_soundex_helpers_do_not_crash():
    assert soundex_en("") == ""
    soundex_en("123")
    soundex_en("!!")
    soundex_ar("")
    soundex_ar("\u0627")
    soundex_ar("a")


def test_write_tagint_roundtrip():
    for n in (0, 5, 253, 254, 70000, 65535, 65536):
        f = StructFile(io.BytesIO())
        f.write_tagint(n)
        f.seek(0)
        assert f.read_tagint() == n


def test_numeric_setstate_legacy_pickle_without_min_max():
    f = fields.NUMERIC(int, bits=32)
    state = f.__getstate__()
    state.pop("min_value")
    state.pop("max_value")
    g = fields.NUMERIC.__new__(fields.NUMERIC)
    g.__setstate__(state)
    assert g.min_value == f.min_value
    assert g.max_value == f.max_value
    assert pickle.loads(pickle.dumps(f)).max_value == f.max_value


def test_index_reader_doc_count():
    ix = RamStorage().create_index(fields.Schema(a=fields.TEXT))
    with ix.writer() as w:
        w.add_document(a="xx")
        w.add_document(a="yy")
    with ix.writer() as w:
        w.delete_by_term("a", "xx")
    with ix.reader() as r:
        assert r.doc_count() == 1
        assert r.doc_count_all() == 2


def test_multiterm_boost_applied_to_score():
    ix = RamStorage().create_index(fields.Schema(a=fields.TEXT))
    with ix.writer() as w:
        w.add_document(a="alpha beta")
    with ix.searcher() as s:
        s1 = s.search(query.Prefix("a", "alp"))[0].score
        s2 = s.search(query.Prefix("a", "alp", boost=3.0))[0].score
        assert s2 == s1 * 3.0


def test_ram_storage_big_writer_spills_runs():
    schema = fields.Schema(a=fields.TEXT(stored=True))
    ix = RamStorage().create_index(schema)
    with ix.writer(limitmb=1, procs=1) as w:
        for i in range(3000):
            w.add_document(a=f"word{i} common token{i % 7} filler text here")
    with ix.searcher() as s:
        assert s.doc_count() == 3000
        assert len(s.search(query.Term("a", "common"), limit=None)) == 3000


def test_allow_restrict_with_time_limit():
    ix = RamStorage().create_index(fields.Schema(a=fields.TEXT, id=fields.ID(stored=True)))
    with ix.writer() as w:
        for i in range(10):
            w.add_document(a="common", id=str(i))
    with ix.searcher() as s:
        q = query.Term("a", "common")
        allow = query.Or([query.Term("id", "1"), query.Term("id", "2")])
        c = TimeLimitCollector(s.collector(limit=None, filter=allow), 60.0)
        s.search_with_collector(q, c)
        assert sorted(h["id"] for h in c.results()) == ["1", "2"]
        c = TimeLimitCollector(s.collector(limit=None, mask=allow), 60.0)
        s.search_with_collector(q, c)
        assert len(c.results()) == 8
