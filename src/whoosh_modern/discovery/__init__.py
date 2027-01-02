"""Schema discovery: analyze a source or documents into a :class:`SchemaReport`."""

from __future__ import annotations

from whoosh_modern.discovery.engine import analyze
from whoosh_modern.discovery.keys import KeyCheck, check_key, find_keys
from whoosh_modern.discovery.report import FieldReport, Provenance, SchemaReport

__all__ = [
    "FieldReport",
    "KeyCheck",
    "Provenance",
    "SchemaReport",
    "analyze",
    "check_key",
    "find_keys",
]
