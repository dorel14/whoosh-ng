import itertools
import operator
import sys
from bisect import bisect_left

unull = chr(0)

# Marker constants


class Marker:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"<{self.name}>"


EPSILON = Marker("EPSILON")
ANY = Marker("ANY")


# Base class


class FSA:
    def __init__(self, initial):
        self.initial = initial
        self.transitions = {}
        self.final_states = set()

    def __len__(self):
        return len(self.all_states())

    def __eq__(self, other):
        if self.initial != other.initial:
            return False
        if self.final_states != other.final_states:
            return False
        st = self.transitions
        ot = other.transitions
        return st == ot

    def all_states(self):
        stateset = set(self.transitions)
        for trans in self.transitions.values():
            for dest in trans.values():
                # NFA targets are sets of states, DFA targets are single states
                if isinstance(dest, set | frozenset):
                    stateset.update(dest)
                else:
                    stateset.add(dest)
        return stateset

    def all_labels(self):
        labels = set()
        for trans in self.transitions.values():
            labels.update(trans)
        return labels

    def get_labels(self, src):
        return iter(self.transitions.get(src, []))

    def generate_all(self, state=None, sofar=""):
        state = self.start() if state is None else state
        if self.is_final(state):
            yield sofar
        for label in sorted(self.get_labels(state)):
            newstate = self.next_state(state, label)
            yield from self.generate_all(newstate, sofar + label)

    def start(self):
        return self.initial

    def next_state(self, state, label):
        raise NotImplementedError

    def is_final(self, state):
        raise NotImplementedError

    def add_transition(self, src, label, dest):
        raise NotImplementedError

    def add_final_state(self, state):
        raise NotImplementedError

    def to_dfa(self):
        raise NotImplementedError

    def accept(self, string, debug=False):
        state = self.start()

        for label in string:
            if debug:
                print("  ", state, "->", label, "->")

            state = self.next_state(state, label)
            if not state:
                break

        return self.is_final(state)

    def append(self, fsa):
        self.transitions.update(fsa.transitions)
        for state in self.final_states:
            self.add_transition(state, EPSILON, fsa.initial)
        self.final_states = fsa.final_states


# Implementations


class NFA(FSA):
    def __init__(self, initial):
        self.transitions = {}
        self.final_states = set()
        self.initial = initial

    def dump(self, stream=sys.stdout):
        starts = self.start()
        for src in self.transitions:
            beg = "@" if src in starts else " "
            print(beg, src, file=stream)
            xs = self.transitions[src]
            for label in xs:
                dests = xs[label]
                _ = "||" if self.is_final(dests) else ""

    def start(self):  # pyright: ignore[reportIncompatibleMethodOverride]
        return frozenset(self._expand({self.initial}))

    def add_transition(self, src, label, dest):
        self.transitions.setdefault(src, {}).setdefault(label, set()).add(dest)

    def add_final_state(self, state):
        self.final_states.add(state)

    def triples(self):
        for src, trans in self.transitions.items():
            for label, dests in trans.items():
                for dest in dests:
                    yield src, label, dest

    def is_final(self, state):
        return bool(self.final_states.intersection(state))

    def _expand(self, states):
        transitions = self.transitions
        frontier = set(states)
        while frontier:
            state = frontier.pop()
            if state in transitions and EPSILON in transitions[state]:
                new_states = transitions[state][EPSILON].difference(states)
                frontier.update(new_states)
                states.update(new_states)
        return states

    def next_state(self, state, label):
        transitions = self.transitions
        dest_states = set()
        for s in state:
            if s in transitions:
                xs = transitions[s]
                if label in xs:
                    dest_states.update(xs[label])
                if ANY in xs:
                    dest_states.update(xs[ANY])
        return frozenset(self._expand(dest_states))

    def get_labels(self, src):
        transitions = self.transitions
        labels = set()
        for state in src:
            if state in transitions:
                labels.update(transitions[state])
        return labels

    def embed(self, other):
        # Copy all transitions from the other NFA into this one
        for s, othertrans in other.transitions.items():
            trans = self.transitions.setdefault(s, {})
            for label, otherdests in othertrans.items():
                dests = trans.setdefault(label, set())
                dests.update(otherdests)

    def insert(self, src, other, dest):
        self.embed(other)

        # Connect src to the other NFA's initial state, and the other
        # NFA's final states to dest
        self.add_transition(src, EPSILON, other.initial)
        for finalstate in other.final_states:
            self.add_transition(finalstate, EPSILON, dest)

    def to_dfa(self):
        dfa = DFA(self.start())
        frontier = [self.start()]
        seen = set()
        while frontier:
            current = frontier.pop()
            if self.is_final(current):
                dfa.add_final_state(current)
            labels = self.get_labels(current)
            for label in labels:
                if label is EPSILON:
                    continue
                new_state = self.next_state(current, label)
                if new_state not in seen:
                    frontier.append(new_state)
                    seen.add(new_state)
                    if self.is_final(new_state):
                        dfa.add_final_state(new_state)
                if label is ANY:
                    dfa.set_default_transition(current, new_state)
                else:
                    dfa.add_transition(current, label, new_state)
        return dfa


class DFA(FSA):
    def __init__(self, initial):
        self.initial = initial
        self.transitions = {}
        self.defaults = {}
        self.final_states = set()
        self.outlabels = {}

    def dump(self, stream=sys.stdout):
        for src in sorted(self.transitions):
            beg = "@" if src == self.initial else " "
            print(beg, src, file=stream)
            xs = self.transitions[src]
            for label in sorted(xs):
                dest = xs[label]
                _ = "||" if self.is_final(dest) else ""

    def start(self):
        return self.initial

    def add_transition(self, src, label, dest):
        self.transitions.setdefault(src, {})[label] = dest

    def set_default_transition(self, src, dest):
        self.defaults[src] = dest

    def add_final_state(self, state):
        self.final_states.add(state)

    def is_final(self, state):
        return state in self.final_states

    def next_state(self, state, label):
        trans = self.transitions.get(state, {})
        return trans.get(label, self.defaults.get(state, None))

    def next_valid_string(self, string, asbytes=False):
        state = self.start()
        stack = []

        # Follow the DFA as far as possible
        i = 0
        for i, label in enumerate(string):
            stack.append((string[:i], state, label))
            state = self.next_state(state, label)
            if not state:
                break
        else:
            stack.append((string[: i + 1], state, None))

        if self.is_final(state):
            # Word is already valid
            return string

        # Perform a 'wall following' search for the lexicographically smallest
        # accepting state.
        while stack:
            path, state, label = stack.pop()
            label = self.find_next_edge(state, label, asbytes=asbytes)
            if label is not None:
                # With asbytes, labels are ints (byte values)
                path += bytes([int(label)]) if asbytes else label
                state = self.next_state(state, label)
                if self.is_final(state):
                    return path
                stack.append((path, state, None))
        return None

    def find_next_edge(self, s, label, asbytes):
        if label is None:
            label = 0 if asbytes else "\0"
        else:
            label = (label + 1) if asbytes else chr(ord(label) + 1)
        trans = self.transitions.get(s, {})
        if label in trans or s in self.defaults:
            return label

        try:
            labels = self.outlabels[s]
        except KeyError:
            self.outlabels[s] = labels = sorted(trans)

        pos = bisect_left(labels, label)
        if pos < len(labels):
            return labels[pos]
        return None

    def reachable_from(self, src, inclusive=True):
        transitions = self.transitions

        reached = set()
        if inclusive:
            reached.add(src)

        stack = [src]
        seen = set()
        while stack:
            src = stack.pop()
            seen.add(src)
            # States without an entry in transitions are dead ends
            dests = list(transitions.get(src, {}).values())
            if src in self.defaults:
                dests.append(self.defaults[src])
            for dest in dests:
                reached.add(dest)
                if dest not in seen:
                    stack.append(dest)
        return reached

    def minimize(self):
        transitions = self.transitions
        defaults = self.defaults
        initial = self.initial

        # Step 1: Delete unreachable states
        reachable = self.reachable_from(initial)
        for src in list(transitions):
            if src not in reachable:
                del transitions[src]
        for src in list(defaults):
            if src not in reachable:
                del defaults[src]
        final_states = self.final_states.intersection(reachable)

        # Step 2: Moore partition refinement. An implicit dead state absorbs
        # every missing transition, so dead-end states compare correctly. The
        # default transition is treated as one extra pseudo-label.
        dead = object()
        default_label = object()
        labels = list(self.all_labels())
        if defaults:
            labels.append(default_label)

        def step(state, label):
            if state is dead:
                return dead
            if label is default_label:
                return defaults.get(state, dead)
            return transitions.get(state, {}).get(label, dead)

        states = list(reachable) + [dead]
        block = {s: int(s in final_states) for s in states}
        nblocks = len(set(block.values()))
        while True:
            sigs = {}
            newblock = {}
            for st in states:
                sig = (block[st], tuple(block[step(st, lb)] for lb in labels))
                newblock[st] = sigs.setdefault(sig, len(sigs))
            block = newblock
            if len(sigs) == nblocks:
                break
            nblocks = len(sigs)

        # Step 3: pick one representative per block (the initial state wins
        # for its own block) and drop the block of the dead state.
        dead_block = block[dead]
        rep = {block[initial]: initial}
        for st in reachable:
            rep.setdefault(block[st], st)
        new_trans = {}
        new_defaults = {}
        for blk, st in rep.items():
            if blk == dead_block and st is not initial:
                continue
            new_trans[st] = {}
        for st, d in new_trans.items():
            for label, dest in transitions.get(st, {}).items():
                if block[dest] != dead_block:
                    d[label] = rep[block[dest]]
            if st in defaults and block[defaults[st]] != dead_block:
                new_defaults[st] = rep[block[defaults[st]]]

        self.transitions = new_trans
        self.defaults = new_defaults
        self.initial = rep[block[initial]]
        self.final_states = {rep[block[s]] for s in final_states}
        self.outlabels = {}

    def to_dfa(self):
        return self


# Useful functions


def renumber_dfa(dfa, base=0):
    c = itertools.count(base)
    mapping = {}

    def remap(state):
        if state in mapping:
            newnum = mapping[state]
        else:
            newnum = next(c)
            mapping[state] = newnum
        return newnum

    newdfa = DFA(remap(dfa.initial))
    for src, trans in dfa.transitions.items():
        for label, dest in trans.items():
            newdfa.add_transition(remap(src), label, remap(dest))
    for finalstate in dfa.final_states:
        newdfa.add_final_state(remap(finalstate))
    for src, dest in dfa.defaults.items():
        newdfa.set_default_transition(remap(src), remap(dest))
    return newdfa


def u_to_utf8(dfa, base=0):
    transitions = dfa.transitions
    # New intermediate states must not collide with existing state numbers
    existing = [st for st in dfa.all_states() if isinstance(st, int)]
    c = itertools.count(max([base, *[st + 1 for st in existing]]))

    # Iterate over a snapshot: add_transition below mutates the dict
    for src, trans in list(transitions.items()):
        for label, dest in list(trans.items()):
            if label is EPSILON:
                continue
            elif label is ANY:
                raise ValueError
            else:
                assert isinstance(label, str)
                label8 = label.encode("utf8")
                cur = src
                for i, byte in enumerate(label8):
                    if i < len(label8) - 1:
                        st = next(c)
                        dfa.add_transition(cur, byte, st)
                        cur = st
                    else:
                        dfa.add_transition(cur, byte, dest)
                del trans[label]


def find_all_matches(dfa, lookup_func, first=unull):
    """
    Uses lookup_func to find all words within levenshtein distance k of word.

    Args:
      word: The word to look up
      k: Maximum edit distance
      lookup_func: A single argument function that returns the first word in the
        database that is greater than or equal to the input argument.
    Yields:
      Every matching word within levenshtein distance k from the database.
    """

    match = dfa.next_valid_string(first)
    while match:
        key = lookup_func(match)
        if key is None:
            return
        if match == key:
            yield match
            key += unull
        match = dfa.next_valid_string(key)


# Construction functions


def reverse_nfa(n):
    s = object()
    nfa = NFA(s)
    for src, trans in n.transitions.items():
        for label, destset in trans.items():
            for dest in destset:
                nfa.add_transition(dest, label, src)
    for finalstate in n.final_states:
        nfa.add_transition(s, EPSILON, finalstate)
    nfa.add_final_state(n.initial)
    return nfa


def product(dfa1, op, dfa2):
    dfa1 = dfa1.to_dfa()
    dfa2 = dfa2.to_dfa()
    start = (dfa1.start(), dfa2.start())
    dfa = DFA(start)
    stack = [start]
    seen = {start}
    # A None component is the implicit dead sink of that automaton, so labels
    # present in only one automaton are still followed (needed for union).
    # With "and", pairs holding a dead side are dropped below.
    while stack:
        src = stack.pop()
        state1, state2 = src
        if op(dfa1.is_final(state1), dfa2.is_final(state2)):
            dfa.add_final_state(src)
        labels = set()
        if state1 is not None:
            labels.update(dfa1.transitions.get(state1, {}))
        if state2 is not None:
            labels.update(dfa2.transitions.get(state2, {}))
        for label in labels:
            dest1 = dfa1.next_state(state1, label) if state1 is not None else None
            dest2 = dfa2.next_state(state2, label) if state2 is not None else None
            if op(dest1 is not None, dest2 is not None):
                dest = (dest1, dest2)
                dfa.add_transition(src, label, dest)
                if dest not in seen:
                    seen.add(dest)
                    stack.append(dest)
    return dfa


def intersection(dfa1, dfa2):
    return product(dfa1, operator.and_, dfa2)


def union(dfa1, dfa2):
    return product(dfa1, operator.or_, dfa2)


def epsilon_nfa():
    return basic_nfa(EPSILON)


def dot_nfa():
    return basic_nfa(ANY)


def basic_nfa(label):
    s = object()
    e = object()
    nfa = NFA(s)
    nfa.add_transition(s, label, e)
    nfa.add_final_state(e)
    return nfa


def charset_nfa(labels):
    s = object()
    e = object()
    nfa = NFA(s)
    for label in labels:
        nfa.add_transition(s, label, e)
    nfa.add_final_state(e)
    return nfa


def string_nfa(string):
    s = object()
    e = object()
    nfa = NFA(s)
    for label in string:
        e = object()
        nfa.add_transition(s, label, e)
        s = e
    nfa.add_final_state(e)
    return nfa


def choice_nfa(n1, n2):
    s = object()
    e = object()
    nfa = NFA(s)
    #   -> nfa1 -
    #  /         \
    # s           e
    #  \         /
    #   -> nfa2 -
    nfa.insert(s, n1, e)
    nfa.insert(s, n2, e)
    nfa.add_final_state(e)
    return nfa


def concat_nfa(n1, n2):
    s = object()
    m = object()
    e = object()
    nfa = NFA(s)
    nfa.insert(s, n1, m)
    nfa.insert(m, n2, e)
    nfa.add_final_state(e)
    return nfa


def star_nfa(n):
    s = object()
    e = object()
    nfa = NFA(s)
    #   -----<-----
    #  /           \
    # s ---> n ---> e
    #  \           /
    #   ----->-----

    nfa.insert(s, n, e)
    nfa.add_transition(s, EPSILON, e)
    for finalstate in n.final_states:
        nfa.add_transition(finalstate, EPSILON, s)
    nfa.add_final_state(e)
    return nfa


def plus_nfa(n):
    return concat_nfa(n, star_nfa(n))


def optional_nfa(n):
    return choice_nfa(n, epsilon_nfa())


# Daciuk Mihov DFA construction algorithm


class DMNode:
    def __init__(self, n):
        self.n = n
        self.arcs = {}
        self.final = False

    def __repr__(self):
        return f"<{self.n}, {self.tuple()!r}>"

    def __hash__(self):
        return hash(self.tuple())

    def tuple(self):
        arcs = tuple(sorted(self.arcs.items()))
        return arcs, self.final


def strings_dfa(strings):
    dfa = DFA(0)
    c = itertools.count(1)

    last = ""
    seen = {}
    nodes = [DMNode(0)]

    for string in strings:
        if string <= last:
            raise ValueError("Strings must be in order")
        if not string:
            raise ValueError("Can't add empty string")

        # Find the common prefix with the previous string
        i = 0
        while i < len(last) and i < len(string) and last[i] == string[i]:
            i += 1
        prefixlen = i

        # Freeze the transitions after the prefix, since they're not shared
        add_suffix(dfa, nodes, last, prefixlen + 1, seen)

        # Create new nodes for the substring after the prefix
        for label in string[prefixlen:]:
            node = DMNode(next(c))
            # Create an arc from the previous node to this node
            nodes[-1].arcs[label] = node.n
            nodes.append(node)
        # Mark the last node as an accept state
        nodes[-1].final = True

        last = string

    if len(nodes) > 1:
        add_suffix(dfa, nodes, last, 0, seen)
    return dfa


def add_suffix(dfa, nodes, last, downto, seen):
    while len(nodes) > downto:
        node = nodes.pop()
        tup = node.tuple()

        # If a node just like this one (final/nonfinal, same arcs to same
        # destinations) is already seen, replace with it
        try:
            this = seen[tup]
        except KeyError:
            this = node.n
            if node.final:
                dfa.add_final_state(this)
            seen[tup] = this
        else:
            # If we replaced the node with an already seen one, fix the parent
            # node's pointer to this
            parent = nodes[-1]
            inlabel = last[len(nodes) - 1]
            parent.arcs[inlabel] = this

        # Add the node's transitions to the DFA
        for label, dest in node.arcs.items():
            dfa.add_transition(this, label, dest)
