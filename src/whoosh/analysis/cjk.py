"""Bigram tokenizer for Chinese, Japanese and Korean (CJK) text.

These languages do not separate words with spaces, so a regular tokenizer
turns a whole sentence into one token and searching for a word inside it
finds nothing. :class:`CJKBigramTokenizer` splits each run of CJK characters
into overlapping pairs ("日本の首都" gives "日本", "本の", "の首", "首都"), the
approach of Lucene's ``CJKAnalyzer`` and Elasticsearch's ``cjk`` analyzer.
Text in other scripts is tokenized into words as usual. It needs no
dictionary: recall is good, precision is lower than a dictionary segmenter.

For best precision, use the analyzer in a field with
``multitoken_query="phrase"``, so that a query word must match its bigrams in
sequence.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from whoosh.analysis.acore import Token
from whoosh.analysis.analyzers import Analyzer
from whoosh.analysis.filters import LowercaseFilter, StopFilter
from whoosh.analysis.tokenizers import Tokenizer

# Han ideographs, kana and Hangul, as character-class ranges.
_CJK_RANGES = (
    "⺀-⿟"  # CJK and Kangxi radicals
    "々〇〡-〩〸-〻"  # iteration marks, Hangzhou numerals
    "぀-ゟ"  # Hiragana
    "゠-ヿ"  # Katakana (includes the prolonged sound mark)
    "㄰-㆏"  # Hangul compatibility jamo
    "ㇰ-ㇿ"  # Katakana phonetic extensions
    "㐀-䶿"  # CJK extension A
    "一-鿿"  # CJK unified ideographs
    "가-힯"  # Hangul syllables
    "豈-﫿"  # CJK compatibility ideographs
    "ｦ-ﾟ"  # Half-width Katakana
    "ᄀ-ᇿ"  # Hangul jamo
    "\U00020000-\U0003134f"  # CJK extensions B to G
)

# A run of CJK characters, or a word in any other script (word characters
# that are not CJK, with internal dots as in the default tokenizer).
_TOKEN_PATTERN = re.compile(
    rf"(?P<cjk>[{_CJK_RANGES}]+)|(?P<word>[^\W{_CJK_RANGES}]+(?:\.[^\W{_CJK_RANGES}]+)*)"
)


_CJK_CHAR = re.compile(f"[{_CJK_RANGES}]")


def is_cjk(char: str) -> bool:
    """Return True if ``char`` is a Han, kana or Hangul character."""
    return _CJK_CHAR.fullmatch(char) is not None


class CJKBigramTokenizer(Tokenizer):
    """Tokenize CJK runs into overlapping bigrams and other text into words.

    A CJK run of one character gives that character. A run of ``n`` characters
    gives ``n - 1`` bigrams, each one token position apart.

    >>> [t.text for t in CJKBigramTokenizer()("東京タワー and Tokyo")]
    ['東京', '京タ', 'タワ', 'ワー', 'and', 'Tokyo']
    """

    def __call__(
        self,
        value: str,
        positions: bool = False,
        chars: bool = False,
        keeporiginal: bool = False,
        removestops: bool = True,
        start_pos: int = 0,
        start_char: int = 0,
        tokenize: bool = True,
        mode: str = "",
        **kwargs: Any,
    ) -> Iterator[Token]:
        """Yield the tokens of ``value``.

        Args:
            value: The text to tokenize.
            positions: Record token positions.
            chars: Record character offsets.
            keeporiginal: Store the token text in ``Token.original``.
            removestops: Passed to the token for stop filters.
            start_pos: Position of the first token.
            start_char: Offset of the first character.
            tokenize: If False, yield ``value`` as a single token.
            mode: ``"index"`` or ``"query"``; both give the same tokens.
            **kwargs: Extra attributes for the token.

        Yields:
            One reused :class:`~whoosh.analysis.acore.Token` per term.
        """
        assert isinstance(value, str), f"{value!r} is not unicode"

        t = Token(positions, chars, removestops=removestops, mode=mode, **kwargs)
        if not tokenize:
            t.original = t.text = value
            t.boost = 1.0
            if positions:
                t.pos = start_pos
            if chars:
                t.startchar = start_char
                t.endchar = start_char + len(value)
            yield t
            return

        pos = start_pos
        for match in _TOKEN_PATTERN.finditer(value):
            run = match.group(0)
            start = match.start()
            if match.lastgroup == "cjk" and len(run) > 1:
                pieces = [(run[i : i + 2], start + i) for i in range(len(run) - 1)]
            else:
                pieces = [(run, start)]
            for text, offset in pieces:
                t.text = text
                t.boost = 1.0
                t.stopped = False
                if keeporiginal:
                    t.original = text
                if positions:
                    t.pos = pos
                if chars:
                    t.startchar = start_char + offset
                    t.endchar = start_char + offset + len(text)
                pos += 1
                yield t


def CJKAnalyzer(stoplist: Any = None, minsize: int = 1, maxsize: int | None = None) -> Analyzer:  # noqa: N802
    """Build an analyzer for text that mixes CJK and other scripts.

    Composes :class:`CJKBigramTokenizer` with a :class:`LowercaseFilter`
    (for the non-CJK words) and, when ``stoplist`` is given, a
    :class:`StopFilter`.

    Args:
        stoplist: Words to remove (for example English stop words), or None.
        minsize: Minimum token length kept by the stop filter. The default of
            1 keeps single CJK characters.
        maxsize: Maximum token length kept by the stop filter, or None.

    Returns:
        The composed analyzer.
    """
    chain = CJKBigramTokenizer() | LowercaseFilter()
    if stoplist is not None:
        chain = chain | StopFilter(stoplist=stoplist, minsize=minsize, maxsize=maxsize)
    return chain
