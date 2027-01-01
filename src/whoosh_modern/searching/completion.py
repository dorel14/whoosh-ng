"""Help typing a query: complete its last word, correct its unknown words.

Both read the words of the index, so what they propose exists in it. They
use the ``TEXT`` fields whose terms are whole words: a stemmed field holds
``shampoo`` for "shampooing" and has nothing to show. Words come back as the
field stores them (lower case, and without accents when the field folds them).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from heapq import nlargest
from typing import Any

from whoosh.fields import TEXT
from whoosh.query import And, Or, Term
from whoosh_modern.searching.fuzzy import FuzzyOptions, close_spellings

__all__ = ["complete_query", "correct_query"]

_LAST_WORD = re.compile(r"(?<![\w:])\w{2,}$")
#: A word, unless it names a field (``brand:``).
_WORD = re.compile(r"\w+(?!\w|:)")
#: Fewest candidates looked at: with ``before``, the most frequent words may not go with it.
_TRIED = 20


def _word_fields(searcher: Any, fields: Sequence[str]) -> list[str]:
    schema = searcher.schema
    return [
        name
        for name in fields
        if name in schema
        and isinstance(schema[name], TEXT)
        and schema[name].analyzer is not None
        and not schema[name].analyzer.has_morph()
    ]


def _terms(searcher: Any, name: str, word: str) -> list[str]:
    """Return ``word`` as field ``name`` indexes it (no term for a stop word)."""
    return [token.text for token in searcher.schema[name].analyzer(word, mode="query")]


def complete_query(
    text: str, searcher: Any, fields: Sequence[str], *, before: Any = None, limit: int = 5
) -> list[str]:
    """Return ``text`` with its last word completed, the most frequent words first.

    Args:
        text: What is typed so far. Nothing is proposed after a space, for a
            single letter, or for the value of a field (``brand:ni``).
        searcher: A searcher on the index.
        fields: Fields whose words are proposed; stemmed ones are left out.
        before: Query of the words before the last one: a completion must
            match a document together with it. ``None`` accepts any.
        limit: Most completions returned.

    Returns:
        The completed texts, without ``text`` itself.
    """
    last = _LAST_WORD.search(text)
    if last is None:
        return []
    reader = searcher.reader()
    counts: dict[str, int] = {}
    where: dict[str, list[str]] = {}
    for name in _word_fields(searcher, fields):
        # "ni" is a stop word in French, and also the start of "nivea".
        terms = _terms(searcher, name, last.group()) or [last.group().lower()]
        if len(terms) > 1:
            continue
        prefix = terms[0]
        for term, info in reader.iter_prefix(name, prefix):
            word = term.decode("utf-8") if isinstance(term, bytes) else term
            if word != prefix:
                counts[word] = max(counts.get(word, 0), info.doc_frequency())
                where.setdefault(word, []).append(name)
    found: list[str] = []
    for word in nlargest(max(_TRIED, limit), counts, key=lambda w: (counts[w], -len(w))):
        if before is not None:
            together = And([before, Or([Term(name, word) for name in where[word]])])
            if searcher.search(together, limit=1).is_empty():
                continue
        found.append(text[: last.start()] + word)
        if len(found) == limit:
            break
    return found


def correct_query(
    text: str, searcher: Any, fields: Sequence[str], options: FuzzyOptions | None = None
) -> str | None:
    """Return ``text`` with its unknown words replaced by the closest word of the index.

    The closest spelling wins, then the most frequent. Words with a digit,
    short words and field names are left as typed.

    Args:
        text: The query as typed.
        searcher: A searcher on the index.
        fields: Fields whose words are proposed; stemmed ones are left out.
        options: What counts as close; default :class:`FuzzyOptions`.

    Returns:
        The corrected text, or ``None`` when there is nothing to correct.
    """
    options = options or FuzzyOptions()
    names = _word_fields(searcher, fields)

    def fix(match: re.Match[str]) -> str:
        best: tuple[int, int, str] | None = None
        for name in names:
            terms = _terms(searcher, name, match.group())
            if len(terms) != 1 or searcher.doc_frequency(name, terms[0]):
                return match.group()
            near = close_spellings(searcher, name, terms[0], options)
            if near and (best is None or near[0] < best):
                best = near[0]
        return match.group() if best is None else best[2]

    corrected = _WORD.sub(fix, text)
    return None if corrected == text else corrected
