"""Tests for 64-bit integer inference in SchemaDiscovery.from_sample."""

from __future__ import annotations

import pytest

from whoosh.fields import NUMERIC
from whoosh_modern.schema_discovery import SchemaDiscovery

BIG = 10_000_000_000


@pytest.mark.parametrize("options", [{}, {"stored": True}])
def test_wide_integers_get_64_bits(options: dict[str, bool]) -> None:
    schema = SchemaDiscovery.from_sample(
        [{"small": 1, "big": BIG}, {"small": 2, "big": 2}], **options
    )
    assert schema["big"].bits == 64
    assert schema["small"].bits == 32
    assert schema["big"].numtype is int
    # the widened field accepts the value
    schema["big"].prepare_number(BIG)


def test_bools_are_left_alone() -> None:
    schema = SchemaDiscovery.from_sample([{"b": True, "n": 1}])
    assert schema["b"].__class__.__name__ == "BOOLEAN"


def test_datetime_field_accepts_plain_date() -> None:
    from datetime import date, datetime

    from whoosh.fields import DATETIME

    field = DATETIME()
    assert field.prepare_datetime(date(2024, 3, 5)) == field.prepare_datetime(datetime(2024, 3, 5))
