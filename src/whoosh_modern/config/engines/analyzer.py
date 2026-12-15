"""Engine for building per-field analyzers from ``WhooshNGConfig.fields``.

A text field gets a language-aware analyzer when its configuration asks for
stemming or stop words: ``RegexTokenizer | LowercaseFilter``, then a
``StopFilter`` for the field's language, then a stemmer for that language
that applies the dictionary stem overrides first.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from whoosh.analysis import LowercaseFilter, RegexTokenizer, StopFilter
from whoosh.lang import has_stemmer, has_stopwords
from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.linguistics.dictionary_stem_override import OverrideStemFilter

#: Language used when a field asks for stemming without a usable language.
DEFAULT_LANGUAGE = "en"


class AnalyzerEngine:
    """Build per-field analyzers from ``WhooshNGConfig.fields``.

    Attributes:
        _config: The merged application configuration.
        _overrides: Stem overrides applied to every stemmed field (a field's
            own ``dictionary_stem_overrides`` win).
    """

    def __init__(
        self, config: WhooshNGConfig, stem_overrides: Mapping[str, str] | None = None
    ) -> None:
        """Initialize the engine with a merged configuration.

        Args:
            config: Merged Whoosh-NG configuration.
            stem_overrides: Optional word -> stem mapping applied to every
                stemmed field, before the field's own overrides.
        """
        self._config = config
        self._overrides = dict(stem_overrides or {})

    def build(self) -> dict[str, Any]:
        """Build an analyzer mapping from the configured fields.

        Returns:
            Field name -> analyzer, or None where the field type's default
            analyzer applies.
        """
        return {
            name: self.analyzer_for(field_config)
            for name, field_config in self._config.fields.items()
        }

    def language_for(self, field_config: Any) -> str:
        """Return the language a field is analyzed in.

        Args:
            field_config: Field configuration model.

        Returns:
            The field's language; for ``None`` or ``"auto"``, the
            configuration's ``languages.default``, else ``"en"``.
        """
        language = field_config.language
        if language in (None, "auto"):
            language = self._config.languages.get("default") or DEFAULT_LANGUAGE
        return str(language)

    def analyzer_for(self, field_config: Any) -> Any:
        """Build the analyzer of one field configuration.

        Args:
            field_config: Field configuration model.

        Returns:
            An analyzer, or None when the field asks for neither stemming
            nor stop words.

        Raises:
            ValueError: If stemming is asked for a language without a
                stemmer.
        """
        if not field_config.stemming and not field_config.stopwords:
            return None

        language = self.language_for(field_config)
        chain = RegexTokenizer() | LowercaseFilter()
        if field_config.stopwords:
            chain = chain | (StopFilter(lang=language) if has_stopwords(language) else StopFilter())
        if field_config.stemming:
            if not has_stemmer(language):
                raise ValueError(f"no stemmer for language {language!r}")
            merged = {**self._overrides, **field_config.dictionary_stem_overrides}
            # The chain lowercases tokens first: match keys case-insensitively.
            overrides = {word.lower(): stem for word, stem in merged.items()}
            chain = chain | OverrideStemFilter(lang=language, overrides=overrides)
        return chain
