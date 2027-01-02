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
| `uuid` | `UUIDAnalyzer` | Lower case, with hyphens | version |
| `ip` | `IPAddressAnalyzer` | Shortest form | version, scope |
| `postal_code` | `PostalCodeAnalyzer(country=...)` | No space, upper case, zeros kept | country, area |

`phone` needs `pip install "whoosh-ng[phone]"`. Without `region`, only numbers that start with `+` are understood.

## What a search finds

- **The identifier, however it is written.** `06 12 34 56 78` and `+33612345678` find each other, and so do a UPC of 12 digits and the same EAN of 13. With a plain `QueryParser`, put quotes around a value that holds spaces.
- **A part of it.** `example.com` finds the addresses of this domain. A complete address finds this address only. `components=["domain"]` chooses what is indexed, `components=[]` indexes the canonical form alone.
- **A wrong value, as it was written.** Validation never stops an indexing and never corrects: an EAN with a wrong check digit is found by its own digits.

Case does not matter in a search. The parameters of a URL are not indexed, because they often hold keys or personal data.

## Validation

`result.validation` holds a `status` (`valid`, `invalid`, `partial`, `unknown`, `not_applicable`) and codes: `check_digit`, `length`, `no_scheme`, `no_region`... It tells the form, not that the address or the product exists. No network call is made. The value never appears in an error, a log or the `repr` of a result.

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

## Your own identifiers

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
