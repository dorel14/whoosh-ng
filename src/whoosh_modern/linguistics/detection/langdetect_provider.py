"""Optional langdetect-based language detector.

Requires the optional ``langdetect`` package::

    pip install whoosh-ng[language-detection]

Author: dorel14
Version: 1.1.0
"""

from __future__ import annotations

import logging

from whoosh_modern.linguistics.detection.protocol import LanguageDetector

logger = logging.getLogger(__name__)


class LangDetectProvider(LanguageDetector):
    """Language detector wrapping the optional ``langdetect`` library.

    Args:
        seed: Optional seed applied to ``langdetect.DetectorFactory`` for
            reproducible results.
        min_confidence: Minimum probability of the top candidate. Detections
            below this threshold return ``""``.
    """

    def __init__(self, *, seed: int | None = None, min_confidence: float = 0.0) -> None:
        """Initialize the detector.

        Args:
            seed: Optional seed for ``langdetect.DetectorFactory``. The seed is
                process-global in ``langdetect``.
            min_confidence: Minimum probability of the top candidate.

        Raises:
            ImportError: If ``langdetect`` is not installed.
        """
        try:
            import langdetect  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]

            _ = langdetect  # mark as used for type checkers
        except ImportError as exc:
            raise ImportError(
                "langdetect is required for LangDetectProvider. "
                "Install it with: pip install whoosh-ng[language-detection]"
            ) from exc
        if seed is not None:
            langdetect.DetectorFactory.seed = seed
        self._min_confidence = min_confidence

    def detect(self, text: str) -> str:
        """Detect the language of the given text.

        Args:
            text: The text to analyze.

        Returns:
            An ISO 639-1 language code (e.g. ``"fr"``), or ``""`` when the text
            is blank, has no detectable features, or the top candidate's
            probability is below ``min_confidence``.
        """
        if not text or not text.strip():
            return ""

        import langdetect  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]
        from langdetect.lang_detect_exception import (  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]
            LangDetectException,
        )

        try:
            langs = langdetect.detect_langs(text)
        except LangDetectException:
            return ""
        if not langs:
            return ""
        top = langs[0]
        if float(top.prob) < self._min_confidence:
            return ""
        return str(top.lang)
