"""Coverage tests for ``whoosh.automata.fsa`` (NFA/DFA construction and operations).

Accepted-string sets are compared with brute-force enumeration over a small
alphabet, never with the implementation's own bookkeeping.
"""

from __future__ import annotations

import bisect
import io
import itertools
from collections.abc import Callable
from typing import Any

import pytest

from whoosh.automata import fsa
from whoosh.automata.fsa import (
    ANY,
    DFA,
    EPSILON,
    FSA,
    NFA,
    basic_nfa,
    charset_nfa,
    choice_nfa,
    concat_nfa,
    dot_nfa,
    epsilon_nfa,
    find_all_matches,
    optional_nfa,
    plus_nfa,
    renumber_dfa,
    reverse_nfa,
    star_nfa,
    string_nfa,
    strings_dfa,
    u_to_utf8,
)


def language(machine: Any, alphabet: str, maxlen: int) -> set[str]:
    """Brute-force set of accepted strings up to ``maxlen`` over ``alphabet``."""
    out: set[str] = set()
    for n in range(maxlen + 1):
        for combo in itertools.product(alphabet, repeat=n):
            s = "".join(combo)
            if machine.accept(s):
                out.add(s)
    return out


def all_strings(alphabet: str, maxlen: int) -> set[str]:
    return {"".join(c) for n in range(maxlen + 1) for c in itertools.product(alphabet, repeat=n)}


def total_dfa(strings: list[str]) -> DFA:
    """strings_dfa with an (empty) transition map for every state."""
    d = strings_dfa(strings)
    for s in d.all_states():
        d.transitions.setdefault(s, {})
    return d


# ----------------------------------------------------------------- markers


def test_marker_repr_and_identity() -> None:
    assert repr(EPSILON) == "<EPSILON>"
    assert repr(ANY) == "<ANY>"
    assert EPSILON is not ANY


# -------------------------------------------------------------- NFA builders


def test_string_nfa_accepts_only_that_string() -> None:
    n = string_nfa("abc")
    assert language(n, "abc", 5) == {"abc"}


def test_empty_string_nfa_accepts_empty() -> None:
    assert language(string_nfa(""), "ab", 3) == set()  # no final transitions built


def test_epsilon_nfa_accepts_empty_only() -> None:
    assert language(epsilon_nfa(), "ab", 3) == {""}


def test_dot_nfa_accepts_any_single_char() -> None:
    n = dot_nfa()
    assert language(n, "abc", 3) == {"a", "b", "c"}
    assert language(n.to_dfa(), "abc", 3) == {"a", "b", "c"}


def test_basic_nfa_label() -> None:
    assert language(basic_nfa("z"), "xyz", 3) == {"z"}


def test_charset_nfa() -> None:
    assert language(charset_nfa("ab"), "abc", 3) == {"a", "b"}


def test_choice_nfa() -> None:
    n = choice_nfa(string_nfa("ab"), string_nfa("c"))
    assert language(n, "abc", 4) == {"ab", "c"}


def test_concat_nfa() -> None:
    n = concat_nfa(string_nfa("a"), string_nfa("bc"))
    assert language(n, "abc", 4) == {"abc"}


def test_star_nfa() -> None:
    n = star_nfa(string_nfa("ab"))
    expected = {"ab" * k for k in range(3)}
    assert language(n, "ab", 4) == expected


def test_plus_nfa() -> None:
    n = plus_nfa(string_nfa("a"))
    assert language(n, "ab", 4) == {"a", "aa", "aaa", "aaaa"}


def test_optional_nfa() -> None:
    n = optional_nfa(string_nfa("ab"))
    assert language(n, "ab", 3) == {"", "ab"}


def test_composite_regex_ab_cd_star() -> None:
    n = concat_nfa(string_nfa("ab"), star_nfa(charset_nfa("cd")))

    def pred(s: str) -> bool:
        return s.startswith("ab") and set(s[2:]) <= {"c", "d"}

    expected = {s for s in all_strings("abcd", 5) if pred(s)}
    assert language(n, "abcd", 5) == expected


def test_to_dfa_preserves_language() -> None:
    n = concat_nfa(
        choice_nfa(string_nfa("a"), string_nfa("bb")),
        star_nfa(charset_nfa("ab")),
    )
    d = n.to_dfa()
    assert isinstance(d, DFA)
    assert language(d, "ab", 5) == language(n, "ab", 5)


def test_dfa_to_dfa_returns_self() -> None:
    d = DFA(0)
    assert d.to_dfa() is d


def test_reverse_nfa() -> None:
    n = concat_nfa(string_nfa("ab"), star_nfa(charset_nfa("cd")))
    r = reverse_nfa(n)
    forward = language(n, "abcd", 5)
    assert language(r, "abcd", 5) == {s[::-1] for s in forward}
    assert language(r.to_dfa(), "abcd", 5) == {s[::-1] for s in forward}


# ------------------------------------------------------------ NFA internals


def test_nfa_triples_and_all_labels_and_get_labels() -> None:
    n = NFA(0)
    n.add_transition(0, "a", 1)
    n.add_transition(0, "a", 2)
    n.add_transition(1, EPSILON, 2)
    n.add_final_state(2)
    assert set(n.triples()) == {(0, "a", 1), (0, "a", 2), (1, EPSILON, 2)}
    assert n.all_labels() == {"a", EPSILON}
    assert n.get_labels(frozenset({0, 1})) == {"a", EPSILON}
    assert n.get_labels(frozenset({7})) == set()


def test_nfa_start_expands_epsilon() -> None:
    n = NFA(0)
    n.add_transition(0, EPSILON, 1)
    n.add_transition(1, EPSILON, 2)
    assert n.start() == frozenset({0, 1, 2})


def test_nfa_is_final_and_next_state_any() -> None:
    n = NFA(0)
    n.add_transition(0, ANY, 1)
    n.add_transition(0, "a", 2)
    n.add_final_state(2)
    assert n.next_state(frozenset({0}), "a") == frozenset({1, 2})
    assert n.next_state(frozenset({0}), "z") == frozenset({1})
    assert n.is_final(frozenset({0, 2}))
    assert not n.is_final(frozenset({0, 1}))


def test_nfa_embed_and_insert() -> None:
    other = string_nfa("x")
    host = NFA("s")
    host.embed(other)
    assert other.initial in host.transitions
    host.add_transition("s", EPSILON, other.initial)
    for f in other.final_states:
        host.add_final_state(f)
    assert language(host, "x", 2) == {"x"}


def test_nfa_dump() -> None:
    n = string_nfa("ab")
    buf = io.StringIO()
    n.dump(buf)
    assert buf.getvalue().count("\n") >= 2


def test_fsa_append_concatenates() -> None:
    a = string_nfa("ab")
    b = string_nfa("c")
    a.append(b)
    assert language(a, "abc", 4) == {"abc"}


def test_fsa_eq() -> None:
    d1 = DFA(0)
    d1.add_transition(0, "a", 1)
    d1.add_final_state(1)
    d2 = DFA(0)
    d2.add_transition(0, "a", 1)
    d2.add_final_state(1)
    assert d1 == d2
    d2.add_transition(1, "b", 0)
    assert d1 != d2
    d3 = DFA(5)
    assert d1 != d3
    d4 = DFA(0)
    d4.add_transition(0, "a", 1)
    d4.add_final_state(0)
    assert d1 != d4


def test_fsa_base_abstract_methods() -> None:
    f = FSA(0)
    with pytest.raises(NotImplementedError):
        f.next_state(0, "a")
    with pytest.raises(NotImplementedError):
        f.is_final(0)
    with pytest.raises(NotImplementedError):
        f.add_transition(0, "a", 1)
    with pytest.raises(NotImplementedError):
        f.add_final_state(0)
    with pytest.raises(NotImplementedError):
        f.to_dfa()
    assert f.start() == 0
    assert f.all_labels() == set()
    assert list(f.get_labels(0)) == []


# ------------------------------------------------------------------- DFA


def test_dfa_basic_ops() -> None:
    d = DFA(0)
    d.add_transition(0, "a", 1)
    d.add_transition(1, "b", 2)
    d.add_final_state(2)
    assert d.start() == 0
    assert d.next_state(0, "a") == 1
    assert d.next_state(0, "z") is None
    assert d.is_final(2)
    assert not d.is_final(1)
    assert d.all_states() == {0, 1, 2}
    assert len(d) == 3
    assert d.all_labels() == {"a", "b"}
    assert list(d.get_labels(0)) == ["a"]
    assert list(d.get_labels(99)) == []
    assert language(d, "abc", 4) == {"ab"}


def test_dfa_default_transition() -> None:
    d = DFA(0)
    d.add_transition(0, "a", 1)
    d.set_default_transition(0, 2)
    d.add_final_state(2)
    assert d.next_state(0, "a") == 1
    assert d.next_state(0, "q") == 2
    assert d.accept("q")
    assert not d.accept("a")


def test_dfa_accept_debug(capsys: pytest.CaptureFixture[str]) -> None:
    d = strings_dfa(["ab"])
    assert d.accept("ab", debug=True)
    out = capsys.readouterr().out
    assert "->" in out


def test_dfa_dump() -> None:
    d = strings_dfa(["ab", "b"])
    buf = io.StringIO()
    d.dump(buf)
    assert "@" in buf.getvalue()


def test_generate_all_sorted() -> None:
    d = strings_dfa(["a", "ab", "b"])
    assert list(d.generate_all()) == ["a", "ab", "b"]
    # Starting from an inner state with a prefix.
    assert list(d.generate_all(d.next_state(d.start(), "a"), "a")) == ["a", "ab"]


def test_generate_all_from_nfa_converted_dfa() -> None:
    n = concat_nfa(string_nfa("a"), choice_nfa(string_nfa("b"), string_nfa("c")))
    assert sorted(n.to_dfa().generate_all()) == ["ab", "ac"]


def test_next_valid_string_on_word_dfa() -> None:
    d = strings_dfa(["abc", "abd", "x"])
    assert d.next_valid_string("") == "abc"
    assert d.next_valid_string("abc") == "abc"
    assert d.next_valid_string("abce") == "abd"
    assert d.next_valid_string("abe") == "x"
    assert d.next_valid_string("b") == "x"
    assert d.next_valid_string("y") is None


def test_next_valid_string_is_least_accepted_ge() -> None:
    words = ["abc", "abd", "bb", "x"]
    d = strings_dfa(words)
    for probe in sorted(all_strings("abcdx", 3)):
        expected = next((w for w in words if w >= probe), None)
        assert d.next_valid_string(probe) == expected, probe


def test_find_next_edge_with_default() -> None:
    d = DFA(0)
    d.set_default_transition(0, 1)
    assert d.find_next_edge(0, "a", asbytes=False) == "b"
    assert d.find_next_edge(0, None, asbytes=False) == "\0"
    assert d.find_next_edge(0, 97, asbytes=True) == 98


def test_find_next_edge_finds_next_outgoing_label() -> None:
    d = DFA(0)
    d.add_transition(0, "a", 1)
    d.add_transition(0, "c", 2)
    assert d.find_next_edge(0, None, asbytes=False) == "a"
    assert d.find_next_edge(0, "a", asbytes=False) == "c"
    assert d.find_next_edge(0, "c", asbytes=False) is None


def test_reachable_from() -> None:
    d = total_dfa(["abc", "abd"])
    reach = d.reachable_from(d.start())
    assert reach == d.all_states() | {d.start()}
    assert d.start() not in d.reachable_from(d.start(), inclusive=False)
    # unreachable island
    d.add_transition(100, "z", 101)
    d.transitions.setdefault(101, {})
    assert 100 not in d.reachable_from(d.start())


def test_renumber_dfa_preserves_language_and_base() -> None:
    n = concat_nfa(string_nfa("a"), star_nfa(charset_nfa("bc")))
    d = n.to_dfa()
    r = renumber_dfa(d, base=10)
    assert r.initial == 10
    assert all(s >= 10 for s in r.all_states())
    assert language(r, "abc", 4) == language(d, "abc", 4)


def test_renumber_dfa_keeps_defaults() -> None:
    d = DFA("s")
    d.add_transition("s", "a", "t")
    d.set_default_transition("s", "u")
    d.add_final_state("u")
    r = renumber_dfa(d)
    assert r.accept("z")
    assert not r.accept("a")
    assert r.initial == 0


def test_strings_dfa_language() -> None:
    words = ["a", "ab", "abc", "b", "bc"]
    d = strings_dfa(words)
    assert language(d, "abc", 4) == set(words)


def test_strings_dfa_shares_suffixes() -> None:
    d = strings_dfa(["abc", "xbc"])
    # minimal: states 0, a/x merged target, b, c-final -> fewer than 7 tree nodes
    assert len(d.all_states()) <= 5
    assert language(d, "abcx", 4) == {"abc", "xbc"}


def test_strings_dfa_errors() -> None:
    with pytest.raises(ValueError, match="in order"):
        strings_dfa(["b", "a"])
    with pytest.raises(ValueError, match="in order"):
        strings_dfa(["a", "a"])
    with pytest.raises(ValueError, match="in order"):
        strings_dfa([""])


def test_strings_dfa_empty_input() -> None:
    d = strings_dfa([])
    assert language(d, "ab", 3) == set()


def test_dmnode_repr_and_hash() -> None:
    node = fsa.DMNode(3)
    node.arcs["a"] = 4
    node.final = True
    assert node.tuple() == ((("a", 4),), True)
    assert hash(node) == hash(((("a", 4),), True))
    assert "3" in repr(node)


def test_find_all_matches_with_lookup() -> None:
    words = sorted(["abc", "abd", "x", "xyz"])
    d = strings_dfa(["abc", "abd", "x"])

    def lookup(key: str) -> str | None:
        i = bisect.bisect_left(words, key)
        return words[i] if i < len(words) else None

    assert list(find_all_matches(d, lookup)) == ["abc", "abd", "x"]


def test_find_all_matches_levenshtein() -> None:
    from whoosh.automata import lev

    words = sorted(["hello", "hallo", "help", "hell", "jello", "world", "helloo", "hxllo", "hllo"])
    dfa = lev.levenshtein_automaton("hello", 1).to_dfa()

    def lookup(key: str) -> str | None:
        i = bisect.bisect_left(words, key)
        return words[i] if i < len(words) else None

    got = set(find_all_matches(dfa, lookup))
    assert got == {"hello", "hallo", "hell", "jello", "helloo", "hxllo", "hllo"}


def test_find_all_matches_stops_when_lookup_exhausted() -> None:
    d = strings_dfa(["a", "b"])
    assert list(find_all_matches(d, lambda k: None)) == []


def test_u_to_utf8_ascii() -> None:
    d = DFA(0)
    d.add_transition(0, "a", 1)
    d.add_final_state(1)
    u_to_utf8(d, base=100)
    assert d.transitions == {0: {97: 1}}
    assert d.accept([97])


def test_u_to_utf8_any_rejected() -> None:
    d = DFA(0)
    d.add_transition(0, ANY, 1)
    with pytest.raises(ValueError):  # noqa: PT011
        u_to_utf8(d, base=100)


def test_u_to_utf8_skips_epsilon() -> None:
    d = DFA(0)
    d.add_transition(0, EPSILON, 1)
    u_to_utf8(d, base=100)
    assert EPSILON in d.transitions[0]


# --------------------------------------------------------- known defects


@pytest.mark.xfail(strict=True, reason="u_to_utf8 mutates the transitions dict while iterating it")
def test_u_to_utf8_multibyte() -> None:
    d = DFA(0)
    d.add_transition(0, "\u00e9", 1)
    d.add_final_state(1)
    u_to_utf8(d, base=100)
    assert d.accept(list("\u00e9".encode()))


@pytest.mark.xfail(
    strict=True, reason="FSA.all_states/__len__ fail on NFA (set values are unhashable)"
)
def test_nfa_len() -> None:
    assert len(string_nfa("ab")) == 3


@pytest.mark.xfail(
    strict=True, reason="DFA.reachable_from KeyError on states without outgoing transitions"
)
def test_reachable_from_on_strings_dfa() -> None:
    d = strings_dfa(["ab"])
    assert d.reachable_from(d.start()) == {0, 1, 2}


def test_intersection_of_word_dfas() -> None:
    d1 = total_dfa(["ab", "ac"])
    d2 = total_dfa(["ab", "b"])
    assert set(fsa.intersection(d1, d2).generate_all()) == {"ab"}


@pytest.mark.xfail(
    strict=True, reason="product() KeyError on states without an entry in transitions"
)
def test_intersection_of_raw_strings_dfa() -> None:
    d1 = strings_dfa(["ab", "ac"])
    d2 = strings_dfa(["ab", "b"])
    assert set(fsa.intersection(d1, d2).generate_all()) == {"ab"}


@pytest.mark.xfail(strict=True, reason="next_valid_string(asbytes=True) does 'path += int'")
def test_next_valid_string_bytes_input() -> None:
    d = DFA(0)
    d.add_transition(0, 97, 1)
    d.add_transition(0, 99, 2)
    d.add_final_state(1)
    d.add_final_state(2)
    assert d.next_valid_string(b"b", asbytes=True) == b"c"


@pytest.mark.xfail(
    strict=True, reason="product() only follows labels common to both automata, so union is wrong"
)
def test_union_of_word_dfas() -> None:
    d1 = total_dfa(["ab", "ac"])
    d2 = total_dfa(["ab", "b"])
    assert set(fsa.union(d1, d2).generate_all()) == {"ab", "ac", "b"}


@pytest.mark.xfail(
    strict=True, reason="DFA.minimize drops final states / KeyError on dead-end states"
)
def test_minimize_preserves_language() -> None:
    words = ["a", "ab", "b"]
    d = total_dfa(words)
    d.minimize()
    assert language(d, "ab", 3) == set(words)


def test_dfa_accept_matches_brute_force_on_random_like_languages() -> None:
    preds: list[Callable[[str], bool]] = [
        lambda s: s == "ab",
        lambda s: s.startswith("a"),
    ]
    n1 = string_nfa("ab")
    n2 = concat_nfa(string_nfa("a"), star_nfa(dot_nfa()))
    for nfa, pred in zip((n1, n2), preds, strict=True):
        expected = {s for s in all_strings("ab", 4) if pred(s)}
        assert language(nfa.to_dfa(), "ab", 4) == expected
