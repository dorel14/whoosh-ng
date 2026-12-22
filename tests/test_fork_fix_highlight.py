# type: ignore
"""Highlighting regressions also fixed in the whoosh3 fork."""

from whoosh import fields, highlight, qparser
from whoosh.filedb.filestore import RamStorage


def _ix(text, **kw):
    schema = fields.Schema(text=fields.TEXT(stored=True, **kw))
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(text=text)
    return ix


def test_pinpoint_multiterm_retokenize():
    ix = _ix("The quick brown fox jumps over the lazy dog")
    with ix.searcher() as s:
        qp = qparser.QueryParser("text", ix.schema)
        r = s.search(qp.parse("brown fox"), terms=True)
        hi = highlight.Highlighter(
            fragmenter=highlight.PinpointFragmenter(),
            formatter=highlight.UppercaseFormatter(),
        )
        assert not hi.can_load_chars(r, "text")
        out = hi.highlight_hit(r[0], "text", top=1)
        assert "BROWN" in out
        assert "FOX" in out
        assert "DOG" not in out


def test_strict_phrase_mixed_case():
    ix = _ix(
        "we are looking for a Java Developer in CA area. Java developer should "
        "have a strong knowledge in java programming. He must be a GUI developer"
    )
    q = qparser.QueryParser("text", ix.schema).parse('"java developer"')
    with ix.searcher() as s:
        hit = s.search(q, terms=True)[0]
        hl = highlight.Highlighter(fragmenter=highlight.WholeFragmenter())
        strict = hl.highlight_hit(hit, "text", strict_phrase=True)
        assert strict.count('class="match') == 4
