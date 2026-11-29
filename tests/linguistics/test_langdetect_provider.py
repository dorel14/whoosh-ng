"""Tests for the optional langdetect-based language detector.

Covers :class:`whoosh_modern.linguistics.detection.langdetect_provider.LangDetectProvider`.
The underlying ``langdetect`` module is replaced with a stub so results are
deterministic; one smoke test exercises the real library when it is installed.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from whoosh_modern.linguistics.detection.langdetect_provider import LangDetectProvider


class StubLangDetectError(Exception):
    """Stand-in for ``langdetect.lang_detect_exception.StubLangDetectError``."""


def _install_stub(
    monkeypatch: pytest.MonkeyPatch,
    result: Any = None,
    error: Exception | None = None,
) -> dict[str, Any]:
    """Install a fake ``langdetect`` module and record calls to ``detect_langs``."""
    calls: dict[str, Any] = {}

    def detect_langs(text: str, **kwargs: Any) -> Any:
        calls["text"] = text
        calls["kwargs"] = kwargs
        if error is not None:
            raise error
        return result

    factory = SimpleNamespace(seed=None)
    calls["factory"] = factory
    monkeypatch.setitem(
        sys.modules,
        "langdetect",
        SimpleNamespace(detect_langs=detect_langs, DetectorFactory=factory),
    )
    monkeypatch.setitem(
        sys.modules,
        "langdetect.lang_detect_exception",
        SimpleNamespace(LangDetectException=StubLangDetectError),
    )
    return calls


def _lang(code: str, prob: float) -> SimpleNamespace:
    return SimpleNamespace(lang=code, prob=prob)


class TestConstruction:
    def test_seed_sets_detector_factory(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = _install_stub(monkeypatch, result=[])
        LangDetectProvider(seed=42)
        assert calls["factory"].seed == 42

    def test_no_seed_leaves_detector_factory_untouched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _install_stub(monkeypatch, result=[])
        LangDetectProvider()
        assert calls["factory"].seed is None

    def test_unknown_kwarg_raises_type_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_stub(monkeypatch, result=[])
        with pytest.raises(TypeError):
            LangDetectProvider(bogus=1)  # type: ignore[call-arg]

    def test_raises_clear_import_error_when_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "langdetect", None)
        with pytest.raises(ImportError, match="langdetect is required") as excinfo:
            LangDetectProvider()
        assert "whoosh-ng[language-detection]" in str(excinfo.value)
        assert excinfo.value.__cause__ is not None


class TestDetect:
    def test_returns_top_language_code(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = _install_stub(monkeypatch, result=[_lang("fr", 0.99), _lang("en", 0.01)])
        assert LangDetectProvider().detect("Bonjour le monde") == "fr"
        assert calls["text"] == "Bonjour le monde"

    def test_returns_first_entry_regardless_of_probability(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Default min_confidence=0.0: a low-probability guess is still returned.
        _install_stub(monkeypatch, result=[_lang("de", 0.31), _lang("nl", 0.30)])
        assert LangDetectProvider().detect("ambiguous") == "de"

    def test_empty_detection_result_returns_empty_string(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install_stub(monkeypatch, result=[])
        assert LangDetectProvider().detect("12345") == ""

    def test_library_exception_propagates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_stub(monkeypatch, error=RuntimeError("detector failed"))
        with pytest.raises(RuntimeError, match="detector failed"):
            LangDetectProvider().detect("text")

    @pytest.mark.parametrize("text", ["", "   ", "\n\t "])
    def test_blank_text_returns_empty_string(
        self, monkeypatch: pytest.MonkeyPatch, text: str
    ) -> None:
        calls = _install_stub(monkeypatch, result=[_lang("fr", 1.0)])
        assert LangDetectProvider().detect(text) == ""
        assert "text" not in calls

    def test_featureless_text_returns_empty_string(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_stub(monkeypatch, error=StubLangDetectError("No features in text."))
        assert LangDetectProvider().detect("12345 !!!") == ""

    def test_real_library_empty_text_returns_empty_string(self) -> None:
        pytest.importorskip("langdetect")
        assert LangDetectProvider().detect("") == ""

    def test_min_confidence_below_threshold_returns_empty_string(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install_stub(monkeypatch, result=[_lang("de", 0.31), _lang("nl", 0.30)])
        assert LangDetectProvider(min_confidence=0.5).detect("ambiguous") == ""

    def test_min_confidence_at_threshold_returns_code(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install_stub(monkeypatch, result=[_lang("de", 0.5)])
        assert LangDetectProvider(min_confidence=0.5).detect("ambiguous") == "de"

    def test_real_library_detects_french(self) -> None:
        langdetect = pytest.importorskip("langdetect")
        langdetect.DetectorFactory.seed = 0
        text = "Bonjour, comment allez-vous aujourd'hui ? Le temps est tres beau."
        assert LangDetectProvider().detect(text) == "fr"
