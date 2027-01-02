"""Base class of the structured analyzers."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, ClassVar

from whoosh.analysis.acore import Token
from whoosh.analysis.analyzers import Analyzer
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

logger = logging.getLogger(__name__)

__all__ = ["MAX_LENGTH", "StructuredAnalyzer"]

#: Longest value analyzed; beyond it, the value is invalid and is not indexed.
MAX_LENGTH = 4096


class StructuredAnalyzer(Analyzer):
    """An analyzer for one type of identifier.

    A subclass sets :attr:`name` and overrides what it needs among
    :meth:`normalize`, :meth:`validate` and :meth:`extract`; each has a
    default. The rest, tokens included, is done here.

    **Terms.** A value gives its canonical form, and the components listed in
    :attr:`searchable`: an address is found by its domain. Terms are case
    folded, the canonical form keeps the case that matters. A *query* that is a
    complete identifier gives its canonical form only, so it does not find
    everything of the same domain; a part of one (a domain) is looked up as is.

    Args:
        components: Names of the components to index, instead of
            :attr:`searchable`. An empty list indexes the canonical form alone.
    """

    name: ClassVar[str] = ""
    version: ClassVar[str] = "1.0.0"
    #: Components indexed by default.
    searchable: ClassVar[tuple[str, ...]] = ()
    #: Component that groups values well in a facet (the domain of an address).
    facet: ClassVar[str] = ""
    #: Whether the identifier says something private (social security, bank
    #: account). Its components are not indexed unless asked for, it is not
    #: proposed by itself for an index, and no search finds it by a part.
    sensitive: ClassVar[bool] = False

    def __init__(self, *, components: Iterable[str] | None = None) -> None:
        self.components: tuple[str, ...] = (
            self.searchable if components is None else tuple(components)
        )

    # -- to override -----------------------------------------------------------

    def normalize(self, value: str) -> str:
        """Return the canonical form of ``value``; the trimmed value by default."""
        return value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the form of ``value``; not applicable by default."""
        return ValidationResult(ValidationStatus.NOT_APPLICABLE)

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the components of ``value``; none by default.

        A component is a string, a number, or a list of strings.
        """
        return {}

    def query_term(self, result: AnalysisResult) -> str:
        """Return the one term to look for, whether the query is complete or not."""
        return result.normalized

    def query_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Return the terms that a document must all hold; :meth:`query_term` by default."""
        return (self.query_term(result),)

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Return more terms to index, for other ways to write the identifier."""
        return ()

    # -- analysis --------------------------------------------------------------

    def analyze(self, value: str) -> AnalysisResult:
        """Return everything the analyzer knows about ``value``."""
        if len(value) > MAX_LENGTH:
            return AnalysisResult(value, value, ValidationResult.invalid("too_long"), self.name)
        return AnalysisResult(
            raw=value,
            normalized=self.normalize(value),
            validation=self.validate(value),
            identifier_type=self.name,
            components=self.extract(value),
        )

    def _terms(self, value: str, mode: str) -> Iterator[str]:
        """Yield the terms of ``value``, maybe several times."""
        if len(value) > MAX_LENGTH:
            return
        try:
            result = self.analyze(value)
            if mode == "query":
                yield from self.query_terms(result)
                return
            yield result.normalized
            yield from self.extra_terms(result)
            for name in self.components:
                part = result.components.get(name)
                if part is None:
                    continue
                for item in part if isinstance(part, list | tuple) else (part,):
                    yield str(item)
            if not result.validation.valid:
                yield value  # so that it is found as it was written
        except Exception as exc:  # a custom analyzer must not stop an indexing
            logger.warning("Analyzer %r failed: %s", self.name, type(exc).__name__)
            yield value

    def __call__(
        self,
        value: Any,
        positions: bool = False,
        chars: bool = False,
        keeporiginal: bool = False,
        removestops: bool = True,
        start_pos: int = 0,
        start_char: int = 0,
        mode: str = "",
        **kwargs: Any,
    ) -> Iterator[Token]:
        """Yield the terms of ``value``, all at one position.

        Args:
            value: The identifier, or a list of them.
            positions: Set the position of the tokens.
            chars: Set the character offsets: those of the component, or of
                the whole value for a canonical form written otherwise.
            keeporiginal: Keep the value in ``token.original``.
            removestops: Ignored, there is no stop word.
            start_pos: Position of the first value.
            start_char: Offset of the first value.
            mode: ``"query"`` for the text of a query.
            **kwargs: Set on the token.
        """
        token = Token(positions, chars, removestops=removestops, mode=mode, **kwargs)
        values = value if isinstance(value, list | tuple) else (value,)
        for pos, item in enumerate(values, start_pos):
            text = str(item)
            lowered = text.lower()
            seen = set()
            for term in self._terms(text, mode):
                folded = term.strip().casefold()
                if not folded or folded in seen:
                    continue
                seen.add(folded)
                token.text = folded
                token.boost = 1.0
                token.stopped = False
                if keeporiginal:
                    token.original = text
                if positions:
                    token.pos = pos
                if chars:
                    found = lowered.find(folded) if len(lowered) == len(text) else -1
                    first, length = (found, len(folded)) if found >= 0 else (0, len(text))
                    token.startchar = start_char + first
                    token.endchar = start_char + first + length
                yield token
            start_char += len(text) + 1

    def __getstate__(self) -> dict[str, Any]:
        """Keep the version with the index that stores the analyzer."""
        return {**self.__dict__, "_saved_version": self.version}

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Restore the analyzer; say so if its rules changed since."""
        state = dict(state)
        saved = str(state.pop("_saved_version", self.version))
        self.__dict__.update(state)
        if saved.split(".")[0] != self.version.split(".")[0]:
            logger.warning(
                "This index was made with analyzer %r %s, version %s is installed: "
                "rebuild the index if searches miss documents",
                self.name,
                saved,
                self.version,
            )

    def __repr__(self) -> str:
        options = ", ".join(f"{k}={v!r}" for k, v in sorted(self.__dict__.items()))
        return f"{type(self).__name__}({options})"
