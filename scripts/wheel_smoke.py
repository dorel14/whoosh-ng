"""Smoke test for an installed whoosh-ng wheel without optional extras.

Run with ``python -I scripts/wheel_smoke.py`` inside a clean virtual
environment where only the wheel is installed. It checks that the core and
``whoosh_modern`` packages import, that a create/add/search roundtrip works,
and that the optional ``whoosh_fastapi`` / ``whoosh_admin`` packages fail with
a clear ImportError naming the extra to install.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import importlib
import importlib.util
import tempfile


def check_roundtrip() -> None:
    """Create an index, add one document and search it."""
    from whoosh import fields, index, qparser

    schema = fields.Schema(title=fields.TEXT(stored=True), id=fields.ID(stored=True))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ix = index.create_in(tmp, schema)
        writer = ix.writer()
        writer.add_document(title="hello wheel smoke", id="1")
        writer.commit()
        with ix.searcher() as searcher:
            query = qparser.QueryParser("title", ix.schema).parse("wheel")
            hits = [hit["id"] for hit in searcher.search(query)]
        ix.close()
    assert hits == ["1"], hits


def check_optional(name: str, extra_hint: str) -> None:
    """Assert an optional package fails with a helpful ImportError.

    Args:
        name: Module to import.
        extra_hint: Substring the error message must contain.
    """
    if name == "whoosh_fastapi" and importlib.util.find_spec("fastapi") is not None:
        return
    try:
        importlib.import_module(name)
    except ImportError as exc:
        if extra_hint not in str(exc):
            raise AssertionError(f"{name}: unhelpful message: {exc}") from exc
    else:
        raise AssertionError(f"{name} imported without its extra installed")


def main() -> None:
    """Run all smoke checks."""
    import whoosh
    import whoosh_modern

    assert whoosh_modern is not None
    check_roundtrip()
    check_optional("whoosh_fastapi", "whoosh-ng[api]")
    check_optional("whoosh_admin", "whoosh-ng[api]")
    print(f"wheel smoke OK (whoosh {whoosh.__version__})")


if __name__ == "__main__":
    main()
