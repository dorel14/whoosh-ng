"""Tests for stemming-library version tracking and the snowballstemmer backend.

PyStemmerFilter and SnowballStemmerProvider pickle the version of their
library with the index schema. Opening an index with another installed
version warns that stems may differ.
"""

from __future__ import annotations

import pickle
import warnings

import pytest

from whoosh.analysis.morph import (
    StemmerVersionWarning,
    stemmer_library_version,
    warn_if_stemmer_library_changed,
)


def _no_version_warning(func):
    """Call ``func`` and fail if it raises a StemmerVersionWarning."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", StemmerVersionWarning)
        return func()


# --- helpers -----------------------------------------------------------------


def test_library_version_of_missing_distribution_is_none() -> None:
    """An unknown distribution has no version."""
    assert stemmer_library_version("no-such-distribution-whoosh-ng") is None


def test_warn_only_when_both_versions_known_and_different() -> None:
    """No warning for an old pickle (None) or an unknown installed version."""
    _no_version_warning(lambda: warn_if_stemmer_library_changed("pytest", None))
    _no_version_warning(
        lambda: warn_if_stemmer_library_changed("pytest", stemmer_library_version("pytest"))
    )
    _no_version_warning(lambda: warn_if_stemmer_library_changed("no-such-dist-xyz", "1.0"))
    with pytest.warns(StemmerVersionWarning, match=r"built with pytest 0\.0\.1"):
        warn_if_stemmer_library_changed("pytest", "0.0.1")


# --- PyStemmerFilter -----------------------------------------------------------


def test_pystemmer_filter_records_and_checks_version() -> None:
    """The filter pickles the PyStemmer version and warns when it changed."""
    pytest.importorskip("Stemmer")
    from whoosh.analysis import PyStemmerFilter

    filt = PyStemmerFilter("english")
    assert filt.library_version == stemmer_library_version("PyStemmer")

    same = _no_version_warning(lambda: pickle.loads(pickle.dumps(filt)))
    assert same._stem("running") == "run"

    filt.library_version = "0.0.1"
    with pytest.warns(StemmerVersionWarning, match="PyStemmer 0.0.1"):
        changed = pickle.loads(pickle.dumps(filt))
    assert changed.library_version == "0.0.1"  # kept until the index is rebuilt


def test_pystemmer_filter_pickled_before_versions_does_not_warn() -> None:
    """A filter saved before versions were recorded loads silently."""
    pytest.importorskip("Stemmer")
    from whoosh.analysis import PyStemmerFilter

    state = PyStemmerFilter("english").__getstate__()
    del state["library_version"]
    old = PyStemmerFilter.__new__(PyStemmerFilter)
    _no_version_warning(lambda: old.__setstate__(state))
    assert old.library_version is None
    assert old._stem("running") == "run"


# --- SnowballStemmerProvider ---------------------------------------------------


def test_snowball_provider_stems_like_the_reference() -> None:
    """snowballstemmer follows the reference algorithm, like PyStemmer."""
    pytest.importorskip("snowballstemmer")
    from whoosh_modern.analysis import SnowballStemmerProvider, get_stemmer

    provider = get_stemmer("snowballstemmer", "english")
    assert isinstance(provider, SnowballStemmerProvider)
    assert provider.name == "snowballstemmer"
    assert provider.language == "english"
    assert provider.stem("realization") == "realiz"
    assert SnowballStemmerProvider("fr").stem("chevaux") == "cheval"


def test_snowball_provider_pickle_and_version_warning() -> None:
    """The provider rebuilds its stemmer on load and checks the version."""
    pytest.importorskip("snowballstemmer")
    from whoosh_modern.analysis import SnowballStemmerProvider

    provider = SnowballStemmerProvider("english")
    assert provider._library_version == stemmer_library_version("snowballstemmer")
    assert set(provider.__getstate__()) == {"_language", "_library_version"}

    loaded = _no_version_warning(lambda: pickle.loads(pickle.dumps(provider)))
    assert loaded.stem("running") == "run"

    provider._library_version = "0.0.1"
    with pytest.warns(StemmerVersionWarning, match="snowballstemmer 0.0.1"):
        pickle.loads(pickle.dumps(provider))


def test_snowball_provider_missing_library(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without snowballstemmer the provider says which extra to install."""
    import sys

    from whoosh_modern.analysis import SnowballStemmerProvider

    monkeypatch.setitem(sys.modules, "snowballstemmer", None)
    with pytest.raises(ImportError, match=r"whoosh-ng\[snowball\]"):
        SnowballStemmerProvider("english")


def test_list_available_backends_reports_snowballstemmer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The backend list reports snowballstemmer as available or not."""
    import importlib.util

    from whoosh_modern.analysis import list_available_backends

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    assert list_available_backends()["snowballstemmer"] == "available"
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert list_available_backends()["snowballstemmer"] == "not installed"


def test_index_with_snowballstemmer_analyzer_round_trip() -> None:
    """An index built with the snowballstemmer backend reopens and matches."""
    pytest.importorskip("snowballstemmer")
    from whoosh import fields
    from whoosh.filedb.filestore import RamStorage
    from whoosh.qparser import QueryParser
    from whoosh_modern.analysis import StemmingAnalyzer

    storage = RamStorage()
    schema = fields.Schema(body=fields.TEXT(analyzer=StemmingAnalyzer(stemmer="snowballstemmer")))
    ix = storage.create_index(schema)
    with ix.writer() as writer:
        writer.add_document(body="realization of running")

    reopened = _no_version_warning(storage.open_index)
    with reopened.searcher() as searcher:
        assert b"realiz" in list(searcher.lexicon("body"))
        query = QueryParser("body", reopened.schema).parse("realizations")
        assert len(searcher.search(query)) == 1


# --- Modern StemmingAnalyzer in an index schema --------------------------------


@pytest.mark.parametrize("backend", ["internal", "pystemmer", "snowballstemmer", "auto"])
def test_modern_stemming_analyzer_index_reopens(backend: str) -> None:
    """The schema pickles a ProviderStemFunction, which the safe unpickler accepts.

    Before, the analyzer stored the bound method ``provider.stem`` and reopening
    the index raised UnsafePickleError.
    """
    if backend == "pystemmer":
        pytest.importorskip("Stemmer")
    if backend == "snowballstemmer":
        pytest.importorskip("snowballstemmer")
    from whoosh import fields
    from whoosh.filedb.filestore import RamStorage
    from whoosh_modern.analysis import StemmingAnalyzer

    storage = RamStorage()
    schema = fields.Schema(body=fields.TEXT(analyzer=StemmingAnalyzer(stemmer=backend)))
    ix = storage.create_index(schema)
    with ix.writer() as writer:
        writer.add_document(body="running")

    reopened = storage.open_index()
    assert reopened.schema == schema
    with reopened.searcher() as searcher:
        assert list(searcher.lexicon("body")) == [b"run"]


def test_internal_provider_pickles_language_and_snowball_version() -> None:
    """The internal provider stores its language and Snowball version only."""
    from whoosh.analysis.morph import SNOWBALL_VERSION
    from whoosh_modern.analysis import InternalStemmerProvider

    provider = InternalStemmerProvider("finnish")
    assert provider.__getstate__() == {
        "_language": "finnish",
        "_snowball_version": SNOWBALL_VERSION,
    }

    state = provider.__getstate__()
    state["_snowball_version"] = 2  # saved before the Finnish port changed
    old = InternalStemmerProvider.__new__(InternalStemmerProvider)
    old.__setstate__(state)
    assert old.stem("bamylh\xf6n") == "bamylh\xf6n"
    assert provider.stem("bamylh\xf6n") == "bamylh\xf6"


def test_internal_provider_old_state_with_stem_function() -> None:
    """A provider pickled with its stem function (older format) still works."""
    from whoosh.lang import stemmer_for_language
    from whoosh_modern.analysis import InternalStemmerProvider

    old = InternalStemmerProvider.__new__(InternalStemmerProvider)
    old.__setstate__({"_language": "english", "_stem_fn": stemmer_for_language("en")})
    assert old.stem("running") == "run"


def test_provider_stem_function_equality() -> None:
    """Wrappers compare by provider type and language."""
    from whoosh_modern.analysis import (
        IdentityStemmerProvider,
        InternalStemmerProvider,
        ProviderStemFunction,
    )

    en = ProviderStemFunction(InternalStemmerProvider("english"))
    assert en == ProviderStemFunction(InternalStemmerProvider("english"))
    assert hash(en) == hash(ProviderStemFunction(InternalStemmerProvider("english")))
    assert en != ProviderStemFunction(InternalStemmerProvider("french"))
    assert en != ProviderStemFunction(IdentityStemmerProvider())
    assert en != "english"
    assert en("running") == "run"


class _UpperStemmer:
    """Custom provider used to test reopening with register_safe_module."""

    language = "any"

    def stem(self, word: str) -> str:
        return word.upper()


def test_custom_provider_needs_register_safe_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom provider reopens only once its module is registered as safe."""
    from whoosh import fields
    from whoosh.filedb.filestore import RamStorage
    from whoosh.util import safe_pickle
    from whoosh.util.safe_pickle import UnsafePickleError, register_safe_module
    from whoosh_modern.analysis import StemmingAnalyzer

    monkeypatch.setattr(safe_pickle, "_SAFE_PREFIXES", list(safe_pickle._SAFE_PREFIXES))
    storage = RamStorage()
    schema = fields.Schema(body=fields.TEXT(analyzer=StemmingAnalyzer(stemmer=_UpperStemmer())))
    ix = storage.create_index(schema)
    with ix.writer() as writer:
        writer.add_document(body="running")

    with pytest.raises(UnsafePickleError):
        storage.open_index()

    register_safe_module(_UpperStemmer.__module__)
    with storage.open_index().searcher() as searcher:
        assert list(searcher.lexicon("body")) == [b"RUNNING"]
