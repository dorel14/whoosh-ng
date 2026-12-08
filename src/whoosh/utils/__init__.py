"""Deprecated shim for ``whoosh.utils``: use :mod:`whoosh.util`.

All public names are re-exported from :mod:`whoosh.util.async_utils`. Nothing
in Whoosh-NG imports this package; importing it emits a ``DeprecationWarning``.
It will be removed in 7.0.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

import warnings

from whoosh.util.async_utils import (
    call_maybe_async,
    is_async_callable,
    maybe_await,
    run_async_from_sync,
    run_sync,
)

__all__ = [
    "run_sync",
    "maybe_await",
    "call_maybe_async",
    "is_async_callable",
    "run_async_from_sync",
]

warnings.warn(
    "whoosh.utils is deprecated and will be removed in 7.0; import from whoosh.util instead",
    DeprecationWarning,
    stacklevel=2,
)
