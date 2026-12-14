"""Tests for ``whoosh.automata.fst``: value types, graph writer/reader, cursors,
combo nodes, fuzzy lookup (``within``) and graph dumping.
"""

from __future__ import annotations

import io
from array import array

import pytest

from whoosh.automata import fst
from whoosh.filedb.filestore import RamStorage

WORDS = ["alfa", "alpha", "alphabet", "brave", "bravo", "charlie", "delta", "echo"]


def build(
    fields: dict[str, list],
    vtype: type | fst.Values | None = None,
    merge=None,
) -> fst.GraphReader:
    """Writes ``fields`` (name -> keys or (key, value) pairs) and reads it back."""
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"), vtype=vtype, merge=merge)
    for name, items in fields.items():
        gw.start_field(name)
        for item in items:
            if isinstance(item, tuple) and len(item) == 2 and not isinstance(item[0], bytes):
                gw.insert(item[0], item[1])
            else:
                gw.insert(item)
        gw.finish_field()
    gw.close()
    return fst.GraphReader(st.open_file("g"), vtype=vtype)


def word_graph(words: list[str] = WORDS) -> fst.GraphReader:
    return build({"f": sorted(words)})


def roundtrip(vtype, value):
    st = RamStorage()
    f = st.create_file("v")
    vtype.write(f, value)
    f.write(b"END")
    f.close()
    r = st.open_file("v")
    got = vtype.read(r)
    assert r.read(3) == b"END"
    r.seek(0)
    vtype.skip(r)
    assert r.read(3) == b"END"
    return got


# helpers


def test_b_u() -> None:
    assert fst.b("abc") == b"abc"
    assert fst.u(b"abc") == "abc"
    assert fst.u("abc") == "abc"


def test_to_labels() -> None:
    assert fst.to_labels(b"ab") == (b"a", b"b")
    assert fst.to_labels("ab") == (b"a", b"b")
    assert fst.to_labels("\u00e9") == ("\u00e9".encode(),)
    assert fst.to_labels([b"a", b"bc"]) == (b"a", b"bc")
    assert fst.to_labels((b"a",)) == (b"a",)
    with pytest.raises(TypeError):
        fst.to_labels([b"a", "b"])
    with pytest.raises(TypeError):
        fst.to_labels(12)


# Values


def test_values_base_not_implemented() -> None:
    v = fst.Values
    for call in (
        lambda: v.is_valid(1),
        lambda: v.common(1, 2),
        lambda: v.add(1, 2),
        lambda: v.subtract(1, 2),
        lambda: v.write(None, 1),
        lambda: v.read(None),
        lambda: v.to_bytes(1),
        lambda: v.merge(1, 2),
        lambda: v.skip(None),
    ):
        with pytest.raises(NotImplementedError):
            call()


def test_int_values() -> None:
    iv = fst.IntValues
    assert iv.is_valid(0)
    assert iv.is_valid(5)
    assert not iv.is_valid(-1)
    assert not iv.is_valid("1")
    assert iv.common(3, 3) == 3
    assert iv.common(3, 7) == 3
    assert iv.common(9, 7) == 7
    assert iv.common(None, 7) is None
    assert iv.common(7, None) is None
    assert iv.add(None, 4) == 4
    assert iv.add(4, None) == 4
    assert iv.add(3, 4) == 7
    assert iv.subtract(None, 3) is None
    assert iv.subtract(7, None) == 7
    assert iv.subtract(7, 3) == 4
    assert iv.to_bytes(1) == b"\x00\x00\x00\x01"
    assert roundtrip(iv, 123456) == 123456


def test_sequence_values() -> None:
    sv = fst.SequenceValues
    assert sv.is_valid([1])
    assert sv.is_valid((1,))
    assert not sv.is_valid(b"x")
    assert sv.common(None, [1]) is None
    assert sv.common([1], None) is None
    assert sv.common([1, 2], [3, 4]) is None
    assert sv.common([1, 2], [1, 2, 3]) == [1, 2]
    assert sv.common([1, 2, 3], [1, 2]) == [1, 2]
    assert sv.common([1, 2, 3], [1, 2, 9]) == [1, 2]
    assert sv.add(None, [1]) == [1]
    assert sv.add([1], None) == [1]
    assert sv.add([1], [2]) == [1, 2]
    assert sv.subtract([1], None) == [1]
    assert sv.subtract(None, [1]) is None
    assert sv.subtract([1, 2], [1, 2]) is None
    assert sv.subtract([1, 2, 3], [1]) == [2, 3]
    with pytest.raises(ValueError, match=r"\(\[1\]"):
        sv.subtract([1], [1, 2])
    with pytest.raises(ValueError, match=r"\(\[1\]"):
        sv.subtract([1], [])
    assert roundtrip(sv, [1, "a", (2, 3)]) == [1, "a", (2, 3)]


def test_bytes_values() -> None:
    bv = fst.BytesValues
    assert bv.is_valid(b"x")
    assert not bv.is_valid("x")
    assert bv.to_bytes(b"xy") == b"xy"
    assert bv.common(b"abc", b"abd") == b"ab"
    assert bv.subtract(b"abc", b"ab") == b"c"
    assert roundtrip(bv, b"hello") == b"hello"
    assert roundtrip(bv, b"") == b""


def test_array_values() -> None:
    av = fst.ArrayValues("i")
    assert av.itemsize == array("i").itemsize
    assert av.is_valid(array("i", [1]))
    assert not av.is_valid(array("l", [1]))
    assert not av.is_valid([1])
    arr = array("i", [1, 2, 300])
    assert av.to_bytes(arr) == arr.tobytes()
    st = RamStorage()
    f = st.create_file("a")
    av.write(f, arr)
    f.write(b"END")
    f.close()
    r = st.open_file("a")
    assert av.read(r) == arr
    r.seek(0)
    r.read(1)  # typecode
    av.skip(r)
    assert r.read(3) == b"END"


def test_int_list_values() -> None:
    lv = fst.IntListValues
    assert lv.is_valid([])
    assert lv.is_valid([4])
    assert lv.is_valid((1, 1, 5))
    assert not lv.is_valid([3, 2])
    assert not lv.is_valid([1, "a"])
    assert not lv.is_valid(7)
    assert lv.to_bytes([1, 2]) == b"[1, 2]"
    assert roundtrip(lv, [1, 5, 5, 100]) == [1, 5, 5, 100]
    assert roundtrip(lv, []) == []


# Graph writer / reader


def test_nodes_and_flatten_single_field() -> None:
    r = word_graph()
    assert r.has_root("f")
    assert not r.has_root("nope")
    assert r.root() == r.root("f") == r.default_root()
    cur = r.cursor()
    assert sorted(cur.flatten_strings()) == sorted(WORDS)


def test_multiple_fields() -> None:
    r = build({"a": ["one", "two"], "b": ["three"], "c": []})
    assert r.roots.keys() == {"a", "b"}  # empty field not stored
    assert r._root is None  # ambiguous default root
    assert list(r.cursor("a").flatten_strings()) == ["one", "two"]
    assert list(r.cursor("b").flatten_strings()) == ["three"]
    with pytest.raises(KeyError):
        r.root("c")


def test_reader_rootname_and_filebase() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    gw.start_field("a")
    gw.insert("x")
    gw.start_field("b")  # implicitly finishes "a"
    gw.insert("y")
    gw.close()  # implicitly finishes "b"
    r = fst.GraphReader(st.open_file("g"), rootname="b")
    assert list(r.cursor().flatten_strings()) == ["y"]
    r.close()


def test_bad_magic() -> None:
    st = RamStorage()
    f = st.create_file("bad")
    f.write(b"NOPE" + b"\x00" * 20)
    f.close()
    with pytest.raises(fst.FileVersionError):
        fst.GraphReader(st.open_file("bad"))


def test_writer_errors() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    with pytest.raises(Exception, match="before starting a field"):
        gw.insert("a")
    with pytest.raises(ValueError, match="Field name"):
        gw.start_field("")
    gw.start_field("f")
    gw.insert("b")
    with pytest.raises(KeyError, match="out of order"):
        gw.insert("a")
    with pytest.raises(KeyError, match="null key"):
        gw.insert("")
    gw.finish_field()
    with pytest.raises(Exception, match="before start_field"):
        gw.finish_field()
    gw2 = fst.GraphWriter(RamStorage().create_file("g2"))
    gw2.start_field("f")
    with pytest.raises(Exception, match="no value type"):
        gw2.insert("c", 5)


def test_writer_value_validation() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"), vtype=fst.IntValues)
    gw.start_field("f")
    with pytest.raises(ValueError, match="not valid"):
        gw.insert("a", -5)


def test_writer_counters_and_fixed_nodes() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    gw.start_field("f")
    for w in WORDS:
        gw.insert(w)
    gw.finish_field()
    assert gw.node_count > 0
    assert gw.arc_count >= len(WORDS)
    assert gw.fixed_count > 0
    gw.close()


def test_duplicate_keys_without_values() -> None:
    r = build({"f": ["a", "a", "b"]})
    assert list(r.cursor().flatten_strings()) == ["a", "b"]


def test_int_values_graph() -> None:
    items = [("alfa", 5), ("alpha", 9), ("alphabet", 20), ("bravo", 1), ("brave", 30), ("zulu", 0)]
    r = build({"f": sorted(items)}, vtype=fst.IntValues)
    got = dict(r.cursor().flatten_v())
    assert got == {w.encode(): v for w, v in items}


def test_int_values_many_random_deterministic() -> None:
    keys = sorted({f"k{i:04d}" for i in range(0, 600, 7)} | {"k0001x", "k0001"})
    items = [(k, (i * 37) % 1000) for i, k in enumerate(keys)]
    r = build({"f": items}, vtype=fst.IntValues)
    got = dict(r.cursor().flatten_v())
    assert got == {k.encode(): v for k, v in items}


def test_bytes_values_graph() -> None:
    items = [("apple", b"red"), ("apply", b"redo"), ("banana", b"yellow")]
    r = build({"f": items}, vtype=fst.BytesValues)
    got = dict(r.cursor().flatten_v())
    assert got[b"banana"] == b"yellow"
    assert set(got) == {b"apple", b"apply", b"banana"}


def test_int_list_values_graph() -> None:
    items = [("a", [1, 2]), ("b", [3]), ("c", [4, 9])]
    r = build({"f": items}, vtype=fst.IntListValues)
    got = dict(r.cursor().flatten_v())
    assert got == {b"a": [1, 2], b"b": [3], b"c": [4, 9]}


def test_merge_duplicate_values() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(
        st.create_file("g"), vtype=fst.IntValues, merge=lambda a, b: (a or 0) + (b or 0)
    )
    gw.start_field("f")
    gw.insert("a", 1)
    gw.insert("b", 7)
    gw.insert("b", 2)
    gw.finish_field()
    gw.close()
    r = fst.GraphReader(st.open_file("g"), vtype=fst.IntValues)
    got = dict(r.cursor().flatten_v())
    assert set(got) == {b"a", b"b"}
    assert got[b"a"] == 1


def test_multibyte_labels_and_bytes_key() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    gw.start_field("f")
    gw.insert([b"ab", b"c"])
    gw.insert([b"ab", b"d"])
    gw.insert([b"b"])
    gw.finish_field()
    gw.close()
    r = fst.GraphReader(st.open_file("g"))
    cur = r.cursor()
    assert cur.label() == b"ab"
    assert sorted(cur.flatten()) == [b"abc", b"abd", b"b"]
    arc = r.find_path([b"ab", b"d"])
    assert arc is not None
    assert arc.accept


def test_bytes_and_unicode_keys() -> None:
    r = build({"f": sorted([b"abc", b"abd"])})
    assert sorted(r.cursor().flatten()) == [b"abc", b"abd"]
    words = sorted(["caf\u00e9", "cafe", "\u00fcber"])
    r = build({"f": words})
    assert sorted(r.cursor().flatten_strings()) == sorted(words)


# Low-level reader


def test_reader_arcs() -> None:
    r = word_graph()
    root = r.root()
    arcs = r.list_arcs(root)
    assert [a.label for a in arcs] == [b"a", b"b", b"c", b"d", b"e"]
    assert arcs[-1].lastarc
    d = r.arc_dict(root)
    assert set(d) == {b"a", b"b", b"c", b"d", b"e"}
    assert r.arc_at(root).label == b"a"
    # find_arc: binary search path (>2 fixed-size arcs) and misses
    assert r.find_arc(root, b"d").label == b"d"
    assert r.find_arc(root, b"a").label == b"a"
    assert r.find_arc(root, b"e").label == b"e"
    assert r.find_arc(root, b"zz") is None
    assert r.find_arc(root, b"cc") is None


def test_find_arc_linear_paths() -> None:
    # Variable-size arcs (mixed label sizes) force the linear search.
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    gw.start_field("f")
    gw.insert([b"a"])
    gw.insert([b"bcd"])
    gw.insert([b"e"])
    gw.finish_field()
    gw.close()
    r = fst.GraphReader(st.open_file("g"))
    root = r.root()
    assert r.find_arc(root, b"bcd").label == b"bcd"
    assert r.find_arc(root, b"c") is None
    # Two fixed-size arcs: not binary searched
    r2 = build({"f": ["a", "b"]})
    assert r2.find_arc(r2.root(), b"b").label == b"b"
    assert r2.find_arc(r2.root(), b"c") is None


def test_base_graph_reader() -> None:
    base = fst.BaseGraphReader()
    with pytest.raises(NotImplementedError):
        base.has_root("x")
    with pytest.raises(NotImplementedError):
        base.root()
    with pytest.raises(NotImplementedError):
        base.arc_at(0, None)
    with pytest.raises(NotImplementedError):
        base.iter_arcs(0)


def test_base_find_arc_and_find_path() -> None:
    r = word_graph()
    root = r.root()
    # Use the generic linear implementation explicitly
    arc = fst.BaseGraphReader.find_arc(r, root, b"c")
    assert arc.label == b"c"
    assert fst.BaseGraphReader.find_arc(r, root, b"cz") is None

    arc = r.find_path("alpha")
    assert arc is not None
    assert arc.accept
    arc = r.find_path("alp")
    assert arc is not None
    assert not arc.accept
    assert r.find_path("alx") is None
    assert r.find_path("alphabetz") is None
    # explicit start arc
    start = r.find_path("al")
    sub = r.find_path("pha", arc=start)
    assert sub is not None
    assert sub.accept
    sub = r.find_path("pha", arc=r.find_path("al"), address=None)
    assert sub is not None
    assert r.find_path("x", address=r.root()) is None


# Cursor


def test_cursor_basic_navigation() -> None:
    r = word_graph()
    cur = r.cursor()
    assert cur.is_active()
    assert cur.label() == b"a"
    assert not cur.at_last_arc()
    assert not cur.accept()
    assert not cur.stopped()
    assert cur.next_arc().label == b"b"
    assert cur.prefix_bytes() == b"b"
    assert cur.prefix_string() == "b"
    cur.follow()
    assert cur.prefix_bytes() == b"b" + cur.label()
    assert list(cur.prefix()) == [b"b", cur.label()]


def test_cursor_find_path_and_flatten_from_prefix() -> None:
    r = word_graph()
    cur = r.cursor()
    assert cur.find_path("alp")
    assert cur.prefix_string() == "alp"
    assert not cur.accept()
    cur.follow()
    # flatten() continues past the subtree, through the following root arcs
    flat = list(cur.flatten_strings())
    assert flat[:2] == ["alpha", "alphabet"]
    assert flat[2:] == ["brave", "bravo", "charlie", "delta", "echo"]

    cur = r.cursor()
    assert not cur.find_path("axe")
    cur = r.cursor()
    assert not cur.find_path("echoes")  # ends at stop arc before path end


def test_cursor_find_path_accept_exact() -> None:
    r = word_graph()
    cur = r.cursor()
    assert cur.find_path("echo")
    assert cur.accept()
    assert cur.stopped()
    assert cur.prefix_string() == "echo"


def test_cursor_switch_to() -> None:
    r = word_graph()
    cur = r.cursor()
    assert cur.switch_to(b"a")  # already there
    assert cur.switch_to(b"c")
    assert cur.label() == b"c"
    assert not cur.switch_to(b"zz")


def test_base_cursor_switch_to_generic() -> None:
    r = word_graph()
    cur = r.cursor()
    assert fst.BaseCursor.switch_to(cur, b"c")
    assert cur.label() == b"c"
    cur = r.cursor()
    assert not fst.BaseCursor.switch_to(cur, b"cc")  # overshoots
    cur = r.cursor()
    assert not fst.BaseCursor.switch_to(cur, b"zz")  # hits last arc


def test_cursor_skip_to() -> None:
    r = word_graph()
    cur = r.cursor()
    cur.skip_to("bra")
    # rests on the key's last arc
    assert cur.prefix_string() == "bra"
    cur.skip_to("charl")
    assert cur.prefix_string().startswith("charl")


def test_cursor_skip_to_between_keys() -> None:
    r = word_graph()
    cur = r.cursor()
    cur.skip_to("bz")  # no 'bz': the cursor runs off the end of the 'b' siblings
    assert not cur.is_active()


def test_cursor_skip_to_before_current_raises() -> None:
    r = word_graph()
    cur = r.cursor()
    cur.skip_to("dz")
    with pytest.raises(fst.InactiveCursor):
        cur.skip_to("alfa")  # key sorts before the current position


def test_base_cursor_skip_to_generic() -> None:
    r = word_graph(["a", "c", "e"])
    cur = r.cursor()
    assert fst.BaseCursor.skip_to(cur, (b"a",))
    assert cur.prefix_bytes() == b"a"


def test_base_cursor_skip_to_bytes_keys() -> None:
    r = word_graph(["a", "c", "e"])
    # exact match
    cur = r.cursor()
    assert fst.BaseCursor.skip_to(cur, b"c")
    assert cur.prefix_bytes() == b"c"
    # between keys: positioned on the next greater key
    cur = r.cursor()
    assert fst.BaseCursor.skip_to(cur, b"b")
    assert cur.prefix_bytes() == b"c"
    # before the first key
    cur = r.cursor()
    assert fst.BaseCursor.skip_to(cur, b"")
    assert cur.prefix_bytes() == b"a"
    # past the last key
    cur = r.cursor()
    assert not fst.BaseCursor.skip_to(cur, b"z")
    assert not cur.is_active()


def test_base_cursor_skip_to_nested_keys() -> None:
    r = word_graph(["ab", "abc", "b"])
    cur = r.cursor()
    assert fst.BaseCursor.skip_to(cur, b"abb")
    assert cur.prefix_bytes() == b"abc"


def test_cursor_peek_key() -> None:
    r = word_graph()
    cur = r.cursor()
    assert cur.peek_key_bytes() == b"alfa"
    assert cur.peek_key_string() == "alfa"
    cur.find_path("br")
    assert cur.peek_key_string() == "brave"
    # Generic implementation
    cur = r.cursor()
    assert emptybytes_join(fst.BaseCursor.peek_key(cur)) == b"alfa"


def emptybytes_join(parts) -> bytes:
    return b"".join(parts)


def test_cursor_copy_and_reset() -> None:
    r = word_graph()
    cur = r.cursor()
    cur.find_path("br")
    c2 = cur.copy()
    assert c2.prefix_bytes() == cur.prefix_bytes()
    c2.follow()
    assert c2.prefix_bytes() != cur.prefix_bytes()
    c2.reset()
    assert c2.prefix_bytes() == b"a"
    assert c2.stack
    assert cur.stack


def test_cursor_exhaustion_and_inactive() -> None:
    r = word_graph(["a", "b"])
    cur = r.cursor()
    assert list(cur.flatten()) == [b"a", b"b"]
    assert not cur.is_active()
    for call in (
        cur.stopped,
        cur.accept,
        cur.at_last_arc,
        cur.label,
        cur.prefix,
        cur.next_arc,
        cur.follow,
        lambda: cur.switch_to(b"a"),
        lambda: cur.skip_to("a"),
        cur.value,
        lambda: list(cur.peek_key()),
        lambda: cur._pop_to_prefix((b"a",)),
    ):
        with pytest.raises(fst.InactiveCursor):
            call()
    with pytest.raises(fst.InactiveCursor):
        next(cur.flatten())


def test_cursor_follow_stop_arc() -> None:
    r = word_graph(["ab"])
    cur = r.cursor()
    cur.follow()
    assert cur.stopped()
    with pytest.raises(Exception, match="stop arc"):
        cur.follow()


def test_cursor_value_without_vtype() -> None:
    r = word_graph()
    with pytest.raises(Exception, match="No value type"):
        r.cursor().value()


def test_cursor_values_at_positions() -> None:
    items = sorted([("ab", 3), ("abc", 10), ("b", 4)])
    r = build({"f": items}, vtype=fst.IntValues)
    cur = r.cursor()
    assert cur.find_path("ab")
    assert cur.accept()
    assert cur.value() == 3
    cur2 = r.cursor()
    cur2.find_path("abc")
    assert cur2.value() == 10


def test_flatten_v_values_follow_next_arc() -> None:
    items = [("aa", 2), ("ab", 5), ("ba", 1)]
    r = build({"f": items}, vtype=fst.IntValues)
    assert list(r.cursor().flatten_v()) == [(b"aa", 2), (b"ab", 5), (b"ba", 1)]


def test_cursor_flatten_stack_arg() -> None:
    r = word_graph(["a"])
    cur = r.cursor()
    c2 = fst.Cursor(r, r.root(), stack=cur.stack)
    assert c2.stack is cur.stack


# Node wrappers


def test_node_basics() -> None:
    r = word_graph(["ab", "ac", "b"])
    root = fst.Node(r, r.root())
    assert not root.accept
    assert sorted(root) == [b"a", b"b"]
    assert b"a" in root
    assert b"z" not in root
    assert set(root.keys()) == {b"a", b"b"}
    assert set(root.all_edges()) == {b"a", b"b"}
    assert sorted(root.flatten()) == [b"ab", b"ac", b"b"]
    assert sorted(root.flatten_strings()) == ["ab", "ac", "b"]
    assert root.edge(b"b").accept
    # Stop node: no edges
    empty = fst.Node(r, None)
    assert list(empty) == []
    assert list(empty.flatten()) == []


def two_graph_nodes():
    g1 = word_graph(["ab", "abc", "b"])
    g2 = word_graph(["ab", "ad", "c"])
    return fst.Node(g1, g1.root()), fst.Node(g2, g2.root())


def test_union_node() -> None:
    n1, n2 = two_graph_nodes()
    u = fst.UnionNode(n1, n2)
    assert "UnionNode" in repr(u)
    assert set(u) == {b"a", b"b", b"c"}
    assert b"a" in u
    assert b"z" not in u
    assert not u.accept
    assert sorted(_flatten(u)) == [b"ab", b"abc", b"ad", b"b", b"c"]


def test_intersection_node() -> None:
    n1, n2 = two_graph_nodes()
    i = fst.IntersectionNode(n1, n2)
    assert set(i) == {b"a", b"b", b"c"}  # ComboNode iterates the union of keys
    assert sorted(_flatten(i)) == [b"ab"]
    assert i.edge(b"b") is None
    assert i.edge(b"a").edge(b"b").accept


def _flatten(node, sofar: bytes = b""):
    if node.accept:
        yield sofar
    for key in sorted(node):
        child = node.edge(key)
        if child is not None:
            yield from _flatten(child, sofar + key)


# within


def brute_within(words: list[str], text: str, k: int) -> set[str]:
    """Damerau-Levenshtein (optimal string alignment) reference."""

    def dist(a: str, b: str) -> int:
        d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
        for i in range(len(a) + 1):
            d[i][0] = i
        for j in range(len(b) + 1):
            d[0][j] = j
        for i in range(1, len(a) + 1):
            for j in range(1, len(b) + 1):
                cost = a[i - 1] != b[j - 1]
                d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
                if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                    d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
        return d[-1][-1]

    return {w for w in words if dist(w, text) <= k}


def test_within_exact_and_fuzzy() -> None:
    r = word_graph()
    assert set(fst.within(r, "bravo", k=0)) == {"bravo"}
    assert set(fst.within(r, "bravx", k=1)) == {"bravo", "brave"}
    assert set(fst.within(r, "alfa", k=1)) == {"alfa"}
    assert set(fst.within(r, "alhpa", k=1)) == {"alpha"}  # transposition
    assert set(fst.within(r, "alpa", k=1)) == {"alfa", "alpha"}
    assert set(fst.within(r, "zzzz", k=1)) == set()


@pytest.mark.parametrize("text", ["alpha", "bravo", "charli", "dleta", "ecko", "alphabets", "x"])
@pytest.mark.parametrize("k", [0, 1, 2])
def test_within_matches_reference(text: str, k: int) -> None:
    r = word_graph()
    assert set(fst.within(r, text, k=k)) == brute_within(WORDS, text, k)


def test_within_prefix() -> None:
    r = word_graph()
    assert set(fst.within(r, "alpbet", k=1, prefix=3)) == set()
    assert set(fst.within(r, "alphabex", k=1, prefix=3)) == {"alphabet"}
    assert set(fst.within(r, "xyz", k=2, prefix=2)) == set()
    # prefix that is itself an accepted word
    assert "alfa" in set(fst.within(r, "alfa", k=1, prefix=4))


def test_within_explicit_address() -> None:
    r = word_graph()
    assert set(fst.within(r, "bravo", k=0, address=r.root())) == {"bravo"}


# dump_graph


def test_dump_graph() -> None:
    r = word_graph(["ab", "ac"])
    out = io.StringIO()
    fst.dump_graph(r, out=out)
    text = out.getvalue()
    assert "b'a'" in text
    assert "b'b'" in text
    assert "b'c'" in text
    assert text.splitlines()[0].startswith(f"{r.root():06d}")


def test_dump_graph_default_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    r = word_graph(["ab"])
    fst.dump_graph(r)
    assert "b'a'" in capsys.readouterr().out


# Arc / UncompiledNode


def test_arc_eq_copy_repr() -> None:
    a = fst.Arc(b"a", 5, value=3, accept=True, lastarc=1, endpos=9)
    c = a.copy()
    assert a == c
    assert c is not a
    assert a != fst.Arc(b"b", 5, value=3, accept=True, lastarc=1)
    assert a != "x"
    assert "'a'" in repr(a)
    assert "." in repr(a)
    assert "3" in repr(a)
    assert "." not in repr(fst.Arc(b"a", 1))


def test_uncompiled_node() -> None:
    gw = fst.GraphWriter(RamStorage().create_file("g"), vtype=fst.IntValues)
    n = fst.UncompiledNode(gw)
    n.add_arc(b"a", None)
    assert "a" in repr(n)
    assert n.edges() is n.arcs
    assert n.last_value(b"a") is None
    n.set_last_value(b"a", 5)
    assert n.last_value(b"a") == 5
    d1 = n.digest()
    assert n.digest() is d1  # cached
    n.accept = True
    n.value = 1
    n.prepend_value(2)
    assert n.arcs[0].value == 7
    assert n.value == 3
    n.replace_last(b"a", 12, True, 4)
    assert n.arcs[0].target == 12
    assert n.arcs[0].acceptval == 4
    with pytest.raises(AssertionError):
        n.delete_last(b"a", 99)
    n2 = fst.UncompiledNode(gw)
    n2.add_arc(b"z", 3)
    n2.delete_last(b"z", 3)
    assert n2.arcs == []
    n.clear()
    assert n.arcs == []
    assert not n.accept


def test_digest_covers_target_value_accept() -> None:
    gw = fst.GraphWriter(RamStorage().create_file("g"), vtype=fst.IntValues)
    n = fst.UncompiledNode(gw)
    n.add_arc(b"a", None)
    n.replace_last(b"a", 10, True)
    n.set_last_value(b"a", 3)
    assert len(n.digest()) == 20


def test_write_node_stop_not_accepted() -> None:
    gw = fst.GraphWriter(RamStorage().create_file("g"))
    n = fst.UncompiledNode(gw)
    with pytest.raises(Exception) as ei:  # noqa: PT011
        gw._write_node(n)
    assert type(ei.value) is Exception
    n.accept = True
    assert gw._write_node(n) is None


# --- Regressions for bugs found while writing these tests ---


def _graph_of(words: list[str]) -> fst.GraphReader:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))
    gw.start_field("x")
    for w in words:
        gw.insert(w)
    gw.finish_field()
    gw.close()
    return fst.GraphReader(st.open_file("g"))


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("alfa", "alfa"),
        ("alfz", "alfz"),
        ("alfb", "alfz"),
        ("al", "al"),
        ("bet", "bet"),
    ],
)
def test_cursor_skip_to_key_longer_than_stack(key: str, expected: str) -> None:
    r = _graph_of(["al", "alfa", "alfz", "beta", "bz"])
    c = r.cursor()
    c.skip_to(key)
    assert c.prefix_string() == expected


def test_cursor_skip_to_past_the_end_deactivates() -> None:
    c = _graph_of(["al", "beta"]).cursor()
    c.skip_to("c")
    assert not c.is_active()


def test_accept_value_not_inherited_by_next_arc() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(
        st.create_file("h"), vtype=fst.IntValues, merge=lambda a, b: (a or 0) + (b or 0)
    )
    gw.start_field("x")
    for k, v in [("a", 1), ("a", 2), ("b", 7)]:
        gw.insert(k, v)
    gw.finish_field()
    gw.close()
    r = fst.GraphReader(st.open_file("h"), vtype=fst.IntValues)
    assert dict(r.cursor().flatten_v())[b"b"] == 7


def test_graph_writer_close_without_field() -> None:
    st = RamStorage()
    fst.GraphWriter(st.create_file("k")).close()
    r = fst.GraphReader(st.open_file("k"))
    assert not r.has_root("x")


def test_add_spelling_on_w3_index_sets_schema_flag() -> None:
    from whoosh import fields
    from whoosh.writing.writer import add_spelling

    ix = RamStorage().create_index(fields.Schema(t=fields.TEXT))
    with ix.writer() as w:
        w.add_document(t="hello world")
    add_spelling(ix, ["t"])
    assert ix.schema["t"].spelling
    with ix.searcher() as s:
        assert "hello" in s.suggest("t", "helo")


def test_failed_insert_leaves_writer_usable() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"))  # no vtype
    gw.start_field("f")
    gw.insert("abc")
    with pytest.raises(Exception, match="no value type"):
        gw.insert("abd", 5)
    gw.insert("abe")
    gw.finish_field()  # used to raise AssertionError
    gw.close()
    r = fst.GraphReader(st.open_file("g"))
    assert list(r.cursor().flatten()) == [b"abc", b"abe"]


def test_failed_insert_invalid_value_leaves_writer_usable() -> None:
    st = RamStorage()
    gw = fst.GraphWriter(st.create_file("g"), vtype=fst.IntValues)
    gw.start_field("f")
    gw.insert("abc", 1)
    with pytest.raises(ValueError, match="not valid"):
        gw.insert("abd", -1)
    gw.insert("abe", 2)
    gw.finish_field()
    gw.close()
    r = fst.GraphReader(st.open_file("g"), vtype=fst.IntValues)
    assert dict(r.cursor().flatten_v()) == {b"abc": 1, b"abe": 2}


def test_int_list_values_empty_list_roundtrip() -> None:
    items = [("a", []), ("ab", []), ("b", [1, 2]), ("c", [])]
    r = build({"f": items}, vtype=fst.IntListValues)
    got = dict(r.cursor().flatten_v())
    assert got == {b"a": [], b"ab": [], b"b": [1, 2], b"c": []}


def test_cursor_skip_to_returns_bool():
    st = RamStorage()
    f = st.create_file("test")
    gw = fst.GraphWriter(f)
    gw.start_field("f")
    for key in (b"alfa", b"bravo", b"charlie"):
        gw.insert(key)
    gw.finish_field()
    gw.close()
    gr = fst.GraphReader(st.open_file("test"))
    cur = gr.cursor("f")
    assert cur.skip_to(b"b") is True
    assert cur.peek_key_bytes() == b"bravo"
    assert cur.skip_to(b"zulu") is False
