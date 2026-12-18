"""Dictionary segmenters for Chinese, Japanese and Korean.

:class:`~whoosh.analysis.cjk.CJKBigramTokenizer` needs no dictionary but
indexes every pair of characters. These tokenizers cut text into real words
with an optional library and its dictionary, which gives better precision:

- :class:`JiebaTokenizer` (Chinese, ``pip install whoosh-ng[chinese]``),
- :class:`JanomeTokenizer` (Japanese, pure Python, ``whoosh-ng[japanese]``),
- :class:`KiwiTokenizer` (Korean, ``whoosh-ng[korean]``).

The library is imported on first use, never when this module loads. Each
tokenizer records the version of its library (and dictionary) when it is
created; that version is saved with the schema. A different version when the
index is opened again raises :class:`SegmenterVersionWarning`, because a new
dictionary can cut words differently than the indexed terms.
"""

from __future__ import annotations

import logging
import warnings
from collections.abc import Iterable, Iterator
from typing import Any, ClassVar

from whoosh.analysis.acore import Token
from whoosh.analysis.analyzers import Analyzer
from whoosh.analysis.filters import LowercaseFilter, StopFilter
from whoosh.analysis.morph import stemmer_library_version
from whoosh.analysis.tokenizers import Tokenizer

__all__ = [
    "ChineseAnalyzer",
    "JanomeTokenizer",
    "JapaneseAnalyzer",
    "JiebaTokenizer",
    "KiwiTokenizer",
    "KoreanAnalyzer",
    "SegmenterVersionWarning",
]


class SegmenterVersionWarning(UserWarning):
    """The segmentation library differs from the one an index was built with.

    A new library or dictionary version may cut some words differently, so
    queries can miss documents indexed with the old segmentation until the
    index is rebuilt.
    """


class DictionarySegmenter(Tokenizer):
    """Base class of the dictionary tokenizers.

    Subclasses set :attr:`distributions` and implement :meth:`_load` and
    :meth:`_segments`.
    """

    #: Distributions whose versions are recorded: the library first, then
    #: its dictionary when it ships separately.
    distributions: ClassVar[tuple[str, ...]] = ()
    #: Name of the extra that installs the library.
    extra: ClassVar[str] = ""

    def __init__(self) -> None:
        self.library_versions = {d: stemmer_library_version(d) for d in self.distributions}
        self._engine: Any = None

    def _options(self) -> dict[str, Any]:
        """Return the options that change the tokens (compared by ``==``)."""
        return {k: v for k, v in self.__dict__.items() if k not in ("_engine", "library_versions")}

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, DictionarySegmenter)
            and self.__class__ is other.__class__
            and self._options() == other._options()
        )

    def __hash__(self) -> int:
        return hash((self.__class__, tuple(sorted(self._options().items()))))

    def __repr__(self) -> str:
        options = ", ".join(f"{k}={v!r}" for k, v in self._options().items())
        return f"{self.__class__.__name__}({options})"

    def __getstate__(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "_engine"}

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        self._engine = None
        saved = state.get("library_versions") or {}
        for dist, version in saved.items():
            current = stemmer_library_version(dist)
            if version is not None and current is not None and version != current:
                warnings.warn(
                    f"This index was built with {dist} {version} but {dist} {current} "
                    "is installed: some words may now be segmented differently. "
                    "Rebuild the index to use the new segmentation everywhere.",
                    SegmenterVersionWarning,
                    stacklevel=3,
                )

    def engine(self) -> Any:
        """Return the library's segmenter, importing the library on first use.

        Raises:
            ImportError: If the library is not installed.
        """
        if self._engine is None:
            try:
                self._engine = self._load()
            except ImportError as exc:
                raise ImportError(
                    f"{self.__class__.__name__} needs {self.distributions[0]}: "
                    f"pip install whoosh-ng[{self.extra}]"
                ) from exc
        return self._engine

    def _load(self) -> Any:
        raise NotImplementedError

    def _segments(self, value: str) -> Iterable[tuple[str, int]]:
        """Yield ``(word, offset)`` pairs in text order."""
        raise NotImplementedError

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
        """Yield one token per word; spaces and punctuation are dropped.

        Args:
            value: The text to tokenize.
            positions: Record token positions.
            chars: Record character offsets.
            keeporiginal: Store the token text in ``Token.original``.
            removestops: Passed to the token for stop filters.
            start_pos: Position of the first token.
            start_char: Offset of the first character.
            tokenize: If False, yield ``value`` as a single token.
            mode: ``"index"`` or ``"query"``.
            **kwargs: Extra attributes for the token.

        Yields:
            One reused :class:`~whoosh.analysis.acore.Token` per word.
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
        for text, offset in self._segments(value):
            if not any(ch.isalnum() for ch in text):
                continue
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


class JiebaTokenizer(DictionarySegmenter):
    """Chinese words with ``jieba``.

    Args:
        search: Also yield the shorter words inside long ones ("中华人民共和国"
            also gives "中华", "人民", "共和国"...), which improves recall.
        hmm: Let jieba guess words missing from its dictionary.
    """

    distributions = ("jieba",)
    extra = "chinese"

    def __init__(self, search: bool = True, hmm: bool = True) -> None:
        self.search = search
        self.hmm = hmm
        super().__init__()

    def _load(self) -> Any:
        with warnings.catch_warnings():
            # jieba 0.42 has invalid escape sequences in its regexes.
            warnings.simplefilter("ignore", SyntaxWarning)
            import jieba  # type: ignore[import-not-found]
        jieba.setLogLevel(logging.WARNING)
        return jieba.Tokenizer()

    def _segments(self, value: str) -> Iterable[tuple[str, int]]:
        mode = "search" if self.search else "default"
        for word, start, _end in self.engine().tokenize(value, mode=mode, HMM=self.hmm):
            yield word, start


class JanomeTokenizer(DictionarySegmenter):
    """Japanese words with ``janome`` (pure Python, dictionary included).

    Args:
        base_form: Index the dictionary form of conjugated words ("食べた"
            gives "食べる"), so all forms of a verb match.
    """

    distributions = ("janome",)
    extra = "japanese"

    def __init__(self, base_form: bool = False) -> None:
        self.base_form = base_form
        super().__init__()

    def _load(self) -> Any:
        from janome.tokenizer import Tokenizer as JTokenizer  # type: ignore[import-not-found]

        return JTokenizer()

    def _segments(self, value: str) -> Iterable[tuple[str, int]]:
        offset = 0
        for token in self.engine().tokenize(value):
            surface = token.surface
            found = value.find(surface, offset)
            start = found if found >= 0 else offset
            offset = start + len(surface)
            text = surface
            if self.base_form and token.base_form not in ("", "*"):
                text = token.base_form
            yield text, start


class KiwiTokenizer(DictionarySegmenter):
    """Korean morphemes with ``kiwipiepy`` and its model.

    Args:
        content_only: Keep only content morphemes (nouns, verbs, adjectives,
            adverbs, foreign words, numbers) and drop particles and endings,
            which carry little meaning for search.
    """

    distributions = ("kiwipiepy", "kiwipiepy_model")
    extra = "korean"

    #: Kiwi tag prefixes kept by ``content_only``.
    CONTENT_TAGS: ClassVar[tuple[str, ...]] = (
        "NN",
        "NR",
        "NP",
        "VV",
        "VA",
        "XR",
        "SL",
        "SN",
        "MAG",
        "SH",
    )

    def __init__(self, content_only: bool = True) -> None:
        self.content_only = content_only
        super().__init__()

    def _load(self) -> Any:
        from kiwipiepy import Kiwi  # type: ignore[import-not-found]

        return Kiwi()

    def _segments(self, value: str) -> Iterable[tuple[str, int]]:
        for token in self.engine().tokenize(value):
            tag = str(token.tag)
            if self.content_only and not tag.startswith(self.CONTENT_TAGS):
                continue
            yield token.form, token.start


def _analyzer(tokenizer: Tokenizer, stoplist: Any) -> Analyzer:
    chain = tokenizer | LowercaseFilter()
    if stoplist is not None:
        chain = chain | StopFilter(stoplist=stoplist, minsize=1)
    return chain


def ChineseAnalyzer(search: bool = True, stoplist: Any = None) -> Analyzer:  # noqa: N802
    """Build an analyzer for Chinese: :class:`JiebaTokenizer` + lowercase.

    Args:
        search: See :class:`JiebaTokenizer`.
        stoplist: Words to remove, or None.

    Returns:
        The composed analyzer.
    """
    return _analyzer(JiebaTokenizer(search=search), stoplist)


def JapaneseAnalyzer(base_form: bool = False, stoplist: Any = None) -> Analyzer:  # noqa: N802
    """Build an analyzer for Japanese: :class:`JanomeTokenizer` + lowercase.

    Args:
        base_form: See :class:`JanomeTokenizer`.
        stoplist: Words to remove, or None.

    Returns:
        The composed analyzer.
    """
    return _analyzer(JanomeTokenizer(base_form=base_form), stoplist)


def KoreanAnalyzer(content_only: bool = True, stoplist: Any = None) -> Analyzer:  # noqa: N802
    """Build an analyzer for Korean: :class:`KiwiTokenizer` + lowercase.

    Args:
        content_only: See :class:`KiwiTokenizer`.
        stoplist: Words to remove, or None.

    Returns:
        The composed analyzer.
    """
    return _analyzer(KiwiTokenizer(content_only=content_only), stoplist)
