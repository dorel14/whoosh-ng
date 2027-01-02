"""Cost of the structured analyzers, next to the standard text analyzer.

Run with ``python -m benchmark.bench_identifiers``. Times are for one value, the
best of five runs.
"""

from __future__ import annotations

import timeit
from collections.abc import Callable

from whoosh.analysis import StandardAnalyzer
from whoosh_modern.analysis.structured import (
    StructuredAnalyzerBuilder,
    get_registry,
)

VALUES = {
    "email": "jean.dupont@example.com",
    "gtin": "3017620422003",
    "siret": "73282932000074",
    "vat": "FR40303265045",
    "iban": "FR1420041010050500013M02606",
    "customs_code": "1806101500",
    "incoterm": "DAP Lyon, Incoterms 2020",
    "url": "https://example.com/a/b?c=d",
    "gs1": "(01)03017620422003(10)LOT26A(17)261231(21)SERIAL123(3102)001250(37)12",
    "phone": "+33 6 12 34 56 78",
}


def _time(action: Callable[[], object], number: int = 2000) -> float:
    """Return microseconds per call."""
    return min(timeit.repeat(action, number=number, repeat=5)) / number * 1e6


def main() -> None:
    """Print one line per analyzer."""
    registry = get_registry()
    analyzers = {name: registry.create(name) for name in VALUES}
    analyzers["custom"] = (
        StructuredAnalyzerBuilder("location")
        .strip()
        .uppercase()
        .remove(" -")
        .pattern(r"WH(?P<site>\d{2})(?P<aisle>[A-Z])(?P<rack>\d{3})")
        .search_by("site")
        .build()
    )
    values = {**VALUES, "custom": "wh-01 a-123"}
    standard = StandardAnalyzer()
    print(f"{'analyzer':<14}{'text':>9}{'tokens':>9}{'validate':>10}{'normalize':>11}   (µs)")
    for name, analyzer in analyzers.items():
        value = values[name]
        row = (
            _time(lambda v=value: [t.text for t in standard(v)]),
            _time(lambda a=analyzer, v=value: [t.text for t in a(v)]),
            _time(lambda a=analyzer, v=value: a.validate(v)),
            _time(lambda a=analyzer, v=value: a.normalize(v)),
        )
        print(f"{name:<14}{row[0]:>9.1f}{row[1]:>9.1f}{row[2]:>10.1f}{row[3]:>11.1f}")


if __name__ == "__main__":
    main()
