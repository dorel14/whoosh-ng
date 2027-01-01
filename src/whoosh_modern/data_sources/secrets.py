"""Secret references and masking of secrets in representations and logs.

Credentials are never stored by whoosh-NG: a configuration holds a reference
(``env:VAR`` or ``keyring:service/user``) that :func:`resolve_secret` turns
into the value only when a connection is opened. A reference may be the whole
value or sit inside a longer string as ``${env:VAR}``, which is how a password
goes into a database URL.

Also provides :func:`redact`, which hides passwords, tokens and API keys in
URLs, mappings and sequences, and :class:`RedactedDict`, a ``dict`` whose
``repr`` never shows secret values. Data sources and configuration objects
use them in ``__repr__``, ``metadata()``, ``name`` and log messages.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from whoosh_modern.data_sources.errors import ConnectorUnavailable, SecretResolutionError

__all__ = [
    "MASK",
    "RedactedDict",
    "SecretRef",
    "holds_secret",
    "is_secret_ref",
    "is_sensitive_key",
    "redact",
    "redact_url",
    "resolve_secret",
    "resolve_secrets",
]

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


_ENV_REF = re.compile(r"env:([A-Za-z_][A-Za-z0-9_]*)")
_KEYRING_REF = re.compile(r"keyring:([^/\s]+)/(\S+)")
_INLINE_REF = re.compile(r"\$\{((?:env|keyring):[^}]+)\}")


@dataclass(frozen=True)
class SecretRef:
    """A reference to a secret kept outside the configuration.

    The reference text (``env:DB_PASSWORD``, ``keyring:whoosh/db``) is not
    secret and is shown by ``repr``; the value is read only by
    :meth:`resolve`.

    Attributes:
        ref: ``env:VAR`` or ``keyring:service/user``.
    """

    ref: str

    def __post_init__(self) -> None:
        """Check the reference syntax.

        Raises:
            SecretResolutionError: If ``ref`` is neither ``env:`` nor ``keyring:``.
        """
        if not is_secret_ref(self.ref):
            raise SecretResolutionError(
                f"Invalid secret reference {self.ref!r}: use env:VAR or keyring:service/user",
                field="secret",
            )

    def resolve(self) -> str:
        """Return the secret value.

        Returns:
            The value of the environment variable or keyring entry.

        Raises:
            SecretResolutionError: If the variable or entry is missing.
            ConnectorUnavailable: If ``keyring:`` is used and the ``keyring``
                package is not installed.
        """
        return resolve_secret(self.ref)


def is_secret_ref(value: Any) -> bool:
    """Return whether ``value`` is a whole ``env:`` or ``keyring:`` reference.

    Args:
        value: Any object; only strings can be references.

    Returns:
        ``True`` for ``env:VAR`` and ``keyring:service/user``.
    """
    return isinstance(value, str) and bool(
        _ENV_REF.fullmatch(value) or _KEYRING_REF.fullmatch(value)
    )


def holds_secret(value: str) -> bool:
    """Return whether ``value`` holds a credential written in clear.

    References are not credentials, alone (``env:DB_URL``) or inside a longer
    string (``postgresql://app:${env:DB_PASSWORD}@db/shop``).

    Args:
        value: A URL, DSN or free text.
    """
    if is_secret_ref(value):
        return False
    masked = _INLINE_REF.sub(MASK, value)
    return redact_url(masked) != masked


def resolve_secret(ref: str | SecretRef) -> str:
    """Resolve one reference to its value.

    Args:
        ref: ``env:VAR``, ``keyring:service/user`` or a :class:`SecretRef`.

    Returns:
        The secret value.

    Raises:
        SecretResolutionError: If the reference is malformed or the secret
            is missing or empty. The message holds the reference only.
        ConnectorUnavailable: If ``keyring`` is needed but not installed.
    """
    text = ref.ref if isinstance(ref, SecretRef) else ref
    match = _ENV_REF.fullmatch(text) if isinstance(text, str) else None
    if match:
        value = os.environ.get(match.group(1))
        if not value:
            raise SecretResolutionError(
                f"Environment variable {match.group(1)!r} is not set (secret {text!r})",
                field="secret",
            )
        return value
    match = _KEYRING_REF.fullmatch(text) if isinstance(text, str) else None
    if match:
        try:
            import keyring
        except ImportError as exc:
            raise ConnectorUnavailable(
                f"Secret {text!r} needs the keyring package: pip install 'whoosh-ng[keyring]'",
                extra="keyring",
            ) from exc
        try:
            value = keyring.get_password(match.group(1), match.group(2))
        except Exception as exc:
            raise SecretResolutionError(
                f"Cannot read secret {text!r} from the keyring: {type(exc).__name__}",
                field="secret",
            ) from exc
        if not value:
            raise SecretResolutionError(f"No keyring entry for secret {text!r}", field="secret")
        return str(value)
    raise SecretResolutionError(
        f"Invalid secret reference {str(text)[:40]!r}: use env:VAR or keyring:service/user",
        field="secret",
    )


def resolve_secrets(value: str | SecretRef, *, encode: bool = True) -> str:
    """Resolve a whole reference, or every ``${env:VAR}`` inside a string.

    Inline values are percent-encoded, so a password holding ``@`` or ``/``
    stays valid inside a URL. A string without references is returned as is.

    Args:
        value: A reference, a URL or DSN with ``${...}`` placeholders, or
            plain text.
        encode: Percent-encode inline values. Pass ``False`` for a file
            path, which is not a URL.

    Returns:
        The text with every reference replaced by its secret.

    Raises:
        SecretResolutionError: If a reference cannot be resolved.
        ConnectorUnavailable: If ``keyring`` is needed but missing.

    Example:
        >>> os.environ["DB_PASS"] = "p@ss"
        >>> resolve_secrets("postgresql://bob:${env:DB_PASS}@db/app")
        'postgresql://bob:p%40ss@db/app'
    """
    if isinstance(value, SecretRef) or is_secret_ref(value):
        return resolve_secret(value)
    if not encode:
        return _INLINE_REF.sub(lambda m: resolve_secret(m.group(1)), value)
    return _INLINE_REF.sub(lambda m: quote(resolve_secret(m.group(1)), safe=""), value)
