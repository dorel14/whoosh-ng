"""Encryption key providers and encrypted storage.

This module holds no cipher: :class:`EncryptedStorage` needs one from a
cryptography library. To protect an index at rest, encrypt the volume that
holds it.

Experimental: not used by ``whoosh.index.create_in`` or ``open_dir``,
which use ``whoosh.filedb.filestore`` storages. The API may change
without a deprecation period.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any, Protocol


class KeyProvider(ABC):
    """Abstract base class for encryption key providers.

    A key provider is responsible for supplying the encryption key used by
    :class:`EncryptedStorage`. Sub-classes can fetch keys from environment
    variables, a key management service, or any other source.
    """

    @abstractmethod
    def get_key(self) -> bytes:
        """Return the encryption key as bytes."""
        raise NotImplementedError


class Cipher(Protocol):
    """What :class:`EncryptedStorage` needs of a cipher."""

    def encrypt(self, data: bytes) -> bytes:
        """Return ``data`` encrypted."""
        ...

    def decrypt(self, data: bytes) -> bytes:
        """Return the data that :meth:`encrypt` was given."""
        ...


class EncryptedStorage:
    """Wrapper around a storage backend that encrypts/decrypts data.

    This is intentionally a thin wrapper: it delegates all storage operations
    to an underlying storage instance and only applies encryption to bytes
    passing through ``write``/``read``. It does not replace the storage
    backend; it wraps it.

    Args:
        storage: The storage that holds the encrypted data.
        key_provider: Gives the key that ``cipher`` receives.
        cipher: Called with the key, returns a :class:`Cipher`. Use an
            authenticated one, such as AES-GCM, with a new nonce at each call.

    Raises:
        ValueError: Without a cipher, or if the key is empty. Earlier versions
            fell back on a XOR with the key, which protects nothing.
    """

    def __init__(
        self,
        storage: Any,
        key_provider: KeyProvider,
        cipher: Callable[[bytes], Cipher] | None = None,
    ) -> None:
        if cipher is None:
            raise ValueError(
                "EncryptedStorage needs a cipher, such as AES-GCM from a cryptography library"
            )
        key = key_provider.get_key()
        if not key:
            raise ValueError("the encryption key is empty")
        self._storage = storage
        self._key_provider = key_provider
        self._cipher = cipher(key)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._storage, name)

    def write(self, name: str, data: bytes) -> None:
        self._storage.write(name, self._cipher.encrypt(data))

    def read(self, name: str) -> bytes:
        return self._cipher.decrypt(self._storage.read(name))

    def close(self) -> None:
        if hasattr(self._storage, "close"):
            self._storage.close()
