"""Restricted unpickling for index files.

Opening an index directory unpickles the schema and the segment list stored in
the TOC file; reading postings blocks, inlined term infos and stored fields
(``PickleColumn``) unpickles more data. A plain ``pickle.loads`` on
attacker-controlled bytes executes arbitrary code, so this module provides a
``pickle.Unpickler`` subclass whose ``find_class`` only resolves an allowlist of
globals: classes and functions defined in ``whoosh`` / ``whoosh_modern`` (plus
any prefix registered with ``register_safe_module``), a small set of harmless
stdlib types, and NumPy array/scalar reconstructors.

The module only depends on the standard library so it can live in the core.
Writing is unchanged (still plain pickle); only reading is restricted.

Set the environment variable ``WHOOSH_NG_UNSAFE_PICKLE=1`` to fall back to the
standard unpickler (a warning is logged once).

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import _compat_pickle
import io
import logging
import os
import pickle
from typing import Any, BinaryIO

__all__ = [
    "RestrictedUnpickler",
    "UnsafePickleError",
    "check_global",
    "register_safe_module",
    "safe_load",
    "safe_loads",
]

_log = logging.getLogger(__name__)

_ENV_VAR = "WHOOSH_NG_UNSAFE_PICKLE"

# Module prefixes whose attributes may be unpickled. A trailing "." means
# "this package and any submodule"; the bare package name is matched exactly too.
_SAFE_PREFIXES: list[str] = ["whoosh", "whoosh_modern"]

# Built-in trusted packages contain helpers with side effects (file, SQL,
# network I/O) that REDUCE could invoke. For them only classes are allowed,
# plus plain functions from pure text-processing packages (stemmers such as
# ``whoosh.lang.porter.stem`` are stored by reference in analyzers).
# Prefixes added via register_safe_module() are trusted fully.
_BUILTIN_PREFIXES: frozenset[str] = frozenset({"whoosh", "whoosh_modern"})
_FUNCTION_PREFIXES: tuple[str, ...] = ("whoosh.lang", "whoosh.analysis", "whoosh.support")

# Exact (module, name) pairs from the stdlib that real schemas reference.
_SAFE_GLOBALS: dict[str, frozenset[str]] = {
    "builtins": frozenset(
        {
            "set",
            "frozenset",
            "dict",
            "list",
            "tuple",
            "str",
            "bytes",
            "bytearray",
            "int",
            "float",
            "complex",
            "bool",
            "slice",
            "range",
            "object",
        }
    ),
    "collections": frozenset({"OrderedDict", "defaultdict", "deque"}),
    "datetime": frozenset({"datetime", "date", "time", "timedelta", "timezone", "tzinfo"}),
    "decimal": frozenset({"Decimal"}),
    "copyreg": frozenset({"_reconstructor"}),
    "re": frozenset({"_compile"}),
    "functools": frozenset({"partial"}),
    "array": frozenset({"array", "_array_reconstructor"}),
    "_codecs": frozenset({"encode"}),
    "fractions": frozenset({"Fraction"}),
    # NumPy arrays and scalars stored in STORED/VECTOR fields. These helpers only
    # build ndarray/dtype objects (same allowlist as PyTorch ``weights_only``);
    # object-dtype contents are still unpickled through this restricted loader.
    # numpy 1.x pickles reference ``numpy.core``, numpy 2.x ``numpy._core``.
    # float32/float16 are scalar type constructors with no side effects;
    # VectorColumn of whoosh-ng 7.0.x pickled them in the schema (#572).
    "numpy": frozenset({"ndarray", "dtype", "float32", "float16"}),
    "numpy.core.multiarray": frozenset({"_reconstruct", "scalar"}),
    "numpy._core.multiarray": frozenset({"_reconstruct", "scalar"}),
    "numpy.core.numeric": frozenset({"_frombuffer"}),
    "numpy._core.numeric": frozenset({"_frombuffer"}),
}

_warned_unsafe = False


class UnsafePickleError(pickle.UnpicklingError):
    """Raised when a pickle references a global that is not allowlisted."""


def register_safe_module(prefix: str) -> None:
    """Allow classes and functions of a package to be unpickled from indexes.

    Call this before opening an index whose schema uses custom analyzers,
    filters or fields defined in your own package.

    Args:
        prefix: Package or module name (for example ``"myapp.search"``). The
            module and all of its submodules become trusted.

    Raises:
        ValueError: If ``prefix`` is empty or a dangerous top-level stdlib name.

    Example:
        >>> register_safe_module("myapp.search")
    """
    prefix = prefix.strip().rstrip(".")
    if not prefix:
        raise ValueError("prefix must be a non-empty module name")
    if prefix.split(".")[0] in {"os", "sys", "subprocess", "builtins", "posix", "nt", "shutil"}:
        raise ValueError(f"refusing to trust module {prefix!r}")
    if prefix not in _SAFE_PREFIXES:
        _SAFE_PREFIXES.append(prefix)


def _module_trusted(module: str) -> bool:
    return any(module == p or module.startswith(p + ".") for p in _SAFE_PREFIXES)


def check_global(module: str, name: str) -> None:
    """Raise ``UnsafePickleError`` unless ``module.name`` may be unpickled.

    Args:
        module: Module name as recorded in the pickle.
        name: Attribute name as recorded in the pickle.

    Raises:
        UnsafePickleError: If the global is not allowlisted.
    """
    if module in _SAFE_GLOBALS and name in _SAFE_GLOBALS[module]:
        return
    # A module trusted with register_safe_module() is trusted even when the
    # allowlist already names some of its globals (e.g. "numpy").
    if _module_trusted(module) and "." not in name:
        return
    raise UnsafePickleError(
        f"Refusing to unpickle {module}.{name}: not in the safe allowlist. "
        "Index files may only reference whoosh classes and a few stdlib/NumPy types. "
        "If this is a custom analyzer or field from a package you trust, call "
        f"whoosh.util.safe_pickle.register_safe_module({module.split('.')[0]!r}) "
        f"before opening the index, or set {_ENV_VAR}=1 to disable this check "
        "(unsafe: only for indexes you fully trust)."
    )


class RestrictedUnpickler(pickle.Unpickler):
    """Unpickler that only resolves allowlisted globals."""

    def find_class(self, module: str, name: str) -> Any:
        # Python 2 / protocol<3 pickles (Whoosh 2.7.x indexes) reference
        # ``__builtin__.long`` etc. Apply the same renaming pickle itself will
        # do so the allowlist is checked against the real target.
        if (module, name) in _compat_pickle.NAME_MAPPING:
            module, name = _compat_pickle.NAME_MAPPING[(module, name)]
        elif module in _compat_pickle.IMPORT_MAPPING:
            module = _compat_pickle.IMPORT_MAPPING[module]
        check_global(module, name)
        obj = super().find_class(module, name)
        # Reject names re-exported from untrusted modules (e.g. ``from os import
        # system`` inside a whoosh module): the object's home must be trusted too.
        if module not in _SAFE_GLOBALS:
            home = getattr(obj, "__module__", None)
            if not isinstance(home, str) or not _module_trusted(home):
                check_global(str(home), getattr(obj, "__name__", name))
            elif (
                not isinstance(obj, type)
                and _is_builtin_trusted(module)
                and not any(module == p or module.startswith(p + ".") for p in _FUNCTION_PREFIXES)
            ):
                raise UnsafePickleError(
                    f"Refusing to unpickle {module}.{name}: only classes, or functions "
                    "from whoosh.lang/whoosh.analysis/whoosh.support, may be referenced "
                    "by index files."
                )
        return obj


def _is_builtin_trusted(module: str) -> bool:
    """Return True if ``module`` is trusted only through a built-in prefix."""
    user_prefixes = [p for p in _SAFE_PREFIXES if p not in _BUILTIN_PREFIXES]
    if any(module == p or module.startswith(p + ".") for p in user_prefixes):
        return False
    return any(module == p or module.startswith(p + ".") for p in _BUILTIN_PREFIXES)


def _unsafe_enabled() -> bool:
    global _warned_unsafe
    if os.environ.get(_ENV_VAR, "").strip().lower() in {"1", "true", "yes", "on"}:
        if not _warned_unsafe:
            _warned_unsafe = True
            _log.warning(
                "%s is set: index schema/TOC files are unpickled WITHOUT restrictions. "
                "Opening an untrusted index can execute arbitrary code.",
                _ENV_VAR,
            )
        return True
    return False


def safe_load(fileobj: BinaryIO) -> Any:
    """Unpickle one object from a binary file with the allowlist enforced.

    Args:
        fileobj: Binary file positioned at the pickle.

    Returns:
        The unpickled object.

    Raises:
        UnsafePickleError: If the pickle references a disallowed global.
    """
    if _unsafe_enabled():
        return pickle.load(fileobj)
    return RestrictedUnpickler(fileobj).load()


def safe_loads(data: bytes) -> Any:
    """Unpickle bytes with the allowlist enforced.

    Args:
        data: Pickle bytes.

    Returns:
        The unpickled object.

    Raises:
        UnsafePickleError: If the pickle references a disallowed global.
    """
    if _unsafe_enabled():
        return pickle.loads(data)
    return RestrictedUnpickler(io.BytesIO(data)).load()
