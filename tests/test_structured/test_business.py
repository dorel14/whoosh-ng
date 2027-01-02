"""Trade, companies, people, works and vehicles."""

from __future__ import annotations

import pytest

from whoosh.fields import TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.analysis.structured import (
    NIRAnalyzer,
    detect_identifier,
    get_registry,
)
from whoosh_modern.analysis.structured.checksums import (
    gs1_check_digit,
    iso6346_check_digit,
    luhn_check_digit,
)
from whoosh_modern.analysis.structured.registry import AnalyzerConfigError
from whoosh_modern.datasets.mapping import MappingSpec
from whoosh_modern.discovery import analyze
from whoosh_modern.searching.parsing import parse_query


def _make(kind: str, **options):
    return get_registry().create(kind, options)


def _siren(number: int) -> str:
    return f"{number:08d}{luhn_check_digit(f'{number:08d}')}"


def _container(number: int) -> str:
    return f"CSQU{number:06d}{iso6346_check_digit(f'CSQU{number:06d}')}"


@pytest.mark.parametrize(
    ("kind", "value", "normalized"),
    [
        ("container", "CSQU 305438-3", "CSQU3054383"),
        ("mrn", "22ITZXBZYUTJFLJXK6", "22ITZXBZYUTJFLJXK6"),
        ("eori", "fr 732 829 320 00074", "FR73282932000074"),
        ("customs_code", "1806.10 15 00", "1806101500"),
        ("customs_code", "0803", "0803"),
        ("customs_code", "1806101500 C999", "1806101500C999"),
        ("incoterm", "fca", "FCA"),
        ("incoterm", "DAP  Lyon, Incoterms® 2020", "DAP Lyon"),
        ("incoterm", "Incoterm : CIF - Le Havre (Incoterms 2010)", "CIF Le Havre"),
        ("incoterm", "FOB Shanghai 2020", "FOB Shanghai"),
        ("siren", "732 829 320", "732829320"),
        ("siret", "732 829 320 00074", "73282932000074"),
        ("siret", "35600000049837", "35600000049837"),  # La Poste
        ("iban", "FR14 2004 1010 0505 0001 3M02 606", "FR1420041010050500013M02606"),
        ("iban", "IBAN: GB29 NWBK 6016 1331 9268 19", "GB29NWBK60161331926819"),
        ("iban", "DE89370400440532013000", "DE89370400440532013000"),
        ("nir", "2 55 08 14 168 025 38", "255081416802538"),
        ("vat", "FR 40 303 265 045", "FR40303265045"),
        ("vat", "be 428.759.497", "BE0428759497"),
        ("vat", "DE136695976", "DE136695976"),
        ("vat", "IT 00743110157", "IT00743110157"),
        ("vat", "PT 501 964 843", "PT501964843"),
        ("vat", "PL 8567346215", "PL8567346215"),
        ("vat", "LU 150 274 42", "LU15027442"),
        ("vat", "DK 13585628", "DK13585628"),
        ("vat", "NL 004495445 B01", "NL004495445B01"),
        ("vat", "GR 094259216", "EL094259216"),
        ("vat", "CHE-123.456.788 TVA", "CHE123456788TVA"),
        ("isbn", "978-0-306-40615-7", "9780306406157"),
        ("isbn", "ISBN 0-306-40615-2", "9780306406157"),
        ("isbn", "080442957X", "9780804429573"),
        ("issn", "ISSN 03785955", "0378-5955"),
        ("issn", "2434-561x", "2434-561X"),
        ("isrc", "FR-Z03-98-00212", "FRZ039800212"),
        ("vin", "1M8GDM9AXKP042788", "1M8GDM9AXKP042788"),
        ("vin", "VF1 BM0A0H 12345678", "VF1BM0A0H12345678"),
    ],
)
def test_valid(kind: str, value: str, normalized: str) -> None:
    result = _make(kind).analyze(value)
    assert (result.normalized, result.validation.valid) == (normalized, True)
    assert _make(kind).normalize(normalized) == normalized  # stable
    assert normalized not in repr(result)


@pytest.mark.parametrize(
    ("kind", "value", "error"),
    [
        ("container", "CSQU3054384", "check_digit"),
        ("container", "CSQX3054383", "format"),
        ("mrn", "22IT", "length"),
        ("mrn", "2222ZXBZYUTJFLJXK6", "format"),
        ("eori", "FRANCE", "format"),
        ("eori", "FR" + "1" * 16, "format"),
        ("customs_code", "18061", "length"),
        ("customs_code", "7701", "chapter"),
        ("customs_code", "18A6", "characters"),
        ("incoterm", "ABC Lyon", "rule"),
        ("incoterm", "FCALyon", "rule"),
        ("incoterm", "", "rule"),
        ("siren", "732829321", "check_digit"),
        ("siren", "73282932", "length"),
        ("siren", "73282932A", "characters"),
        ("siret", "73282932000075", "check_digit"),
        ("siret", "35600000049838", "check_digit"),
        ("siret", "1", "length"),
        ("siret", "A", "characters"),
        ("iban", "FR1420041010050500013M02607", "check_digit"),
        ("iban", "FR14200410100505", "length"),
        ("iban", "hello", "format"),
        ("nir", "255081416802539", "check_digit"),
        ("nir", "955081416802538", "format"),
        ("vat", "FR41303265045", "check_digit"),
        ("vat", "FR40303265046", "check_digit"),
        ("vat", "DE136695978", "check_digit"),
        ("vat", "PT501964842", "check_digit"),
        ("vat", "US123456789", "format"),
        ("vat", "303265045", "format"),
        ("isbn", "9780306406158", "check_digit"),
        ("isbn", "0306406153", "check_digit"),
        ("isbn", "ISBN", "format"),
        ("issn", "0378-5954", "check_digit"),
        ("issn", "0378", "format"),
        ("isrc", "FRZ0398", "format"),
        ("vin", "1M8GDM9A1KP042788", "check_digit"),
        ("vin", "1M8GDM9AXKPO42788", "characters"),
        ("vin", "1M8", "length"),
    ],
)
def test_invalid(kind: str, value: str, error: str) -> None:
    result = _make(kind).analyze(value)
    assert str(result.validation.status) == "invalid"
    assert result.validation.errors == (error,)


def test_partial_and_warnings() -> None:
    for kind, value, status, warning in (
        ("incoterm", "DAT Lyon", "valid", "former_rule"),
        ("incoterm", "DAT Lyon 2010", "valid", "former_rule"),
        ("incoterm", "DAT Lyon 2020", "partial", "rule_not_in_version"),
        ("mrn", "22ITZXBZYUTJFLJXK7", "partial", "check_digit"),
        ("nir", "2550814168025", "partial", "key_missing"),
        ("vat", "ES B58378431", "valid", "format_only"),
        ("iban", "ZZ", "invalid", None),
    ):
        found = _make(kind).validate(value)
        assert str(found.status) == status, value
        assert found.warnings == ((warning,) if warning else ()), value


def test_components() -> None:
    for kind, value, options, expected in (
        (
            "customs_code",
            "1806101500C999V123",
            {},
            {
                "chapter": "18",
                "heading": "1806",
                "subheading": "180610",
                "cn": "18061015",
                "taric": "1806101500",
                "additional_code": ["C999", "V123"],
            },
        ),
        ("customs_code", "0803", {}, {"chapter": "08", "heading": "0803"}),
        (
            "customs_code",
            "1806.10.1500",
            {"region": "US"},
            {
                "chapter": "18",
                "heading": "1806",
                "subheading": "180610",
                "national_code": "1806101500",
            },
        ),
        (
            "incoterm",
            "CIF Le Havre, Incoterms 2020",
            {},
            {"rule": "CIF", "group": "sea", "place": "Le Havre", "version": "2020"},
        ),
        ("incoterm", "DDU", {}, {"rule": "DDU", "group": "any"}),
        ("eori", "FR73282932000074", {}, {"country": "FR", "national_number": "73282932000074"}),
        (
            "mrn",
            "22ITZXBZYUTJFLJXK6",
            {},
            {"year": "2022", "country": "IT", "reference": "ZXBZYUTJFLJXK"},
        ),
        (
            "container",
            "CSQU3054383",
            {},
            {"owner": "CSQ", "category": "U", "serial": "305438", "check_digit": "3"},
        ),
        ("siret", "73282932000074", {}, {"siren": "732829320", "nic": "00074"}),
        ("vat", "FR40303265045", {}, {"country": "FR", "national_number": "303265045"}),
        ("vat", "303265045", {"country": "be"}, {"country": "BE", "national_number": "0303265045"}),
        ("iban", "FR1420041010050500013M02606", {}, {"country": "FR", "bank_code": "20041"}),
        ("isbn", "9780306406157", {}, {"isbn10": "0306406152"}),
        ("isbn", "9791032305690", {}, {}),
        (
            "isrc",
            "FRZ039800212",
            {},
            {"country": "FR", "registrant": "Z03", "year": "98", "designation": "00212"},
        ),
        ("vin", "1M8GDM9AXKP042788", {}, {"wmi": "1M8", "vds": "GDM9AX", "vis": "KP042788"}),
        ("sku", "VIS-M6/20", {}, {"parts": ["VIS", "M6", "20"]}),
        ("sku", "VIS", {}, {}),
        (
            "sku",
            "VIS-M6-20",
            {"names": ["family", "diameter", "length"]},
            {"family": "VIS", "diameter": "M6", "length": "20"},
        ),
    ):
        analyzer = _make(kind, **options)
        assert analyzer.extract(value) == expected, (kind, value)
        if kind != "sku":
            assert analyzer.extract("?") == {}


def test_options() -> None:
    assert _make("sku", names=["a", "b"]).validate("X").errors == ("parts",)
    for kind, options in (("vat", {"country": "US"}), ("sku", {"separators": ""})):
        with pytest.raises(AnalyzerConfigError):
            _make(kind, **options)


def _find(analyzer, values: list[str], text: str) -> int:
    schema = Schema(code=TEXT(analyzer=analyzer, phrase=False))
    index = RamStorage().create_index(schema)
    writer = index.writer()
    for value in values:
        writer.add_document(code=value)
    writer.commit()
    with index.searcher() as searcher:
        return len(searcher.search(parse_query(text, schema), limit=None))


@pytest.mark.parametrize(
    ("kind", "value", "found", "missed"),
    [
        (
            "customs_code",
            "1806101500",
            ["1806", "1806.10", "18061015", "1806 10 15 00"],
            ["18", "180690"],
        ),
        (
            "incoterm",
            "FCA Évreux, Incoterms 2020",
            ["fca", "evreux", "FCA Evreux", "Évreux"],
            ["DAP Evreux", "2020"],
        ),
        ("siret", "73282932000074", ["732829320", "732 829 320 00074"], ["00074"]),
        ("vat", "FR40303265045", ["303265045", "FR 40 303 265 045"], ["FR"]),
        ("isbn", "0-306-40615-2", ["9780306406157", "0306406152", "978-0-306-40615-7"], []),
        ("issn", "03785955", ["0378-5955", "03785955"], []),
        ("vin", "1M8GDM9AXKP042788", ["KP042788"], ["1M8"]),
        ("sku", "VIS-M6-20", ["vism620", "VIS-M6-20", "M6", "vis m6 20"], ["VIS-M6-30"]),
        ("container", "CSQU3054383", ["305438", "CSQU 305438 3"], ["CSQ"]),
        ("iban", "FR1420041010050500013M02606", ["FR14 2004 1010 0505 0001 3M02 606"], ["20041"]),
        (
            "nir",
            "255081416802538",
            ["2 55 08 14 168 025 38"],
            ["14", "2550814*", "2?5081416802538"],
        ),
    ],
)
def test_searches(kind: str, value: str, found: list[str], missed: list[str]) -> None:
    for text in found:
        assert _find(_make(kind), [value], text) == 1, text
    for text in missed:
        assert _find(_make(kind), [value], text) == 0, text


def test_nir_says_nothing_unless_asked() -> None:
    value = "255081416802538"
    assert NIRAnalyzer().analyze(value).components == {}
    assert [t.text for t in NIRAnalyzer()(value)] == [value]
    asked = NIRAnalyzer(components=["department"])
    assert asked.extract(value) == {"department": "14"}
    assert NIRAnalyzer(components=["sex"]).extract("199012A12345678") == {"sex": "M"}


def test_detection() -> None:
    def kind(values: list[str], name: str = "") -> str | None:
        found = detect_identifier(values, name)
        return found and found.type

    sirens = [_siren(n * 7919 + 30000000) for n in range(6)]
    sirets = []
    for siren in sirens:
        start = f"{siren}0001"
        sirets.append(start + str(luhn_check_digit(start)))
    books = [f"97820703{n:04d}" for n in range(5)]
    books = [b + str(gs1_check_digit(b)) for b in books]
    assert kind(sirens) == "siren"
    assert kind(sirens[:2], "N° SIREN") == "siren"
    assert kind(sirets) == "siret"
    assert kind([_container(n) for n in range(3)]) == "container"
    assert kind(["DAP Lyon", "FCA", "EXW Caen"]) == "incoterm"
    assert kind(["DAP"], "Incoterm") == "incoterm"
    assert kind(books) == "isbn"
    assert kind(["18061015", "08039010"], "Code douanier") == "customs_code"
    assert kind(["18061015", "08039010"], "code_douane") == "customs_code"
    assert kind(["18061015", "08039010"], "quantity") is None
    assert kind(["20260102", "20260103"] * 3, "date") is None
    assert kind(["FR40303265045"], "N° TVA") == "vat"
    assert kind(["FR1420041010050500013M02606"]) == "iban"
    assert kind(["1M8GDM9AXKP042788"], "VIN") == "vin"
    assert kind(["Lyon", "Caen", "Rouen"], "incoterm") is None


def test_private_columns_are_left_out() -> None:
    rows = [
        {"name": f"n{n}", "nir": "255081416802538", "iban": "DE89370400440532013000"}
        for n in range(3)
    ]
    mapping = MappingSpec.from_report(analyze(rows), id_columns=())
    roles = {m.source: m.role for m in mapping.fields}
    assert roles["nir"] == roles["iban"] == "exclude"
    assert roles["name"] == "text"
