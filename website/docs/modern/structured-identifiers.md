---
title: Structured identifiers
description: Analyzers for e-mail addresses, URLs, phone numbers, product codes, UUIDs, IP addresses and postal codes
---

# Structured identifiers

An e-mail address, a phone number or an EAN is one value with parts, not a sentence. A text analyzer cuts it in the wrong places, and a number loses its zeros. The analyzers of `whoosh_modern.analysis.structured` keep the value, give it a canonical form, extract its parts and check it.

```python
from whoosh.fields import TEXT, Schema
from whoosh_modern.analysis.structured import EmailAnalyzer, GTINAnalyzer, PhoneNumberAnalyzer

schema = Schema(
    email=TEXT(analyzer=EmailAnalyzer(), phrase=False, stored=True),
    ean=TEXT(analyzer=GTINAnalyzer(), phrase=False, stored=True),
    phone=TEXT(analyzer=PhoneNumberAnalyzer(region="FR"), phrase=False, stored=True),
)

result = EmailAnalyzer().analyze("John.Doe+Shop@Example.COM")
result.raw                     # "John.Doe+Shop@Example.COM"
result.normalized              # "John.Doe+Shop@example.com"
result.components["domain"]    # "example.com"
result.validation.status       # "valid"
```

## Analyzers

| Name | Class | Canonical form | Components (indexed in bold) |
|---|---|---|---|
| `email` | `EmailAnalyzer` | Domain in lower case; dots and `+tag` kept | **local**, **domain**, user, tag |
| `url` | `URLAnalyzer` | RFC 3986 equivalences, no password | scheme, **host**, **domain**, subdomain, port, **path**, query, fragment, user |
| `phone` | `PhoneNumberAnalyzer(region=...)` | E.164: `+33612345678` | country_code, region, **national**, extension |
| `gtin` | `GTINAnalyzer(canonical=...)` | Digits alone, zeros kept | format, gtin14, check_digit |
| `sscc` | `SSCCAnalyzer(company_prefix_length=...)` | 18 digits, without `(00)` | extension_digit, company_prefix, serial_reference, check_digit |
| `gs1` | `GS1Analyzer(extra=...)` | `(01)...(10)...` | **gtin**, **sscc**, **lot**, **serial**, **expiration_date**, **order_number**... |
| `uuid` | `UUIDAnalyzer` | Lower case, with hyphens | version |
| `ip` | `IPAddressAnalyzer` | Shortest form | version, scope |
| `postal_code` | `PostalCodeAnalyzer(country=...)` | No space, upper case, zeros kept | country, area |

`phone` needs `pip install "whoosh-ng[phone]"`. Without `region`, only numbers that start with `+` are understood.

### Companies, people and products

| Name | Options | Canonical form | Components |
|---|---|---|---|
| `siren` | | 9 digits | |
| `siret` | | 14 digits | **siren**, nic |
| `vat` | `country` of the numbers written without one | `FR40303265045` | country, **national_number** (in France, the SIREN) |
| `iban` | | without spaces | country, bank_code |
| `nir` | `components` | without spaces | on request: sex, birth_year, birth_month, department |
| `isbn` | | 13 digits | **isbn10** |
| `issn` | | `0378-5955` | |
| `isrc` | | 12 characters | country, registrant, year, designation |
| `vin` | | 17 characters | wmi, vds, **vis** (the last eight) |
| `sku` | `separators`, `names` of the parts | `VISM620` | **parts**, or your names |

The VAT check digits are verified for Belgium, Denmark, France, Germany, Italy, Luxembourg, Poland and Portugal. Elsewhere only the form is, with the warning `format_only`. No service is called, so an identifier that is valid may not exist.

:::warning Private data
`iban` and `nir` are *sensitive*: they are found whole, never by a prefix, a wildcard or a component, and a dataset leaves them out until you choose otherwise. The French social security number (NIR) tells the sex, date and place of birth of a person, and French law restricts its use: check that you may process it before you index it. A field that is *stored* still shows its value in the results.
:::

### Customs and international trade

| Name | Options | Canonical form | Components |
|---|---|---|---|
| `incoterm` | | `FCA Rouen` | **rule**, place, version, group (`any`, `sea`) |
| `customs_code` | `region` (`EU` by default) | `1806101500` | chapter, **heading**, **subheading**, **cn**, **taric**, additional_code |
| `eori` | | `FR73282932000074` | country, **national_number** |
| `mrn` | | 18 characters | year, country, reference |
| `container` | | `CSQU3054383` | owner, category, **serial**, check_digit |

- **Customs codes** start with the six digits of the Harmonized System, the same everywhere. The European Union adds two (Combined Nomenclature), then two (TARIC), then additional codes. `1806` finds every product of this heading, `1806 10` every one of the subheading. For another tariff, `region="US"` for example, codes have up to 14 digits and the whole is `national_code`.
- **Incoterms**: the eleven rules of 2020, and those of former editions (`DAT`, `DDU`...) with the warning `former_rule`. `DAT` with `2020` is `partial`: this rule is not in that edition. The place is searched word by word, without accents.
- **MRN**: a wrong check digit gives `partial` and not `invalid`, as not all customs systems compute it in the same way.
- Whether a code exists in this year's tariff is not checked.

## What a search finds

- **The identifier, however it is written.** `06 12 34 56 78` and `+33612345678` find each other, and so do a UPC of 12 digits and the same EAN of 13. With a plain `QueryParser`, put quotes around a value that holds spaces.
- **A part of it.** `example.com` finds the addresses of this domain. A complete address finds this address only. `components=["domain"]` chooses what is indexed, `components=[]` indexes the canonical form alone.
- **A wrong value, as it was written.** Validation never stops an indexing and never corrects: an EAN with a wrong check digit is found by its own digits.

Case does not matter in a search. The parameters of a URL are not indexed, because they often hold keys or personal data.

## Validation

`result.validation` holds a `status` (`valid`, `invalid`, `partial`, `unknown`, `not_applicable`) and codes: `check_digit`, `length`, `no_scheme`, `no_region`... It tells the form, not that the address or the product exists. No network call is made. The value never appears in an error, a log or the `repr` of a result.

## GS1-128 barcodes

`gs1` reads the content of GS1-128 (formerly EAN-128), GS1 DataMatrix and GS1 QR codes, as printed with parentheses or as sent by a scanner (`]C1`, and the separator `GS` or its usual writings, `<GS>`, `{GS}`, `[FNC1]`). Pictures are not decoded.

```python
from whoosh_modern.analysis.structured import GS1Analyzer, parse_gs1

for element in parse_gs1("(01)03017620422003(10)LOT26A(17)261231(3102)001250"):
    print(element.ai, element.name, element.data, element.error)
# 01 gtin 03017620422003
# 10 lot LOT26A
# 17 expiration_date 2026-12-31
# 3102 net_weight_kg 12.50
```

- All 232 Application Identifiers of the GS1 dictionary are known, with their lengths, characters, check digits and dates. `extra=("91 N..10 pallet_position",)` adds yours.
- `(10)LOT26A` finds the lot and not a serial number of the same text. Several elements must all be there, in any order. Products, pallets, lots, serial numbers, orders and expiration dates are also found by their value alone.
- A wrong element does not hide the others: the status is `partial`, and the warning names it (`check_digit:01`).

## In a dataset

`analyze()` recognizes these types from the values of a column, and from its name when the values are not enough: `FieldReport.logical_type`. The proposed mapping then keeps the values as text, even when a file shows them as numbers, and adds a facet when several rows share a domain or a department:

```python
from whoosh_modern.datasets.propose import file_ref, propose_dataset

dataset = propose_dataset("clients", file_ref("clients.csv"))
# ean  -> text, analyzer "gtin"          mail        -> text, analyzer "email"
# tel  -> text, analyzer "phone"         mail_domain -> keyword, component "domain"
```

`detect_identifier(values, name)` gives the same answer for a list of values, or `None`. Postal codes need a column name that says so, and national phone numbers too: digits alone prove nothing. Countries are tried in the order of `COUNTRIES`, France first; Studio lets you change the country.

`parse_query()` and Studio also look for a whole query as an identifier: `06 12 34 56 78` needs no quotes there.

## Choose how to search

When the application knows what it is given, `StructuredQuery` says how to look for it:

```python
from whoosh_modern.analysis.structured import StructuredQuery

StructuredQuery("phone", "06 12 34 56 78").build(schema)
StructuredQuery("email", "acme.fr", mode="component").build(schema)
StructuredQuery("sku", "VIS-M", mode="partial").build(schema)
StructuredQuery("sku", "VISM620", mode=["exact", "normalized", "component"]).build(schema)
```

| Mode | Finds | Score |
|---|---|---|
| `exact` | the value as it is, never rewritten: a valid identifier is found in its canonical form only | 4 |
| `normalized` (default) | the identifier, whatever its writing | 3 |
| `component` | the documents that have this part | 1 |
| `partial` | terms that start with these characters, or with `match="suffix"` or `"contains"`, end with or hold them; three characters at least, never on a sensitive identifier | 0.5 |

With several modes, a document counts once, with its best score; `weights={"component": 2}` changes the scores. `exact` and `normalized` find nothing for a value that is not a complete identifier. An analyzer that checks nothing, such as `sku` without names, cannot tell a part from a whole.

A preset limits the detection to what an application holds: `detect_identifier(values, name, registry=StructuredAnalyzerRegistry.preset("trade"))`. Presets: `catalog`, `contacts`, `logistics`, `trade`, `vehicles`, `technical`.

An analyzer costs from 6 to 20 µs per value, and about 70 µs for a GS1-128 barcode of six elements or a phone number, against 4 to 8 µs for the standard text analyzer. Measure yours with `python -m benchmark.bench_identifiers`.

## Your own identifiers

[Custom identifiers](custom-identifiers.md) shows how to describe one without code, and how to share analyzers as a package. In short:


```python
from whoosh_modern.analysis.structured import StructuredAnalyzer, get_registry

class BinAnalyzer(StructuredAnalyzer):
    name = "warehouse_bin"
    searchable = ("aisle",)            # components to index

    def normalize(self, value):
        return value.strip().upper().replace(" ", "")

    def extract(self, value):
        return {"aisle": self.normalize(value)[:3]}

get_registry().register(BinAnalyzer)
```

Everything else has a default. `get_registry().create("phone", {"region": "FR"})` builds an analyzer from a configuration. An index keeps the analyzer it was made with; the class must be importable to open it.
