"""Pallets and GS1-128 barcodes: both writings, every kind of value, searches."""

from __future__ import annotations

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.analysis.structured import (
    GS1Analyzer,
    SSCCAnalyzer,
    detect_identifier,
    parse_gs1,
)
from whoosh_modern.analysis.structured.checksums import gs1_check_digit
from whoosh_modern.analysis.structured.gs1_ai import ApplicationIdentifier, ApplicationIdentifiers
from whoosh_modern.searching.parsing import parse_query

GTIN = "03017620422003"
READABLE = f"(01){GTIN}(10)LOT2026A(17)261231(21)SERIAL123"
ENCODED = f"]C101{GTIN}10LOT2026A\x1d1726123121SERIAL123"


def _sscc(number: int) -> str:
    digits = f"3{number:016d}"
    return f"{digits}{gs1_check_digit(digits)}"


def _read(text: str, **options) -> list[tuple[str, str, str]]:
    return [(e.ai, e.data, e.error) for e in parse_gs1(text, year=2026, **options)]


@pytest.mark.parametrize(
    "text",
    [
        READABLE,
        READABLE.replace("(", "\n("),
        ENCODED,
        ENCODED.replace("\x1d", "<GS>"),
        ENCODED.replace("\x1d", "{gs}"),
        ENCODED.replace("\x1d", "\u241d"),
        "\x1d" + ENCODED[3:],
        ENCODED + "\x1d",
        ENCODED.replace("261231", "261231\x1d"),  # a separator that is not needed
    ],
)
def test_both_writings_say_the_same(text: str) -> None:
    assert _read(text) == [
        ("01", GTIN, ""),
        ("10", "LOT2026A", ""),
        ("17", "2026-12-31", ""),
        ("21", "SERIAL123", ""),
    ]
    assert GS1Analyzer().normalize(text) == READABLE


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("(3102)001250", [("3102", "12.50", "")]),
        ("(3100)001250", [("3100", "1250", "")]),
        ("(3105)000001", [("3105", "0.00001", "")]),
        ("(3922)1999", [("3922", "19.99", "")]),
        ("(3912)9781999", [("3912", "19.99", "")]),  # 978 is the euro
        ("(3903)5", [("3903", "0.005", "")]),
        ("(17)260200", [("17", "2026-02-28", "")]),  # day 00: the end of the month
        ("(17)260231", [("17", "260231", "date")]),
        ("(17)261301", [("17", "261301", "date")]),
        ("(17)260001", [("17", "260001", "date")]),
        ("(11)991231", [("11", "1999-12-31", "")]),
        ("(17)760101", [("17", "2076-01-01", "")]),
        ("(17)770101", [("17", "1977-01-01", "")]),
        ("(17)2612", [("17", "2612", "length")]),
        ("(17)2612311", [("17", "2612311", "length")]),
        ("(01)03017620422004", [("01", "03017620422004", "check_digit")]),
        ("(10)" + "A" * 21, [("10", "A" * 21, "length")]),
        ("(10)", [("10", "", "length")]),
        ("(10)lot é", [("10", "lot é", "characters")]),
        ("(30)12A", [("30", "12A", "characters")]),
        ("(05)123(10)A", [("05", "123(10)A"[:3], "unknown_ai"), ("10", "A", "")]),
        ("(10)A(5)B", [("10", "A(5)B", "")]),  # parentheses inside a value
        ("(253)3017620422003X1", [("253", "3017620422003X1", "")]),
        ("(253)3017620422004", [("253", "3017620422004", "check_digit")]),
        ("(7003)2612312359", [("7003", "2612312359", "")]),
        ("(7007)260101260131", [("7007", "260101260131", "")]),
        ("(423)250276", [("423", "250276", "")]),
        ("(423)2502", [("423", "2502", "length")]),
        ("05123\x1d10A", [("05", "123", "unknown_ai"), ("10", "A", "")]),
        ("172612\x1d10A", [("17", "2612", "length"), ("10", "A", "")]),
        ("310", [("31", "0", "unknown_ai")]),
        ("", []),
        ("\x1d", []),
    ],
)
def test_values(text: str, expected: list[tuple[str, str, str]]) -> None:
    assert _read(text) == expected


def test_analysis() -> None:
    analyzer = GS1Analyzer()
    result = analyzer.analyze(READABLE)
    assert result.raw == READABLE
    assert result.validation.valid
    assert result.components == {
        "gtin": GTIN,
        "lot": "LOT2026A",
        "expiration_date": "2026-12-31",
        "serial": "SERIAL123",
    }
    partial = analyzer.analyze("(01)03017620422004(10)A(10)B")
    assert str(partial.validation.status) == "partial"
    assert partial.validation.warnings == ("check_digit:01",)
    assert partial.components == {"lot": ["A", "B"]}
    assert not analyzer.validate("").valid
    assert str(analyzer.validate("hello").status) == "invalid"
    assert "LOT2026A" not in repr(parse_gs1(READABLE))


def test_searches() -> None:
    schema = Schema(key=ID(stored=True), label=TEXT(analyzer=GS1Analyzer(), phrase=False))
    index = RamStorage().create_index(schema)
    writer = index.writer()
    writer.add_document(key="1", label=READABLE)
    writer.add_document(key="2", label=f"]C100{_sscc(7)}400CMD-77")
    writer.add_document(key="3", label="(10)LOT2026B(21)LOT2026A")
    writer.commit()
    with index.searcher() as searcher:
        for text, keys in (
            ("(10)LOT2026A", {"1"}),  # as a lot, not as a serial number
            ("LOT2026A", {"1", "3"}),
            ("3017620422003", {"1"}),  # the EAN-13 of the product
            (GTIN, {"1"}),
            ("(21)SERIAL123(01)03017620422003", {"1"}),  # both, in any order
            ("(21)SERIAL123(10)LOT2026B", set()),
            ("2026-12-31", {"1"}),
            (_sscc(7), {"2"}),
            ("CMD-77", {"2"}),
            (ENCODED, {"1"}),
            ("10LOT2026A", set()),  # not clearly a barcode
        ):
            query = parse_query(text, schema)
            hits = searcher.search(query, limit=None)
            assert {hit["key"] for hit in hits} == keys, text


def test_sscc() -> None:
    code = _sscc(12345)
    analyzer = SSCCAnalyzer(company_prefix_length=7)
    for text in (code, f"(00){code}", f"00{code}", f"{code[:4]} {code[4:]}"):
        result = analyzer.analyze(text)
        assert (result.normalized, result.validation.valid) == (code, True)
    assert result.components == {
        "extension_digit": "3",
        "company_prefix": code[1:8],
        "serial_reference": code[8:17],
        "check_digit": code[-1],
    }
    assert set(SSCCAnalyzer().extract(code)) == {"extension_digit", "check_digit"}
    wrong = code[:-1] + str((int(code[-1]) + 1) % 10)
    assert SSCCAnalyzer().validate(wrong).errors == ("check_digit",)
    assert SSCCAnalyzer().validate("123").errors == ("length",)
    with pytest.raises(ValueError, match="from 4 to 12"):
        SSCCAnalyzer(company_prefix_length=3)


def test_custom_identifiers() -> None:
    extra = ("91 N..10 pallet_position",)
    assert _read("(91)AB", extra=extra) == [("91", "AB", "characters")]
    assert GS1Analyzer(extra=extra).extract("(91)12") == {"pallet_position": "12"}
    assert GS1Analyzer().extract("(91)12") == {"company_internal_91": "12"}
    for line in ("91 N", "9 N6 x", "91 Q6 x"):
        with pytest.raises(ValueError, match="expected|wrong"):
            ApplicationIdentifiers((line,))
    known = ApplicationIdentifier.parse("253 N13c,[X..17] document_type")
    assert (known.min_length, known.max_length) == (13, 30)


def test_no_code_begins_another() -> None:
    codes = [known.code for known in ApplicationIdentifiers()]
    assert len(codes) == len(set(codes)) == 232
    assert not [(a, b) for a in codes for b in codes if a != b and b.startswith(a)]


def test_detection() -> None:
    def kind(values: list[str], name: str = "") -> str | None:
        found = detect_identifier(values, name)
        return found and found.type

    assert kind([_sscc(n) for n in range(9)]) == "sscc"
    assert kind([_sscc(1)]) is None
    assert kind([_sscc(1)], "N° SSCC") == "sscc"
    assert kind([READABLE, "(10)A"]) == "gs1"
    assert kind(["10A", "10B"], "EAN128") == "gs1"
    assert kind(["10A", "10B"]) is None
    assert kind(["(voir note)", "(sans)"]) is None
