"""International trade: Incoterms, customs codes, declarations, containers.

Forms and check digits only: whether a customs code exists this year, or an
operator is registered, is a question for the databases of the customs.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.checksums import is_digits, iso6346_check_digit
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

__all__ = [
    "ContainerAnalyzer",
    "CustomsCodeAnalyzer",
    "EORIAnalyzer",
    "IncotermAnalyzer",
    "MRNAnalyzer",
]


def _compact(value: str) -> str:
    """Return the letters and digits of a code, in capitals."""
    return re.sub(r"[\s./-]", "", value).upper()


class IncotermAnalyzer(StructuredAnalyzer):
    """Incoterms rules, alone or with a place: ``FCA``, ``DAP Lyon, Incoterms 2020``.

    A delivery term is found by its rule and by the words of its place. Rules
    of older editions (``DAT``, ``DDU``...) are valid, with the warning
    ``former_rule``, as old contracts hold them.

    Components: ``rule``, ``place``, ``version`` (when written) and ``group``:
    ``any`` for every mode of transport, ``sea`` for sea and inland waterways.
    """

    name: ClassVar[str] = "incoterm"
    searchable: ClassVar[tuple[str, ...]] = ("rule",)
    facet: ClassVar[str] = "rule"

    #: Rules of Incoterms 2020, with their group.
    RULES: ClassVar[dict[str, str]] = {
        **dict.fromkeys(("EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP"), "any"),
        **dict.fromkeys(("FAS", "FOB", "CFR", "CIF"), "sea"),
    }
    #: Rules that are gone, with their group and the last edition that had them.
    FORMER: ClassVar[dict[str, tuple[str, str]]] = {
        "DAT": ("any", "2010"),
        "DAF": ("any", "2000"),
        "DDU": ("any", "2000"),
        "DES": ("sea", "2000"),
        "DEQ": ("sea", "2000"),
    }

    _EDITION = re.compile(
        r"[\s,;(-]*\b(?:incoterms?\s*(?:®|\(r\))?\s*)?(1990|2000|2010|2020)\s*\)?\s*\Z"
        r"|[\s,;(-]*\bincoterms?\s*(?:®|\(r\))?\s*\)?\s*\Z",
        re.IGNORECASE,
    )
    _RULE = re.compile(
        r"(?:incoterms?\s*(?:®|\(r\))?\s*:?\s*)?([a-z]{3})\b[\s,:;-]*", re.IGNORECASE
    )

    def _parts(self, value: str) -> tuple[str, str, str] | None:
        """Return rule, place and edition."""
        text = " ".join(value.split())
        edition = self._EDITION.search(text)
        version = (edition[1] or "") if edition else ""
        text = text[: edition.start()] if edition else text
        match = self._RULE.match(text)
        if match is None or match[1].upper() not in {*self.RULES, *self.FORMER}:
            return None
        return match[1].upper(), text[match.end() :].strip(" ,;()"), version

    def normalize(self, value: str) -> str:
        """Return the rule in capitals, and the place."""
        parts = self._parts(value)
        return " ".join(filter(None, parts[:2])) if parts else value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check that the value begins with a rule."""
        parts = self._parts(value)
        if parts is None:
            return ValidationResult.invalid("rule")
        rule, _, version = parts
        if rule not in self.FORMER:
            return ValidationResult.ok()
        if version > self.FORMER[rule][1]:
            return ValidationResult(ValidationStatus.PARTIAL, warnings=("rule_not_in_version",))
        return ValidationResult.ok("former_rule")

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the rule, its group, the place and the edition."""
        parts = self._parts(value)
        if parts is None:
            return {}
        rule, place, version = parts
        group = self.RULES.get(rule) or self.FORMER[rule][0]
        found = {"rule": rule, "group": group, "place": place, "version": version}
        return {k: v for k, v in found.items() if v}

    @staticmethod
    def _words(text: str) -> list[str]:
        folded = unicodedata.normalize("NFKD", text.casefold())
        return re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c)))

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Index the words of the place."""
        return self._words(result.components.get("place", ""))

    def query_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Look for the rule and the words of the place, or for the words alone."""
        rule = result.components.get("rule")
        if rule is None:
            return self._words(result.raw) or (result.raw,)
        return (rule, *self._words(result.components.get("place", "")))


class CustomsCodeAnalyzer(StructuredAnalyzer):
    """Customs codes of goods: HS, Combined Nomenclature, TARIC and national tariffs.

    All of them begin with the six digits of the Harmonized System, the same
    in every country. The European Union adds two (Combined Nomenclature),
    then two more (TARIC), then additional codes of four characters. Goods are
    found by every level: ``1806`` finds ``1806 10 15 00``.

    Components: ``chapter`` (2 digits), ``heading`` (4), ``subheading`` (6);
    then ``cn`` (8), ``taric`` (10) and ``additional_code`` for ``EU``, or
    ``national_code`` elsewhere.

    Args:
        region: ``EU``, or anything else for another tariff (``US``, ``CH``),
            whose codes have from 6 to 14 digits.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "customs_code"
    searchable: ClassVar[tuple[str, ...]] = ("heading", "subheading", "cn", "taric")
    facet: ClassVar[str] = "chapter"

    def __init__(self, *, region: str = "EU", components: Iterable[str] | None = None) -> None:
        super().__init__(components=components)
        self.region = region.upper()

    def _split(self, value: str) -> tuple[str, str]:
        """Return the digits and the additional codes."""
        text = _compact(value)
        if self.region == "EU" and len(text) in (14, 18) and is_digits(text[:10]):
            return text[:10], text[10:]
        return text, ""

    def normalize(self, value: str) -> str:
        """Return the code without dots nor spaces."""
        return _compact(value) if self.validate(value).valid else value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the length and the chapter."""
        digits, more = self._split(value)
        if not is_digits(digits) or not (more.isascii() and (more.isalnum() or not more)):
            return ValidationResult.invalid("characters")
        allowed = (4, 6, 8, 10) if self.region == "EU" else (4, *range(6, 15))
        if len(digits) not in allowed:
            return ValidationResult.invalid("length")
        if digits[:2] in ("00", "77"):  # 77 is kept for the future, 98 and 99 are national
            return ValidationResult.invalid("chapter")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the levels of the code."""
        if not self.validate(value).valid:
            return {}
        digits, more = self._split(value)
        levels = {"chapter": 2, "heading": 4, "subheading": 6}
        if self.region == "EU":
            levels |= {"cn": 8, "taric": 10}
        found: dict[str, Any] = {k: digits[:n] for k, n in levels.items() if len(digits) >= n}
        if self.region != "EU" and len(digits) > 6:
            found["national_code"] = digits
        if more:
            found["additional_code"] = [more[i : i + 4] for i in range(0, len(more), 4)]
        return found


class EORIAnalyzer(StructuredAnalyzer):
    """EORI numbers, which identify an operator to the customs of the Union.

    Two letters for the country, then up to 15 characters. In France they are
    those of the SIRET.

    Components: ``country``, ``national_number``.
    """

    name: ClassVar[str] = "eori"
    searchable: ClassVar[tuple[str, ...]] = ("national_number",)
    facet: ClassVar[str] = "country"
    _FORM = re.compile(r"([A-Z]{2})([0-9A-Z]{1,15})\Z")

    def normalize(self, value: str) -> str:
        """Return the number without spaces, in capitals."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the form; no check digit is common to all countries."""
        text = _compact(value)
        if not self._FORM.match(text) or not any(c.isdigit() for c in text):
            return ValidationResult.invalid("format")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the country and the national number."""
        match = self._FORM.match(_compact(value))
        return {"country": match[1], "national_number": match[2]} if match else {}


class MRNAnalyzer(StructuredAnalyzer):
    """Movement Reference Numbers, which identify a customs declaration.

    Eighteen characters: the year, the country, a free part, and a check digit.
    One that does not match gives the status ``partial``, as not all customs
    systems compute it in the same way.

    Components: ``year`` (four digits), ``country``, ``reference``.
    """

    name: ClassVar[str] = "mrn"
    facet: ClassVar[str] = "year"
    _FORM = re.compile(r"(\d{2})([A-Z]{2})([0-9A-Z]{13})\d\Z", re.ASCII)

    def normalize(self, value: str) -> str:
        """Return the number without spaces, in capitals."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the form and the check digit."""
        text = _compact(value)
        if len(text) != 18:
            return ValidationResult.invalid("length")
        if not self._FORM.match(text):
            return ValidationResult.invalid("format")
        if iso6346_check_digit(text[:-1]) != int(text[-1]):
            return ValidationResult(ValidationStatus.PARTIAL, warnings=("check_digit",))
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the year, the country and the free part."""
        match = self._FORM.match(_compact(value))
        if match is None:
            return {}
        return {"year": f"20{match[1]}", "country": match[2], "reference": match[3]}


class ContainerAnalyzer(StructuredAnalyzer):
    """Numbers of freight containers (ISO 6346): ``CSQU 305438 3``.

    Components: ``owner`` (three letters), ``category`` (``U``, ``J`` or
    ``Z``), ``serial``, ``check_digit``.
    """

    name: ClassVar[str] = "container"
    searchable: ClassVar[tuple[str, ...]] = ("serial",)
    facet: ClassVar[str] = "owner"
    _FORM = re.compile(r"([A-Z]{3})([UJZ])(\d{6})(\d)\Z", re.ASCII)

    def normalize(self, value: str) -> str:
        """Return the number without spaces, in capitals."""
        return _compact(value)

    def validate(self, value: str) -> ValidationResult:
        """Check the form and the check digit."""
        text = _compact(value)
        if not self._FORM.match(text):
            return ValidationResult.invalid("format")
        if iso6346_check_digit(text[:-1]) != int(text[-1]):
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the parts of the number."""
        match = self._FORM.match(_compact(value))
        names = ("owner", "category", "serial", "check_digit")
        return dict(zip(names, match.groups(), strict=True)) if match else {}
