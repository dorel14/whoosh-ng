"""Multi-language analyzer.

Author: dorel14
Version: 3.1.0
"""

from __future__ import annotations

from typing import Any

from whoosh_modern.linguistics.stemmers import (
    EnglishAnalyzer,
    FrenchAnalyzer,
    GermanAnalyzer,
    ItalianAnalyzer,
    SpanishAnalyzer,
)


class _CJKLanguageAnalyzer:
    """Analyzer for ``zh``, ``ja`` or ``ko``, built on first use.

    Uses the dictionary segmenter of the language when its library is
    installed (``whoosh-ng[chinese]``, ``[japanese]``, ``[korean]``), and the
    dictionary-free :func:`~whoosh.analysis.cjk.CJKAnalyzer` otherwise.
    """

    _SEGMENTERS: dict[str, tuple[str, str]] = {
        "zh": ("jieba", "ChineseAnalyzer"),
        "ja": ("janome", "JapaneseAnalyzer"),
        "ko": ("kiwipiepy", "KoreanAnalyzer"),
    }

    def __init__(self, lang: str) -> None:
        self.lang = lang
        self._analyzer: Any = None

    def build(self) -> Any:
        """Return the analyzer, building it on the first call."""
        if self._analyzer is None:
            import importlib.util

            from whoosh.analysis import segmenters
            from whoosh.analysis.cjk import CJKAnalyzer

            module, factory = self._SEGMENTERS[self.lang]
            if importlib.util.find_spec(module) is not None:
                self._analyzer = getattr(segmenters, factory)()
            else:
                self._analyzer = CJKAnalyzer()
        return self._analyzer

    def __call__(self, text: str, **kwargs: Any) -> Any:
        return self.build()(text, **kwargs)


_LANG_ALIASES: dict[str, Any] = {
    "fr": FrenchAnalyzer,
    "en": EnglishAnalyzer,
    "de": GermanAnalyzer,
    "es": SpanishAnalyzer,
    "it": ItalianAnalyzer,
    "zh": _CJKLanguageAnalyzer("zh"),
    "ja": _CJKLanguageAnalyzer("ja"),
    "ko": _CJKLanguageAnalyzer("ko"),
}


class MultiLanguageAnalyzer:
    """Analyzer that applies multiple language analyzers.

    Args:
        languages: List of language codes to support.
    """

    def __init__(self, languages: list[str] | None = None) -> None:
        self._languages = languages or ["fr", "en", "de", "es", "it"]
        unsupported = [lang for lang in self._languages if lang not in _LANG_ALIASES]
        if unsupported:
            supported = ", ".join(sorted(_LANG_ALIASES))
            msg = f"Unsupported language(s): {unsupported}. Supported languages are: {supported}."
            raise ValueError(msg)
        self._analyzers = [_LANG_ALIASES[lang] for lang in self._languages]

    def __call__(self, text: str, **kwargs: Any) -> Any:
        """Analyze text with all configured language analyzers.

        Args:
            text: Input text.
            **kwargs: Whoosh options (``mode``, ``positions``, ``chars``...)
                forwarded to each analyzer.

        Returns:
            Combined token stream from all analyzers.
        """
        tokens: list[Any] = []
        for analyzer in self._analyzers:
            # Whoosh tokenizers reuse one Token object: copy each one.
            tokens.extend(token.copy() for token in analyzer(text, **kwargs))
        return tokens


__all__ = ["MultiLanguageAnalyzer"]
