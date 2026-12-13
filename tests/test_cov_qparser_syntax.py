"""Coverage tests for the syntax tree nodes in ``whoosh.qparser.syntax``."""

from __future__ import annotations

import pytest

from whoosh import fields, query
from whoosh.qparser import QueryParser, syntax
from whoosh.qparser.syntax import (
    AndGroup,
    AndMaybeGroup,
    AndNotGroup,
    DisMaxGroup,
    ErrorNode,
    FieldnameNode,
    GroupNode,
    InfixOperator,
    MarkerNode,
    NotGroup,
    OrderedGroup,
    OrGroup,
    PostfixOperator,
    PrefixOperator,
    RangeNode,
    RequireGroup,
    SyntaxNode,
    TextNode,
    Whitespace,
    WordNode,
    to_word,
)


def _parser(**kw):
    schema = fields.Schema(
        a=fields.TEXT, n=fields.NUMERIC, d=fields.DATETIME, k=fields.KEYWORD, s=fields.ID
    )
    return QueryParser("a", schema, **kw)


def _w(text: str) -> WordNode:
    return WordNode(text).set_range(0, len(text))


def _r(*args):
    return RangeNode(*args).set_range(0, 1)


def test_base_node() -> None:
    n = SyntaxNode()
    assert "SyntaxNode" in repr(n)
    assert n.apply(len) is n
    assert n.accept(lambda x: x) is n
    with pytest.raises(NotImplementedError):
        n.query(None)
    assert not n.is_ws()
    assert not n.is_text()
    assert n.set_fieldname("f") is None
    assert n.set_boost(2.0) is None
    assert n.set_range(1, 4) is n
    assert (n.startchar, n.endchar) == (1, 4)
    assert n.parent() is None
    assert n.next_sibling() is None
    assert n.prev_sibling() is None


def test_text_node_fieldname_boost_repr() -> None:
    w = _w("hi")
    assert w.is_text()
    assert repr(w) == "<None:'hi'>"
    w.set_boost(2.0)
    assert w.set_fieldname("f") is w
    assert w.set_fieldname("g") is w
    assert w.fieldname == "f"
    w.set_fieldname("g", override=True)
    assert w.fieldname == "g"
    assert "'g':" in repr(w)
    assert "^2.0" in repr(w)
    assert TextNode("x").r().startswith("TextNode")


def test_markers_and_fieldname_node() -> None:
    assert MarkerNode().r() == "MarkerNode"
    ws = Whitespace()
    assert ws.is_ws()
    assert ws.r() == " "
    f = FieldnameNode("title", "title:")
    assert repr(f) == "<'title':>"


def test_group_list_api() -> None:
    a, b, c = _w("a"), _w("b"), _w("c")
    g = AndGroup([a, b])
    assert "AndGroup" in g.r()
    assert AndGroup().startchar is None
    assert AndGroup().endchar is None
    assert len(g) == 2
    assert bool(g)
    assert list(g) == [a, b]
    assert not AndGroup()
    g.append(c)
    assert g[2] is c
    g[2] = a
    assert g.index(a) == 0
    del g[2]
    g.extend([c])
    g.insert(0, c)
    assert g.pop() is c
    g.reverse()
    assert g[0] is b or g[0] is c
    a.set_range(1, 2)
    b.set_range(3, 4)
    g2 = AndGroup([a, b])
    assert (g2.startchar, g2.endchar) == (1, 4)
    g2.set_range(0, 9)
    assert (a.startchar, b.endchar) == (0, 9)


def test_group_fieldname_and_copy() -> None:
    g = OrGroup([_w("a"), _w("b")], boost=2.0)
    g.set_fieldname("f")
    assert all(n.fieldname == "f" for n in g)
    c = g.empty_copy()
    assert len(c) == 0
    assert c.boost == 2.0


def test_group_navigation() -> None:
    a, b, c = _w("a"), _w("b"), _w("c")
    g = AndGroup([a, b, c])
    g.bake(AndGroup([g]))
    assert b.parent() is g
    assert b.prev_sibling() is a
    assert a.prev_sibling() is None
    assert a.next_sibling() is b
    assert b.next_sibling() is c
    assert c.next_sibling() is None
    assert g.node_before(_w("zz")) is None
    assert g.node_after(_w("zz")) is None


def test_group_apply_and_accept() -> None:
    a, b = _w("a"), _w("b")
    g = AndGroup([a, b], boost=3.0)
    seen = []
    out = g.accept(lambda n: seen.append(n) or n)
    assert isinstance(out, AndGroup)
    assert out.boost == 3.0
    assert [n.text for n in out] == ["a", "b"]
    assert len(seen) == 3


def test_group_queries() -> None:
    p = _parser()
    assert AndGroup([_w("xx"), _w("yy")]).query(p) == query.And(
        [query.Term("a", "xx"), query.Term("a", "yy")]
    )
    assert isinstance(OrGroup([_w("xx"), _w("yy")]).query(p), query.Or)
    assert isinstance(DisMaxGroup([_w("xx"), _w("yy")]).query(p), query.DisjunctionMax)
    assert isinstance(OrderedGroup([_w("xx"), _w("yy")]).query(p), query.Ordered)
    assert isinstance(OrGroup.factory(0.5)([_w("xx")]).query(p), query.Or)
    scaled = OrGroup.factory(0.5)([_w("xx")], scale=9)
    assert scaled.kwargs["scale"] == 0.5


def test_binary_groups() -> None:
    p = _parser()
    x, y = _w("xx"), _w("yy")
    assert isinstance(AndNotGroup([x, y]).query(p), query.AndNot)
    assert isinstance(AndMaybeGroup([x, y]).query(p), query.AndMaybe)
    assert isinstance(RequireGroup([x, y]).query(p), query.Require)
    # A stopword-like empty node yields None; the other side survives
    none_node = _w("")
    assert AndNotGroup([none_node, y]).query(p) == query.Term("a", "yy")
    assert AndNotGroup([x, none_node]).query(p) == query.Term("a", "xx")


def test_wrapper_and_not() -> None:
    p = _parser()
    q = NotGroup([_w("xx")]).query(p)
    assert isinstance(q, query.Not)
    assert NotGroup([_w("")]).query(p) is None


def test_error_node() -> None:
    p = _parser()
    w = _w("xx")
    w.set_range(2, 4)
    e = ErrorNode("bad", w)
    assert "ERR" in e.r()
    assert (e.startchar, e.endchar) == (2, 4)
    assert e.query(p) is not None
    assert ErrorNode("bad").query(p) is not None


def test_range_node_variants() -> None:
    p = _parser()
    r = _r("a", "m", False, True)
    assert r.r() == "['a' 'm'}"
    assert _r("a", "m", True, False).r() == "{'a' 'm']"
    q = r.query(p)
    assert isinstance(q, query.TermRange)
    assert q.fieldname == "a"
    r2 = RangeNode("1", "5", False, False).set_range(0, 1)
    r2.set_fieldname("n")
    assert isinstance(r2.query(p), query.NumericRange)
    r3 = _r("1", "5", False, False)
    r3.set_fieldname("s")
    assert isinstance(r3.query(p), query.TermRange)
    bad = _r("abc", "def", False, False)
    bad.set_fieldname("n")
    out = bad.query(p)
    assert out is not None
    unknown = _r("a", "b", False, False)
    unknown.set_fieldname("zzz")
    assert unknown.query(p).fieldname == "zzz"
    schemaless = QueryParser("a", None)
    assert _r("a", "b", False, False).query(schemaless).fieldname == "a"
    r4 = _r("", "", False, False)
    r4.set_fieldname("s")
    assert isinstance(r4.query(p), query.TermRange)


def test_operators_replace_self() -> None:
    a, b, c = _w("a"), _w("b"), _w("c")
    op = PrefixOperator("not", NotGroup)
    assert op.r() == "OP 'not'"
    with pytest.raises(NotImplementedError):
        syntax.Operator("x", AndGroup).replace_self(None, AndGroup(), 0)

    g = AndGroup([op, a, b])
    assert op.replace_self(None, g, 0) == 0
    assert isinstance(g[0], NotGroup)
    assert len(g) == 2
    g = AndGroup([a, op])
    op.replace_self(None, g, 1)
    assert len(g) == 1

    post = PostfixOperator("!", NotGroup)
    g = AndGroup([a, post, b])
    post.replace_self(None, g, 1)
    assert isinstance(g[0], NotGroup)
    g = AndGroup([post, a])
    post.replace_self(None, g, 0)
    assert len(g) == 1


def test_infix_operator_variants() -> None:
    a, b, c = _w("a"), _w("b"), _w("c")
    # Plain merge-left
    op = InfixOperator("and", AndGroup)
    g = AndGroup([a, op, b])
    assert op.replace_self(None, g, 1) == 1
    assert isinstance(g[0], AndGroup)
    assert len(g) == 1
    # Left-associative merge into an existing group
    op2 = InfixOperator("and", AndGroup)
    left = AndGroup([a, b])
    g = AndGroup([left, op2, c])
    op2.replace_self(None, g, 1)
    assert len(g) == 1
    assert len(g[0]) == 3
    assert g[0] is left
    # Right-associative merge
    op3 = InfixOperator("and", AndGroup, leftassoc=False)
    right = AndGroup([b, c])
    g = AndGroup([a, op3, right])
    assert op3.replace_self(None, g, 1) == 0
    assert len(g) == 1
    assert g[0] is right
    assert right[0] is a
    # Right-assoc without a group to merge into
    op4 = InfixOperator("and", AndGroup, leftassoc=False)
    g = AndGroup([a, op4, b])
    op4.replace_self(None, g, 1)
    assert isinstance(g[0], AndGroup)
    # Operator at the edge is just dropped
    op5 = InfixOperator("and", AndGroup)
    g = AndGroup([op5, a])
    assert op5.replace_self(None, g, 0) == 0
    assert len(g) == 1
    # Non merging type
    op6 = InfixOperator("andnot", AndNotGroup)
    g = AndGroup([a, op6, b])
    op6.replace_self(None, g, 1)
    assert isinstance(g[0], AndNotGroup)


def test_to_word() -> None:
    f = FieldnameNode("f", "orig")
    f.startchar, f.endchar = 3, 7
    w = to_word(f)
    assert isinstance(w, WordNode)
    assert (w.text, w.startchar, w.endchar) == ("orig", 3, 7)


def test_end_to_end_parser_uses_nodes() -> None:
    p = _parser()
    assert p.parse("a:foo AND bar").__class__ is query.And
    assert isinstance(p.parse("foo ANDNOT bar"), query.AndNot)
    assert isinstance(p.parse("[a TO c]"), query.TermRange)
    assert isinstance(p.parse("foo OR bar OR baz"), query.Or)
