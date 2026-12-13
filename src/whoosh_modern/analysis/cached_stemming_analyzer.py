"""Cached stemming analyzer with LRU cache.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

from typing import Any


class CachedStemmingAnalyzer:
    """Analyzer wrapper with result cache.

    Caches analysis results per input text to avoid redundant processing
    of the same text by the underlying analyzer.

    Args:
        analyzer: The underlying analyzer to wrap.
        cache_size: Maximum number of cached analysis results.
    """

    def __init__(self, analyzer: Any = None, cache_size: int = 50000) -> None:
        self._analyzer = analyzer
        self._cache_size = cache_size
        self._cache: dict[str, list[str]] = {}

    def __call__(self, text: str, **kwargs: Any) -> Any:
        """Analyze text with cached results.

        A plain ``analyzer(text)`` call returns cached token strings. When
        Whoosh passes options (``mode``, ``positions``, ``chars``,
        ``removestops``...), the cache is bypassed and the wrapped analyzer's
        token stream is returned, since the output depends on those options
        and Whoosh needs ``Token`` objects.

        Args:
            text: Input text.
            **kwargs: Options forwarded to the wrapped analyzer.

        Returns:
            List of analyzed token strings, or the token stream when options
            are given.
        """
        if self._analyzer is None:
            return []
        if kwargs:
            return self._analyzer(text, **kwargs)
        if text in self._cache:
            return self._cache[text]
        # Whoosh tokenizers reuse one Token object: read each text as it is
        # yielded (list() first would keep N references to the last token).
        result = [token.text for token in self._analyzer(text)]
        self._cache[text] = result
        if len(self._cache) > self._cache_size:
            self._cache.pop(next(iter(self._cache)))
        return result


__all__ = ["CachedStemmingAnalyzer"]
