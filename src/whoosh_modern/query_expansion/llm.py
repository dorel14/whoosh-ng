"""LLM-backed query expander built on a plain callable protocol.

:class:`LLMExpander` asks any text generator for related search terms. The
generator is a callable ``prompt -> text`` (:class:`ExpansionGenerator`), so no
LLM SDK is needed here: wrap your client in a function. The protocol is
deliberately minimal, so a generator from another library (for example a
future ``libembedding-ng`` text generator) can implement it unchanged.

    >>> from whoosh_modern.query_expansion import LLMExpander
    >>> expander = LLMExpander(lambda prompt: "feline, kitten")
    >>> [t.term for t in expander.expand(["cat"])]
    ['feline', 'kitten']

The answer may be a JSON list, comma or newline separated terms, or a
numbered or bulleted list. A failing generator never breaks a search by
default (``on_error="ignore"``).

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import concurrent.futures
import importlib
import json
import logging
import re
import threading
import weakref
from collections import OrderedDict
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from .base import BaseExpander
from .explain import ExpandedTerm

if TYPE_CHECKING:
    from whoosh.searching import Searcher

__all__ = [
    "DEFAULT_PROMPT",
    "ExpansionGenerator",
    "LLMExpander",
    "parse_terms",
    "resolve_generator",
]

logger = logging.getLogger(__name__)

DEFAULT_PROMPT = (
    "You help a search engine. Give up to {max_terms} single words that are "
    "synonyms or closely related to this search query: {query}\n"
    "Answer only with a JSON list of strings."
)

_BULLET = re.compile(r"^\s*(?:[-*•]+|\d+\s*[.):])\s+")
_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_INVALID = object()
_PUNCT = " \t\"'`.,;:!?()[]{}<>"
_PLACEHOLDER = re.compile(r"\{(query|max_terms)\}")
#: Worker threads per expander for calls with a timeout.
_MAX_PENDING_CALLS = 4


@runtime_checkable
class ExpansionGenerator(Protocol):
    """Anything that turns a prompt into text.

    The expander builds the whole prompt, so the generator only has to send it
    to a model and return the answer. A sequence of strings is also accepted
    as an answer.
    """

    def __call__(self, prompt: str) -> str | Sequence[str]:
        """Generate the answer to ``prompt``.

        Args:
            prompt: The full prompt text.

        Returns:
            The raw answer, or already split terms.
        """
        ...


def _items(answer: str | bytes | Sequence[str]) -> list[str]:
    """Split a raw answer into candidate items."""
    if isinstance(answer, bytes | bytearray):
        answer = bytes(answer).decode("utf-8", "replace")
    if not isinstance(answer, str):
        # Only text items: None, numbers or nested data are not terms.
        return [x for x in answer if isinstance(x, str)]
    text = _FENCE.sub("", answer.strip()).strip()
    if text[:1] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            data = _INVALID
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), None)
        if isinstance(data, list):
            return [str(x) for x in data if isinstance(x, str | int | float)]
        if data is not _INVALID:
            return []  # valid JSON without a list of terms
    items: list[str] = []
    for line in text.splitlines():
        line = _BULLET.sub("", line).strip()
        # A line ending with a colon is an introduction ("Here are terms:").
        if not line or line.endswith(":"):
            continue
        items.extend(re.split(r"[,;]", line))
    return items


def parse_terms(
    answer: str | bytes | Sequence[str],
    *,
    lowercase: bool = True,
    max_length: int = 40,
    limit: int | None = None,
) -> list[str]:
    """Parse a generator answer into distinct single-word terms.

    Multi-word items are split into words because index terms are tokens.

    Args:
        answer: Raw text (JSON list, comma or newline separated, numbered or
            bulleted) or a sequence of strings.
        lowercase: Lowercase the terms.
        max_length: Drop words longer than this.
        limit: Stop once this many terms are collected (``None``: no limit),
            so a verbose answer costs no more than needed.

    Returns:
        Terms in answer order, without duplicates or empty items.
    """
    out: list[str] = []
    seen: set[str] = set()
    for item in _items(answer):
        for word in item.split():
            word = word.strip(_PUNCT)
            if lowercase:
                word = word.lower()
            if word and len(word) <= max_length and word not in seen:
                seen.add(word)
                out.append(word)
                if limit is not None and len(out) >= limit:
                    return out
    return out


def _shutdown_pool(pool: concurrent.futures.ThreadPoolExecutor, cancel: bool = True) -> None:
    """Shut ``pool`` down without waiting; ``cancel`` drops queued calls."""
    pool.shutdown(wait=False, cancel_futures=cancel)


def resolve_generator(path: str) -> ExpansionGenerator:
    """Import a generator from a ``"package.module:callable"`` path.

    Args:
        path: Module path, a colon, then the (possibly dotted) attribute name.

    Returns:
        The callable.

    Raises:
        ValueError: If the path is malformed, cannot be imported, or does not
            lead to a callable.
    """
    module_name, sep, attr = path.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"generator {path!r} must look like 'package.module:callable'")
    try:
        target = importlib.import_module(module_name)
        for part in attr.split("."):
            target = getattr(target, part)
    except Exception as exc:  # import-time code can raise anything
        raise ValueError(f"cannot resolve generator {path!r}: {exc}") from exc
    if not callable(target):
        raise ValueError(f"generator {path!r} is not callable")
    return target  # type: ignore[no-any-return]


class LLMExpander(BaseExpander):
    """Adds terms suggested by a text generator."""

    def __init__(
        self,
        generator: ExpansionGenerator,
        *,
        max_terms: int = 5,
        weight: float = 0.3,
        prompt: str = DEFAULT_PROMPT,
        on_error: Literal["ignore", "raise"] = "ignore",
        cache_size: int = 128,
        timeout: float | None = None,
        lowercase: bool = True,
        max_term_length: int = 40,
    ) -> None:
        """Initialize the expander.

        Args:
            generator: Callable ``prompt -> answer``.
            max_terms: Max terms kept (also given to the prompt).
            weight: Weight of every added term, in ``(0, 1]``.
            prompt: Template with ``{query}`` and ``{max_terms}`` placeholders.
            on_error: ``"ignore"`` logs a warning and adds nothing when the
                generator fails or times out; ``"raise"`` propagates.
            cache_size: Answers kept in an LRU cache keyed by
                ``(query, max_terms)``; ``0`` disables it.
            timeout: Seconds to wait for the generator (``None`` = no limit).
                A timed-out call keeps running in its thread.
            lowercase: Lowercase the added terms.
            max_term_length: Drop terms longer than this.

        Raises:
            TypeError: If ``generator`` is not callable.
            ValueError: If a numeric argument is out of range, ``on_error`` is
                unknown or the template has no ``{query}``.
        """
        if not callable(generator):
            raise TypeError("generator must be callable")
        if not 0 < weight <= 1:
            raise ValueError("weight must be in (0, 1]")
        if max_terms < 1:
            raise ValueError("max_terms must be >= 1")
        if cache_size < 0:
            raise ValueError("cache_size must be >= 0")
        if timeout is not None and timeout <= 0:
            raise ValueError("timeout must be > 0")
        if on_error not in ("ignore", "raise"):
            raise ValueError("on_error must be 'ignore' or 'raise'")
        if "{query}" not in prompt:
            raise ValueError("prompt must contain the {query} placeholder")
        self.generator = generator
        self.max_terms = max_terms
        self.weight = weight
        self.prompt = prompt
        self.on_error = on_error
        self.cache_size = cache_size
        self.timeout = timeout
        self.lowercase = lowercase
        self.max_term_length = max_term_length
        self._cache: OrderedDict[tuple[str, int], list[str]] = OrderedDict()
        self._lock = threading.Lock()
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None
        # detach() of the finalizer that shuts the pool down on collection.
        self._detach_pool_finalizer: Callable[[], object] | None = None

    def build_prompt(self, query: str) -> str:
        """Fill the prompt template.

        Args:
            query: The query text.

        Returns:
            The prompt sent to the generator.
        """
        # One pass: placeholder-like text inside the query is sent verbatim.
        values = {"query": query, "max_terms": str(self.max_terms)}
        return _PLACEHOLDER.sub(lambda m: values[m.group(1)], self.prompt)

    def close(self) -> None:
        """Stop the worker threads used for calls with a timeout.

        Calls already submitted, running or queued, still finish: their
        callers get their answer. The expander can be used again afterwards
        (a new pool starts on the next timed call).
        """
        with self._lock:
            pool, self._pool = self._pool, None
            detach, self._detach_pool_finalizer = self._detach_pool_finalizer, None
        if detach is not None:
            detach()
        if pool is not None:
            _shutdown_pool(pool, cancel=False)

    def __enter__(self) -> LLMExpander:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _call(self, prompt: str) -> str | Sequence[str]:
        if self.timeout is None:
            return self.generator(prompt)
        with self._lock:
            if self._pool is None:
                # One bounded pool per expander: calls that time out keep
                # running, but never more than _MAX_PENDING_CALLS at once.
                self._pool = concurrent.futures.ThreadPoolExecutor(
                    max_workers=_MAX_PENDING_CALLS, thread_name_prefix="llm-expander"
                )
                # Shut the pool down when the expander is garbage-collected.
                finalizer = weakref.finalize(self, _shutdown_pool, self._pool)
                self._detach_pool_finalizer = finalizer.detach
            # Submit under the lock: close() cannot shut this pool down
            # between taking it and submitting to it.
            future = self._pool.submit(self.generator, prompt)
        try:
            return future.result(timeout=self.timeout)
        except concurrent.futures.TimeoutError:
            raise TimeoutError(f"generator did not answer within {self.timeout}s") from None

    def _suggest(self, query: str) -> list[str]:
        key = (query, self.max_terms)
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                return hit
        try:
            answer = self._call(self.build_prompt(query))
            # Enough terms to keep max_terms after the original words go.
            suggested = parse_terms(
                answer,
                lowercase=self.lowercase,
                max_length=self.max_term_length,
                limit=self.max_terms + len(query.split()),
            )
        except Exception as exc:
            if self.on_error == "raise":
                raise
            logger.warning("LLM query expansion failed for %r: %s", query, exc)
            return []
        if self.cache_size:
            with self._lock:
                self._cache[key] = suggested
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
        return suggested

    def expand(
        self,
        terms: Sequence[str],
        *,
        searcher: Searcher | None = None,
        fieldname: str | None = None,
    ) -> list[ExpandedTerm]:
        """Ask the generator for terms related to the query.

        Args:
            terms: The original query terms, joined into the query text.
            searcher: Unused.
            fieldname: Unused.

        Returns:
            Added terms with source ``"llm"``, without the original terms.

        Raises:
            Exception: Whatever the generator raised, with ``on_error="raise"``.
        """
        query = " ".join(terms).strip()
        if not query:
            return []
        norm = (lambda s: s.lower()) if self.lowercase else (lambda s: s)
        originals = {norm(t) for t in terms}
        added = [t for t in self._suggest(query) if t not in originals]
        return [ExpandedTerm(t, self.weight, "llm") for t in added[: self.max_terms]]
