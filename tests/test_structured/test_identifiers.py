"""Structured identifiers: forms, parts, validation, terms and searches."""

from __future__ import annotations

import logging
import pickle
import sys
from collections.abc import Mapping
from typing import Any

import pytest

from whoosh.analysis.acore import Token
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import FileStorage, RamStorage
from whoosh.qparser import QueryParser
from whoosh_modern.analysis.structured import (
    AnalyzerConfigError,
    AnalyzerConflictError,
    EmailAnalyzer,
    GTINAnalyzer,
    IPAddressAnalyzer,
    PhoneNumberAnalyzer,
    PostalCodeAnalyzer,
    StructuredAnalyzer,
    StructuredAnalyzerRegistry,
    URLAnalyzer,
    UUIDAnalyzer,
    ValidationStatus,
    get_registry,
)
from whoosh_modern.analysis.structured.base import MAX_LENGTH
from whoosh_modern.analysis.structured.checksums import (
    gs1_check_digit,
    iso7064_mod97,
    luhn_check_digit,
)
from whoosh_modern.analysis.structured.net import split_host

ALL = [
    EmailAnalyzer(),
    GTINAnalyzer(),
    IPAddressAnalyzer(),
    PhoneNumberAnalyzer(region="FR"),
    PostalCodeAnalyzer(),
    URLAnalyzer(),
    UUIDAnalyzer(),
]


def _terms(analyzer: StructuredAnalyzer, value: Any, mode: str = "index") -> list[str]:
    return [token.text for token in analyzer(value, mode=mode)]


def test_check_digits() -> None:
    assert gs1_check_digit("301762042200") == 3
    assert gs1_check_digit("03600029145") == 2  # UPC-A
    assert luhn_check_digit("7992739871") == 3
    assert iso7064_mod97("3214282912345698765432161182") == 1


@pytest.mark.parametrize(
    ("analyzer", "value", "normalized", "status"),
    [
        (EmailAnalyzer(), " John.Doe+Shop@Example.COM ", "John.Doe+Shop@example.com", "valid"),
        (EmailAnalyzer(), "zoé@société.fr", "zoé@xn--socit-esab.fr", "valid"),
        (EmailAnalyzer(), "a b@example.com", "a b@example.com", "invalid"),
        (EmailAnalyzer(), "a..b@example.com", "a..b@example.com", "invalid"),
        (EmailAnalyzer(), "example.com", "example.com", "invalid"),
        (EmailAnalyzer(), "@example.com", "@example.com", "invalid"),
        (EmailAnalyzer(), "a@-example.com", "a@-example.com", "invalid"),
        (URLAnalyzer(), "HTTPS://Example.COM:443", "https://example.com/", "valid"),
        (
            URLAnalyzer(),
            "http://example.com:8080/%7euser/A%2fb?b=2&a=1#Top",
            "http://example.com:8080/~user/A%2Fb?b=2&a=1#Top",
            "valid",
        ),
        (URLAnalyzer(), "www.example.com/a/", "www.example.com/a", "partial"),
        (URLAnalyzer(), "http://[2001:db8::1]:80/x", "http://[2001:db8::1]/x", "valid"),
        (URLAnalyzer(), "ftp://example.com/x", "ftp://example.com/x", "invalid"),
        (URLAnalyzer(), "http://example.com:99999/", "http://example.com:99999/", "invalid"),
        (URLAnalyzer(), "n/a", "n/a", "invalid"),
        (URLAnalyzer(), "12.50", "12.50", "invalid"),
        (GTINAnalyzer(), "3 017620 422003", "3017620422003", "valid"),
        (GTINAnalyzer(), "0012345678905", "0012345678905", "valid"),
        (GTINAnalyzer(canonical="gtin14"), "3017620422003", "03017620422003", "valid"),
        (GTINAnalyzer(), "3017620422009", "3017620422009", "invalid"),
        (GTINAnalyzer(), "12345", "12345", "invalid"),
        (GTINAnalyzer(), "٣٥٦٤٧٠٠٧٠١٠٥٥", "٣٥٦٤٧٠٠٧٠١٠٥٥", "invalid"),
        (
            UUIDAnalyzer(),
            "{6BA7B810-9DAD-11D1-80B4-00C04FD430C8}",
            "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
            "valid",
        ),
        (UUIDAnalyzer(), "6ba7", "6ba7", "invalid"),
        (IPAddressAnalyzer(), "2001:0DB8:0:0::1", "2001:db8::1", "valid"),
        (IPAddressAnalyzer(), "10.0.0.256", "10.0.0.256", "invalid"),
        (PostalCodeAnalyzer(), "01 000", "01000", "valid"),
        (PostalCodeAnalyzer(), "1000", "1000", "invalid"),
        (PostalCodeAnalyzer(country="gb"), "sw1a 1aa", "SW1A1AA", "valid"),
        (PhoneNumberAnalyzer(region="FR"), "06 12 34 56 78", "+33612345678", "valid"),
        (PhoneNumberAnalyzer(), "+33 (0)6.12.34.56.78", "+33612345678", "valid"),
        (PhoneNumberAnalyzer(), "06 12 34 56 78", "06 12 34 56 78", "unknown"),
        (PhoneNumberAnalyzer(region="FR"), "0012", "0012", "invalid"),
        (PhoneNumberAnalyzer(region="FR"), "n/a", "n/a", "invalid"),
    ],
)
def test_canonical_forms(
    analyzer: StructuredAnalyzer, value: str, normalized: str, status: str
) -> None:
    result = analyzer.analyze(value)
    assert (result.raw, result.normalized, str(result.validation.status)) == (
        value,
        normalized,
        status,
    )
    assert analyzer.analyze(normalized).normalized == normalized  # stable


@pytest.mark.parametrize("analyzer", ALL, ids=lambda a: a.name)
@pytest.mark.parametrize("value", ["", " ", "@", "é", "\x00", "//", "%", "+", "a" * 5000, "१२३"])
def test_odd_values_never_fail(analyzer: StructuredAnalyzer, value: str) -> None:
    result = analyzer.analyze(value)
    assert result.raw == value
    assert not result.validation.valid
    assert len(_terms(analyzer, value)) <= 3
    assert len(_terms(analyzer, value, "query")) <= 1


def test_components() -> None:
    url = "https://jo:pw@shop.example.co.uk/products/a%20b?color=blue&x=#top"
    assert URLAnalyzer().analyze(url).components == {
        "scheme": "https",
        "host": "shop.example.co.uk",
        "domain": "example.co.uk",
        "subdomain": "shop",
        "path": ["products", "a b"],
        "query": {"color": "blue", "x": ""},
        "fragment": "top",
        "user": "jo",
    }
    assert "pw" not in URLAnalyzer().analyze(url).normalized
    assert split_host("example.com") == ("example.com", "")
    assert "domain" not in URLAnalyzer().analyze("http://127.0.0.1/").components
    email = EmailAnalyzer().analyze("john+shop@Example.com").components
    assert email == {
        "local": "john+shop",
        "domain": "example.com",
        "user": "john",
        "tag": "shop",
    }
    phone = PhoneNumberAnalyzer(region="FR").analyze("+44 20 7946 0958 ext. 12").components
    assert phone["country_code"] == "44"
    assert (phone["national"], phone["extension"]) == ("02079460958", "12")
    assert GTINAnalyzer().analyze("12345670").components["format"] == "GTIN-8"
    for code, area in (("14000", "14"), ("97400", "974"), ("01000", "01")):
        assert PostalCodeAnalyzer().analyze(code).components["area"] == area
    assert IPAddressAnalyzer().analyze("192.168.1.1").components == {
        "version": 4,
        "scope": "private",
    }


@pytest.mark.parametrize(
    ("analyzer", "stored", "found_by", "not_by"),
    [
        (
            EmailAnalyzer(),
            "John.Doe@Example.com",
            ["john.doe@example.com", "example.com", "EXAMPLE.COM", "john.doe"],
            ["jane@example.com", "john", "com"],
        ),
        (
            URLAnalyzer(),
            "https://shop.example.com/Products/123?key=secret",
            ["example.com", "shop.example.com", "products", "123"],
            ["https", "secret", "https://example.com"],
        ),
        (URLAnalyzer(), "http://example.com", ["http://EXAMPLE.com:80/", "example.com"], ["http"]),
        (
            GTINAnalyzer(),
            "036000291452",
            ["036000291452", "0036000291452", "00036000291452", "0-36000-29145-2"],
            ["36000291452", "036000291453"],
        ),
        (
            GTINAnalyzer(),
            "3-017620-422009",
            ["3017620422009", "3 017620 422009"],
            ["3017620422003"],
        ),
        (
            PhoneNumberAnalyzer(region="FR"),
            "06.12.34.56.78",
            ["+33 6 12 34 56 78", "0612345678", "06 12 34 56 78", "0033612345678"],
            ["0612345679", "33"],
        ),
        (PostalCodeAnalyzer(), "01000", ["01000", "01 000"], ["1000"]),
        (
            UUIDAnalyzer(),
            "6ba7b8109dad11d180b400c04fd430c8",
            ["6BA7B810-9DAD-11D1-80B4-00C04FD430C8"],
            [],
        ),
    ],
    ids=lambda v: v.name if isinstance(v, StructuredAnalyzer) else None,
)
def test_searches(
    analyzer: StructuredAnalyzer, stored: str, found_by: list[str], not_by: list[str]
) -> None:
    index = RamStorage().create_index(
        Schema(key=ID(stored=True), code=TEXT(analyzer=analyzer, stored=True))
    )
    writer = index.writer()
    writer.add_document(key="1", code=stored)
    writer.add_document(key="2", code="something else")
    writer.commit()
    parser = QueryParser("code", index.schema)
    with index.searcher() as searcher:
        for text, expected in [(t, 1) for t in found_by] + [(t, 0) for t in not_by]:
            hits = searcher.search(parser.parse(f'"{text}"'))
            assert len(hits) == expected, text
        assert searcher.document(key="1")["code"] == stored  # kept as it was


def test_phone_digits_without_region_still_match() -> None:
    assert _terms(PhoneNumberAnalyzer(), "06 12 34 56 78", "query") == ["0612345678"]


def test_choice_of_components() -> None:
    assert _terms(EmailAnalyzer(components=[]), "a@b.fr") == ["a@b.fr"]
    assert _terms(URLAnalyzer(components=["domain"]), "http://x.b.fr/p") == [
        "http://x.b.fr/p",
        "x.b.fr/p",
        "b.fr",
    ]


def test_tokens() -> None:
    made: list[Token] = [
        token.copy()
        for token in EmailAnalyzer()(
            ["A@B.fr", "c@d.fr"], positions=True, chars=True, keeporiginal=True, start_pos=3
        )
    ]
    assert [(t.text, t.pos, t.startchar, t.endchar, t.original) for t in made] == [
        ("a@b.fr", 3, 0, 6, "A@B.fr"),
        ("b.fr", 3, 2, 6, "A@B.fr"),
        ("a", 3, 0, 1, "A@B.fr"),
        ("c@d.fr", 4, 7, 13, "c@d.fr"),
        ("d.fr", 4, 9, 13, "c@d.fr"),
        ("c", 4, 7, 8, "c@d.fr"),
    ]


def test_an_index_on_disk_keeps_its_analyzer(tmp_path: Any) -> None:
    storage = FileStorage(str(tmp_path))
    analyzer = PhoneNumberAnalyzer(region="BE")
    storage.create_index(Schema(tel=TEXT(analyzer=analyzer))).close()
    assert storage.open_index().schema["tel"].analyzer == analyzer
    for one in ALL:
        assert pickle.loads(pickle.dumps(one)) == one


def test_values_stay_out_of_logs(caplog: pytest.LogCaptureFixture) -> None:
    class Broken(StructuredAnalyzer):
        name = "broken"

        def extract(self, value: str) -> Mapping[str, Any]:
            raise RuntimeError(f"cannot read {value}")

    with caplog.at_level(logging.DEBUG):
        assert _terms(Broken(), "Secret-1") == ["secret-1"]
    assert "RuntimeError" in caplog.text
    assert "ecret-1" not in caplog.text
    result = EmailAnalyzer().analyze("private@example.com")
    assert "private" not in repr(result)
    assert EmailAnalyzer().analyze("a" * (MAX_LENGTH + 1)).validation.errors == ("too_long",)


def test_a_minimal_analyzer() -> None:
    class Bin(StructuredAnalyzer):
        name = "bin"
        searchable = ("aisle",)

        def normalize(self, value: str) -> str:
            return value.strip().upper().replace(" ", "")

        def extract(self, value: str) -> Mapping[str, Any]:
            return {"aisle": self.normalize(value)[:3]}

    result = Bin().analyze("a01 b2")
    assert result.normalized == "A01B2"
    assert result.validation.status is ValidationStatus.NOT_APPLICABLE
    assert _terms(Bin(), "a01 b2") == ["a01b2", "a01", "a01 b2"]

    registry = StructuredAnalyzerRegistry()
    registry.register(Bin)
    registry.register(Bin)  # the same class again is no conflict
    assert isinstance(registry.create("bin"), Bin)

    class Other(Bin):
        pass

    with pytest.raises(AnalyzerConflictError, match="already Bin 1.0.0"):
        registry.register(Other)
    registry.register(Other, replace=True)
    registry.unregister("bin")
    assert not registry.has("bin")
    assert not get_registry().has("bin")


def test_registry() -> None:
    registry = get_registry()
    assert registry.list() == (
        "container",
        "custom",
        "customs_code",
        "email",
        "eori",
        "gs1",
        "gtin",
        "iban",
        "incoterm",
        "ip",
        "isbn",
        "isrc",
        "issn",
        "mrn",
        "nir",
        "phone",
        "postal_code",
        "siren",
        "siret",
        "sku",
        "sscc",
        "url",
        "uuid",
        "vat",
        "vin",
    )
    assert registry.create("phone", {"region": "fr"}) == PhoneNumberAnalyzer(region="FR")
    for name, options, text in (
        ("nope", {}, "unknown analyzer"),
        ("email", {"region": "FR"}, "no option 'region'"),
        ("phone", {"region": "XX"}, "region must be"),
        ("postal_code", {"country": "XX"}, "country must be"),
        ("gtin", {"canonical": "x"}, "canonical must be"),
    ):
        with pytest.raises(AnalyzerConfigError, match=text):
            registry.validate_configuration(name, options)
    with pytest.raises(AnalyzerConfigError, match="subclass"):
        registry.register(EmailAnalyzer())  # type: ignore[arg-type]
    with pytest.raises(AnalyzerConfigError, match="no name"):
        registry.register(StructuredAnalyzer)


def test_phone_says_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "phonenumbers", None)
    with pytest.raises(ImportError, match=r"whoosh-ng\[phone\]"):
        PhoneNumberAnalyzer(region="FR")
