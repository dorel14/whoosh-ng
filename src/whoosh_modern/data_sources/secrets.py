"""Masking of secrets in data source representations and logs.

Provides :func:`redact`, which hides passwords, tokens and API keys in
URLs, mappings and sequences, and :class:`RedactedDict`, a ``dict`` whose
``repr`` never shows secret values. Data sources and configuration objects
use them in ``__repr__``, ``metadata()``, ``name`` and log messages.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

__all__ = ["MASK", "RedactedDict", "is_sensitive_key", "redact", "redact_url"]

MASK = "***"

_SENSITIVE_MARKERS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "private_key",
)
_SENSITIVE_EXACT = frozenset({"auth", "pwd", "pass", "key"})
_URL_WITH_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)([^/\s:@]*):([^/\s@]*)@")
_KEY_VALUE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)(\s*=\s*)([^\s;&,]+)",
)


def is_sensitive_key(key: object) -> bool:
    """Return whether a mapping key names a secret.

    Args:
        key: The key to test; non-strings are never sensitive.

    Returns:
        ``True`` for names such as ``password``, ``api_key``, ``token``,
        ``authorization`` or ``auth`` (case and ``-`` / ``_`` insensitive).
    """
    if not isinstance(key, str):
        return False
    normalized = key.strip().lower().replace("-", "_")
    return normalized in _SENSITIVE_EXACT or any(m in normalized for m in _SENSITIVE_MARKERS)


def redact_url(value: str) -> str:
    """Mask credentials inside a URL or connection string.

    ``scheme://user:secret@host/db`` becomes ``scheme://user:***@host/db``
    and secret query parameters (``?api_key=...``) are masked as well.
    Text without credentials is returned unchanged.

    Args:
        value: A URL, DSN or free text.

    Returns:
        The text with secrets replaced by ``***``.
    """
    masked = _URL_WITH_USERINFO.sub(lambda m: f"{m.group(1)}{m.group(2)}:{MASK}@", value)
    masked = _KEY_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}", masked)
    if "?" in masked and "://" in masked:
        try:
            parts = urlsplit(masked)
            pairs = parse_qsl(parts.query, keep_blank_values=True)
        except ValueError:
            return masked
        if any(is_sensitive_key(k) for k, _ in pairs):
            query = urlencode([(k, MASK if is_sensitive_key(k) else v) for k, v in pairs], safe="*")
            masked = urlunsplit(parts._replace(query=query))
    return masked


def redact(value: Any) -> Any:
    """Return a copy of ``value`` with secrets masked.

    Strings are scanned for URL credentials; mappings have the values of
    sensitive keys (see :func:`is_sensitive_key`) replaced by ``***`` and
    their other values redacted recursively; lists, tuples and sets are
    processed element by element. Any other object is returned as is.

    Args:
        value: A string, mapping, sequence or any other value.

    Returns:
        A redacted copy; the input is never modified.

    Example:
        >>> redact("postgresql://bob:hunter2@db/app")
        'postgresql://bob:***@db/app'
        >>> redact({"user": "bob", "password": "x"})
        {'user': 'bob', 'password': '***'}
    """
    if isinstance(value, str):
        return redact_url(value)
    if isinstance(value, Mapping):
        return {
            k: MASK if is_sensitive_key(k) and v is not None else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return type(value)(redact(v) for v in value)
    return value


class RedactedDict(dict[str, Any]):
    """A ``dict`` whose ``repr`` and ``str`` mask secret values.

    Behaves like a normal dict (equality, indexing, iteration), so code
    reading ``auth["token"]`` keeps working, but printing it is safe.
    """

    def __repr__(self) -> str:
        """Return the masked representation.

        Returns:
            The repr of the redacted content.
        """
        return repr(redact(dict(self)))

    __str__ = __repr__
