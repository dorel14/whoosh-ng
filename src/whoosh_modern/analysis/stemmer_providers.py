"""Stemmer provider plugin system for Whoosh-NG.

Provides:
- StemmerProvider protocol
- InternalStemmerProvider
- PyStemmerProvider
- SnowballStemmerProvider
- Auto-detection logic
- Compatibility validation

Usage:
    from whoosh_modern.analysis import get_stemmer, register_stemmer

    # Auto-detect best available stemmer
    stemfn = get_stemmer("auto", "english")
    analyzer = StemmingAnalyzer(stemfn=stemfn)

    # Explicit provider
    stemfn = get_stemmer("pystemmer", "english")
    analyzer = StemmingAnalyzer(stemfn=stemfn)

    # Register custom stemmer
    @register_stemmer("my_stemmer")
    class MyStemmer:
        def stem(self, word):
            return word.lower()

    analyzer = StemmingAnalyzer(stemmer="my_stemmer")

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol, cast, runtime_checkable

from whoosh.analysis.morph import (
    SNOWBALL_VERSION,
    PyStemmerFilter,
    stemmer_library_version,
    warn_if_stemmer_library_changed,
)
from whoosh.lang import stemmer_for_language
from whoosh.lang.porter import stem as porter_stem

logger = logging.getLogger(__name__)


@runtime_checkable
class StemmerProvider(Protocol):
    """Protocol for stemmer providers.

    A stemmer provider must implement ``stem`` and expose ``name``
    and ``language`` properties.
    """

    def stem(self, word: str) -> str:
        """Stem a single word.

        Args:
            word: The word to stem.

        Returns:
            The stemmed form of the word.
        """
        ...

    @property
    def name(self) -> str:
        """Return the stemmer name."""
        ...

    @property
    def language(self) -> str:
        """Return the language code."""
        ...


class InternalStemmerProvider:
    """Wrapper around Whoosh's internal stem function.

    Attributes:
        _language: The language code for this stemmer.
        _stem_fn: The resolved stem callable.
    """

    def __init__(self, language: str = "english") -> None:
        """Initialize the InternalStemmerProvider.

        Args:
            language: Language code for the stemmer (default: "english").
        """
        self._language = language
        # Pickled with the provider so an index keeps the Snowball port it was
        # built with (see whoosh.analysis.morph.SNOWBALL_VERSION).
        self._snowball_version = SNOWBALL_VERSION
        self._stem_fn = self._load_stem_fn(language)

    def __getstate__(self) -> dict[str, Any]:
        """Return the picklable state: the language and the Snowball version.

        The stem function is rebuilt on load. Pickling it would store a bound
        method, which the index's safe unpickler refuses.
        """
        return {"_language": self._language, "_snowball_version": self._snowball_version}

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Rebuild the stem function for the saved language and version."""
        if "_stem_fn" in state:
            # Pickled by an older version with the stemmer itself.
            self.__dict__.update(state)
            return
        self._language = state["_language"]
        self._snowball_version = state.get("_snowball_version", 1)
        self._stem_fn = self._load_stem_fn(self._language)

    def _load_stem_fn(self, language: str) -> Callable[[str], str]:
        """Load the appropriate stem function for the language.

        Delegates to :func:`whoosh.lang.stemmer_for_language`, which resolves
        the Snowball (or ISRI) stemmer matching the requested language. If no
        stemmer exists for that language, the English Porter stemmer is used
        as a fallback.

        Args:
            language: Language code or name (e.g. ``"fr"``, ``"french"``,
                ``"en"``, ``"en_porter"``).

        Returns:
            A callable that stems a single word.
        """
        try:
            return cast(
                Callable[[str], str],
                stemmer_for_language(language, snowball_version=self._snowball_version),
            )
        except Exception:  # NoStemmer and any lazy-import failure
            logger.warning("No stemmer available for %r, falling back to English Porter", language)
            return cast(Callable[[str], str], porter_stem)

    def stem(self, word: str) -> str:
        """Stem a word using the internal stemmer.

        Args:
            word: The word to stem.

        Returns:
            The stemmed word.
        """
        return self._stem_fn(word)

    @property
    def name(self) -> str:
        """Return the stemmer provider name ("internal")."""
        return "internal"

    @property
    def language(self) -> str:
        """Return the language code for this stemmer."""
        return self._language


class PyStemmerProvider:
    """Wrapper around Whoosh's cache-aware ``PyStemmerFilter``.

    Instead of re-implementing PyStemmer access, this provider reuses
    :class:`whoosh.analysis.morph.PyStemmerFilter`, which configures the
    ``Stemmer.Stemmer`` instance with an internal stem cache.

    Attributes:
        _language: The language code for this stemmer.
        _filter: The underlying ``PyStemmerFilter`` instance.
    """

    def __init__(self, language: str = "english", cachesize: int = 10000) -> None:
        """Initialize the PyStemmerProvider.

        Args:
            language: Language code for the stemmer (default: "english").
            cachesize: Maximum number of stemmed words cached by PyStemmer.

        Raises:
            ImportError: If PyStemmer is not installed.
        """
        self._language = language
        self._filter = self._load_filter(language, cachesize)

    def _load_filter(self, language: str, cachesize: int) -> PyStemmerFilter:
        """Build the cache-aware ``PyStemmerFilter`` for the given language.

        Args:
            language: Language code to load the stemmer for.
            cachesize: Maximum number of stemmed words to cache.

        Returns:
            A configured ``PyStemmerFilter`` instance.

        Raises:
            ImportError: If PyStemmer is not installed.
        """
        try:
            return PyStemmerFilter(lang=language, cachesize=cachesize)
        except ImportError:
            raise ImportError(
                "PyStemmer is not installed. Install it with: pip install whoosh-ng[fast-stemming]"
            ) from None

    def stem(self, word: str) -> str:
        """Stem a word using the cache-aware PyStemmer filter.

        Args:
            word: The word to stem.

        Returns:
            The stemmed word.
        """
        return cast(str, self._filter._stem(word))  # pyright: ignore[reportPrivateUsage]

    @property
    def name(self) -> str:
        """Return the stemmer provider name ("pystemmer")."""
        return "pystemmer"

    @property
    def language(self) -> str:
        """Return the language code for this stemmer."""
        return self._language


class SnowballStemmerProvider:
    """Stemmer from ``snowballstemmer``, the official pure-Python Snowball build.

    It follows the current reference algorithms (36 languages) without a C
    extension. The library version is pickled with the provider: when an index
    is opened with another installed version, a
    :class:`~whoosh.analysis.morph.StemmerVersionWarning` says that stems may
    differ until the index is rebuilt.

    Attributes:
        _language: The language name or code given to ``snowballstemmer``.
        _library_version: The ``snowballstemmer`` version the provider was
            created with.
        _stemmer: The underlying ``snowballstemmer`` stemmer (not pickled).
    """

    def __init__(self, language: str = "english") -> None:
        """Initialize the SnowballStemmerProvider.

        Args:
            language: Language name or ISO code, as ``snowballstemmer.algorithms()``
                lists them (default: "english").

        Raises:
            ImportError: If snowballstemmer is not installed.
            KeyError: If snowballstemmer has no stemmer for ``language``.
        """
        self._language = language
        self._library_version = stemmer_library_version("snowballstemmer")
        self._stemmer = self._load_stemmer(language)

    @staticmethod
    def _load_stemmer(language: str) -> Any:
        """Create the ``snowballstemmer`` stemmer for ``language``.

        Args:
            language: Language name or ISO code.

        Returns:
            A stemmer exposing ``stemWord``.

        Raises:
            ImportError: If snowballstemmer is not installed.
        """
        try:
            import snowballstemmer  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]
        except ImportError:
            raise ImportError(
                "snowballstemmer is not installed. Install it with: pip install whoosh-ng[snowball]"
            ) from None
        return snowballstemmer.stemmer(language)

    def __getstate__(self) -> dict[str, Any]:
        """Return the picklable state (the stemmer is rebuilt on load)."""
        return {"_language": self._language, "_library_version": self._library_version}

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Rebuild the stemmer and warn if the library version changed."""
        self._language = state["_language"]
        self._library_version = state.get("_library_version")
        self._stemmer = self._load_stemmer(self._language)
        warn_if_stemmer_library_changed("snowballstemmer", self._library_version)

    def stem(self, word: str) -> str:
        """Stem a word with snowballstemmer.

        Args:
            word: The word to stem.

        Returns:
            The stemmed word.
        """
        return cast(str, self._stemmer.stemWord(word))

    @property
    def name(self) -> str:
        """Return the stemmer provider name ("snowballstemmer")."""
        return "snowballstemmer"

    @property
    def language(self) -> str:
        """Return the language code for this stemmer."""
        return self._language


class IdentityStemmerProvider:
    """No-op stemmer for testing/compatibility.

    Always returns the input word unchanged.
    """

    def stem(self, word: str) -> str:
        """Return word unchanged.

        Args:
            word: The word to "stem".

        Returns:
            The word as-is.
        """
        return word

    @property
    def name(self) -> str:
        """Return the stemmer provider name ("identity")."""
        return "identity"

    @property
    def language(self) -> str:
        """Return the language code ("none")."""
        return "none"


_registry: dict[str, StemmerProvider] = {}


class ProviderStemFunction:
    """Picklable stem function that calls ``provider.stem``.

    ``StemFilter`` pickles its stem function into the index schema. A bound
    method such as ``provider.stem`` is refused by the index's safe unpickler,
    so analyzers built from a provider use this wrapper instead. A custom
    provider must live in a module registered with
    :func:`whoosh.util.safe_pickle.register_safe_module` to be reopened.

    Attributes:
        provider: The wrapped stemmer provider.
    """

    def __init__(self, provider: StemmerProvider) -> None:
        """Wrap ``provider``.

        Args:
            provider: Any object with a ``stem(word)`` method.
        """
        self.provider = provider

    def __call__(self, word: str) -> str:
        """Stem ``word`` with the wrapped provider.

        Args:
            word: The word to stem.

        Returns:
            The stemmed word.
        """
        return self.provider.stem(word)

    def _key(self) -> tuple[type, Any]:
        """Return the provider type and language, which define its stems."""
        return type(self.provider), getattr(self.provider, "language", None)

    def __eq__(self, other: object) -> bool:
        """Two wrappers are equal when they wrap the same kind of provider and language.

        This keeps a schema equal to its unpickled copy.
        """
        return isinstance(other, ProviderStemFunction) and other._key() == self._key()

    def __hash__(self) -> int:
        """Hash consistently with ``__eq__``."""
        return hash(self._key())


def register_stemmer(name: str) -> Callable:
    """Decorator to register a custom stemmer provider.

    Usage::

        @register_stemmer("my_stemmer")
        class MyStemmer:
            def stem(self, word):
                return word.lower()

    Args:
        name: The registry key under which to register the stemmer.

    Returns:
        A decorator that instantiates and registers the class, then
        returns the class unchanged.
    """

    def decorator(cls):
        _registry[name] = cls()
        return cls

    return decorator


def get_stemmer(
    backend: str = "auto",
    language: str = "english",
) -> StemmerProvider:
    """Get a stemmer provider by backend name.

    Args:
        backend: "auto", "internal", "pystemmer", "snowballstemmer", or a
            registered name.
        language: Language code for the stemmer.

    Returns:
        A ``StemmerProvider`` instance.

    Raises:
        ValueError: If ``backend`` is not a recognized stemmer name.
    """
    if backend == "auto":
        return _auto_detect(language)
    elif backend == "internal":
        return InternalStemmerProvider(language)
    elif backend == "pystemmer":
        return PyStemmerProvider(language)
    elif backend == "snowballstemmer":
        return SnowballStemmerProvider(language)
    elif backend in _registry:
        return _registry[backend]
    else:
        raise ValueError(f"Unknown stemmer backend: {backend}")


def _auto_detect(language: str = "english") -> StemmerProvider:
    """Auto-detect the best available stemmer.

    Priority:
    1. PyStemmer (fastest)
    2. Internal stemmer (fallback)

    Args:
        language: Language code for the stemmer.

    Returns:
        A ``StemmerProvider`` instance (PyStemmer if available, otherwise
        InternalStemmerProvider).
    """
    try:
        import Stemmer  # pyright: ignore[reportMissingImports]

        _ = Stemmer  # mark as used for type checkers
        logger.info(f"Auto-detected PyStemmer for {language}")
        return PyStemmerProvider(language)
    except ImportError:
        logger.info(f"PyStemmer not available, using internal stemmer for {language}")
        return InternalStemmerProvider(language)


def list_available_backends() -> dict[str, str]:
    """List available stemmer backends.

    Returns:
        A dict mapping backend name to availability status string
        ("available", "not installed", or "registered").
    """
    backends = {
        "internal": "available",
        "pystemmer": "available" if _is_pystemmer_available() else "not installed",
        "snowballstemmer": (
            "available" if _is_module_available("snowballstemmer") else "not installed"
        ),
    }
    backends.update({name: "registered" for name in _registry})
    return backends


def _is_module_available(module: str) -> bool:
    """Check whether ``module`` can be imported without importing it.

    Args:
        module: Top-level module name.

    Returns:
        True if the module is installed.
    """
    from importlib.util import find_spec

    return find_spec(module) is not None


def _is_pystemmer_available() -> bool:
    """Check if PyStemmer is available.

    Returns:
        True if PyStemmer can be imported, False otherwise.
    """
    try:
        import Stemmer  # pyright: ignore[reportMissingImports]

        _ = Stemmer  # mark as used for type checkers
        return True
    except ImportError:
        return False


def validate_stemmer_compatibility(
    provider: StemmerProvider,
    test_words: list[str],
) -> dict[str, Any]:
    """Validate stemmer compatibility with a list of test words.

    Args:
        provider: StemmerProvider to validate.
        test_words: List of words to test.

    Returns:
        A dict with compatibility report containing keys: ``provider``,
        ``language``, ``total_words``, ``successful``, ``failed``,
        and ``results``.
    """
    results = []
    for word in test_words:
        try:
            stemmed = provider.stem(word)
            results.append(
                {
                    "word": word,
                    "stemmed": stemmed,
                    "success": True,
                }
            )
        except Exception as e:
            results.append(
                {
                    "word": word,
                    "error": str(e),
                    "success": False,
                }
            )

    return {
        "provider": provider.name,
        "language": provider.language,
        "total_words": len(test_words),
        "successful": sum(1 for r in results if r["success"]),
        "failed": sum(1 for r in results if not r["success"]),
        "results": results,
    }
