"""Encrypted storage: a real cipher is required."""

from __future__ import annotations

import pytest

from whoosh.backends.encryption import EncryptedStorage, KeyProvider


class StaticKeyProvider(KeyProvider):
    def __init__(self, key: bytes) -> None:
        self._key = key

    def get_key(self) -> bytes:
        return self._key


class _MemoryStorage:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.closed = False

    def write(self, name: str, data: bytes) -> None:
        self.data[name] = data

    def read(self, name: str) -> bytes:
        return self.data[name]

    def close(self) -> None:
        self.closed = True


class _FakeCipher:
    """Stands for the cipher of a library."""

    def __init__(self, key: bytes) -> None:
        self.key = key

    def encrypt(self, data: bytes) -> bytes:
        return self.key + data[::-1]

    def decrypt(self, data: bytes) -> bytes:
        return data.removeprefix(self.key)[::-1]


def test_uses_the_cipher_with_the_key() -> None:
    memory = _MemoryStorage()
    storage = EncryptedStorage(memory, StaticKeyProvider(b"k"), _FakeCipher)
    storage.write("a", b"hello")
    assert memory.data["a"] == b"kolleh"
    assert storage.read("a") == b"hello"
    assert storage.data is memory.data  # the rest goes to the storage
    with pytest.raises(AttributeError):
        _ = storage.nothing
    storage.close()
    assert memory.closed


def test_refuses_to_pretend() -> None:
    with pytest.raises(ValueError, match="needs a cipher"):
        EncryptedStorage(_MemoryStorage(), StaticKeyProvider(b"k"))
    with pytest.raises(ValueError, match="key is empty"):
        EncryptedStorage(_MemoryStorage(), StaticKeyProvider(b""), _FakeCipher)


def test_key_provider_is_abstract() -> None:
    with pytest.raises(TypeError):
        KeyProvider()  # type: ignore[abstract]
