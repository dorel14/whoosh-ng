"""Token helpers shared by the field profilers."""

from __future__ import annotations

from typing import Any


def copy_token(token: Any) -> Any:
    """Copy a Whoosh Token, which analyzers reuse; return other items as is.

    Args:
        token: An item yielded by an analyzer or a filter.

    Returns:
        A copy of ``token`` if it has a ``copy()`` method, else ``token``.
    """
    copy = getattr(token, "copy", None)
    return copy() if copy is not None else token
