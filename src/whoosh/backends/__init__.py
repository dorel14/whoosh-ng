"""Experimental pluggable storage and search backends.

.. warning::

    This package is experimental. ``whoosh.index.create_in`` and
    ``whoosh.index.open_dir`` do not use it: indexes are read and written
    through the ``whoosh.filedb.filestore`` storages. ``SQLiteBackend`` is
    incomplete: some of its methods raise ``NotImplementedError``. The API
    may change without a deprecation period (see the API stability policy).
"""

from __future__ import annotations

from whoosh.backends.abc import Backend
from whoosh.backends.file import FileBackend
from whoosh.backends.lmdb import LmdbBackend
from whoosh.registry import BackendRegistry

__all__ = [
    "Backend",
    "FileBackend",
    "LmdbBackend",
    "BackendRegistry",
]

# Eagerly register the built-in file backend so it is available by name.
BackendRegistry.register("file", FileBackend, "whoosh")
BackendRegistry.register("lmdb", LmdbBackend, "whoosh")
