"""Explain why a document matches a query and how its score is built.

:func:`explain` walks the matcher tree of a query positioned on one
document and returns an :class:`Explanation` tree: one node per matcher,
with its score. Leaves scored by BM25F also carry the values of the formula
(term frequency, field length, idf, average field length, ``B``, ``K1``), so
the score can be checked by hand. The root score equals the score the
searcher gives the document.

Use it through :meth:`whoosh.searching.searcher.Searcher.explain`::

    with ix.searcher() as searcher:
        print(searcher.explain(query, docnum))
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from whoosh import scoring
from whoosh.matching import binary, combo, mcore, wrappers

__all__ = ["Explanation", "explain"]


@dataclass
class Explanation:
    """One node of a score explanation.

    Attributes:
        score: Score of this node for the document (0.0 when not matched).
        description: What the node does, for example ``"sum of"`` or
            ``"term content:'blue'"``.
        matched: Whether this part of the query matches the document.
        details: Values used to compute the score (BM25F leaves: ``tf``,
            ``field_length``, ``idf``, ``avg_field_length``, ``B``, ``K1``).
        children: Explanations of the sub-matchers.
        term: ``(fieldname, text)`` of a term node (matched leaf or unmatched
            term), else ``None``.
    """

    score: float
    description: str
    matched: bool = True
    details: dict[str, Any] = field(default_factory=dict)
    children: list[Explanation] = field(default_factory=list)
    term: tuple[str, str] | None = None

    def walk(self) -> Iterator[Explanation]:
        """Yield this node, then every node below it (depth first)."""
        yield self
        for child in self.children:
            yield from child.walk()

    def to_dict(self) -> dict[str, Any]:
        """Return the tree as plain data (for JSON).

        Returns:
            A dict with the same keys as the attributes.
        """
        return {
            "score": self.score,
            "description": self.description,
            "matched": self.matched,
            "details": dict(self.details),
            "children": [child.to_dict() for child in self.children],
            "term": list(self.term) if self.term is not None else None,
        }

    def __str__(self) -> str:
        """Render the tree as indented text, one node per line."""
        lines: list[str] = []
        self._render(lines, 0)
        return "\n".join(lines)

    def _render(self, lines: list[str], depth: int) -> None:
        details = ", ".join(f"{key}={_fmt(value)}" for key, value in self.details.items())
        suffix = f" [{details}]" if details else ""
        flag = "" if self.matched else " (no match)"
        lines.append(f"{'  ' * depth}{self.score:.4f} {self.description}{flag}{suffix}")
        for child in self.children:
            child._render(lines, depth + 1)


def _fmt(value: Any) -> str:
    return f"{value:.4f}" if isinstance(value, float) else repr(value)


def explain(searcher: Any, q: Any, docnum: int) -> Explanation:
    """Explain the score of document ``docnum`` for query ``q``.

    Args:
        searcher: A top-level :class:`~whoosh.searching.searcher.Searcher`.
        q: The query.
        docnum: Top-level document number (``hit.docnum``).

    Returns:
        The explanation tree. When the document does not match, the root has
        ``matched=False`` and a score of 0.

    Raises:
        ValueError: If ``docnum`` is not a document of the index.
    """
    subsearcher, local = _leaf_for(searcher, docnum)
    q = q.normalize()
    # needs_current keeps union matchers positionable: the array union used
    # otherwise consumes its children while it reads ahead.
    context = subsearcher.context(weighting=searcher.weighting, needs_current=True)
    matcher = q.matcher(subsearcher, context)
    positioned = _position(matcher, local)
    if positioned is None:
        return Explanation(0.0, f"no match for {q}", matched=False)
    node = _explain_matcher(positioned, local)
    weighting = searcher.weighting
    if getattr(weighting, "use_final", False):
        final = weighting.final(searcher, docnum, node.score)
        return Explanation(final, "final score adjustment", children=[node])
    return node


def _leaf_for(searcher: Any, docnum: int) -> tuple[Any, int]:
    """Find the leaf searcher holding a top-level document number.

    Args:
        searcher: The top-level searcher.
        docnum: Top-level document number.

    Returns:
        The leaf searcher and the document number inside it.

    Raises:
        ValueError: If no leaf holds ``docnum``.
    """
    for subsearcher, offset in searcher.leaf_searchers():
        if offset <= docnum < offset + subsearcher.doc_count_all():
            return subsearcher, docnum - offset
    raise ValueError(f"document number {docnum} is not in the index")


def _position(matcher: Any, local: int) -> Any | None:
    """Return a copy of ``matcher`` positioned on ``local``, or None.

    Args:
        matcher: Any matcher.
        local: Document number inside the matcher's segment.

    Returns:
        The positioned copy, or None when the matcher does not match ``local``.
    """
    try:
        m = matcher.copy()
    except NotImplementedError:
        # Some union matchers cannot be copied; explain() built this tree for
        # itself, so moving the original is safe.
        m = matcher
    if m.is_active() and m.id() > local:
        m.reset()
    if m.is_active() and m.id() < local:
        m.skip_to(local)
    if m.is_active() and m.id() == local:
        return m
    return None


def _describe(matcher: Any) -> str:
    """Name what a matcher does with its children's scores."""
    if isinstance(matcher, binary.DisjunctionMaxMatcher):
        tiebreak = getattr(matcher, "tiebreak", 0.0)
        return f"max of (tiebreak {tiebreak})" if tiebreak else "max of"
    if isinstance(matcher, binary.AndNotMatcher):
        return "score of the first child, excluding the second"
    if isinstance(matcher, binary.AndMaybeMatcher):
        return "required plus optional"
    if isinstance(matcher, binary.IntersectionMatcher):
        return "sum of (all required)"
    if isinstance(matcher, binary.UnionMatcher | combo.CombinationMatcher):
        return "sum of (any)"
    if isinstance(matcher, wrappers.RequireMatcher):
        return "score of the first child, requiring the second"
    if isinstance(matcher, wrappers.CoordMatcher):
        return "coordination"
    if isinstance(matcher, wrappers.ConstantScoreWrapperMatcher | mcore.ConstantScoreMatcher):
        return "constant score"
    if isinstance(matcher, wrappers.ScoreOffsetMatcher):
        return f"plus offset {matcher.offset}"
    if isinstance(matcher, wrappers.WrappingMatcher) and matcher.boost != 1.0:
        return f"boost x{matcher.boost}"
    return type(matcher).__name__


def _explain_matcher(matcher: Any, local: int) -> Explanation:
    """Explain a matcher positioned on ``local``.

    Args:
        matcher: A matcher whose current document is ``local``.
        local: Document number inside the segment.

    Returns:
        The explanation of this matcher and its children.
    """
    score = float(matcher.score())
    sub_matchers = matcher.children()
    term = matcher.term() if not sub_matchers else None
    if term is not None:
        return _explain_leaf(matcher, term, score)

    children: list[Explanation] = []
    for child in sub_matchers:
        positioned = _position(child, local)
        if positioned is None:
            term = child.term() if hasattr(child, "term") else None
            children.append(
                Explanation(
                    0.0,
                    _child_label(child),
                    matched=False,
                    term=_term_pair(term) if term is not None else None,
                )
            )
        else:
            children.append(_explain_matcher(positioned, local))
    return Explanation(score, _describe(matcher), children=children)


def _child_label(matcher: Any) -> str:
    term = matcher.term() if hasattr(matcher, "term") else None
    if term is not None:
        return _term_label(term)
    return _describe(matcher)


def _term_pair(term: tuple[str, Any]) -> tuple[str, str]:
    fieldname, text = term
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return fieldname, str(text)


def _term_label(term: tuple[str, Any]) -> str:
    fieldname, text = _term_pair(term)
    return f"term {fieldname}:{text!r}"


def _explain_leaf(matcher: Any, term: tuple[str, Any], score: float) -> Explanation:
    """Explain a postings matcher, with the BM25F values when it uses BM25F.

    Args:
        matcher: A leaf matcher positioned on the document.
        term: Its ``(fieldname, text)``.
        score: Its score.

    Returns:
        The leaf explanation.
    """
    details: dict[str, Any] = {"tf": float(matcher.weight())}
    scorer = getattr(matcher, "scorer", None) or getattr(matcher, "_scorer", None)
    if isinstance(scorer, scoring.BM25FScorer):
        details.update(
            field_length=scorer.dfl(matcher.id()),
            idf=float(scorer.idf),
            avg_field_length=float(scorer.avgfl),
            B=scorer.B,
            K1=scorer.K1,
        )
        description = f"bm25 {_term_label(term)}"
    elif scorer is not None:
        description = f"{type(scorer).__name__} {_term_label(term)}"
    else:
        description = _term_label(term)
    return Explanation(score, description, details=details, term=_term_pair(term))
