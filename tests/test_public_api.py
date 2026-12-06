"""Check that every name in a package ``__all__`` resolves."""

import importlib
import pkgutil

import pytest

import whoosh_modern


def _packages():
    names = ["whoosh"]
    names += [
        f"whoosh_modern.{m.name}" for m in pkgutil.iter_modules(whoosh_modern.__path__) if m.ispkg
    ]
    return names


@pytest.mark.parametrize("name", _packages())
def test_all_names_resolve(name):
    try:
        mod = importlib.import_module(name)
    except ImportError as exc:  # optional dependency missing
        pytest.skip(f"cannot import {name}: {exc}")
    exported = getattr(mod, "__all__", None)
    assert exported is not None, f"{name} has no __all__"
    missing = [n for n in exported if not hasattr(mod, n)]
    assert not missing, f"{name}.__all__ has unresolved names: {missing}"
