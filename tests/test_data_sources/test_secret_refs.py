"""Tests for env:/keyring: secret references."""

from __future__ import annotations

import sys

import pytest

from whoosh_modern.data_sources.errors import ConnectorUnavailable, SecretResolutionError
from whoosh_modern.data_sources.secrets import (
    SecretRef,
    is_secret_ref,
    resolve_secret,
    resolve_secrets,
)


def test_env_ref_resolves(monkeypatch) -> None:
    monkeypatch.setenv("WNG_DB_URL", "sqlite:///x.db")
    assert resolve_secret("env:WNG_DB_URL") == "sqlite:///x.db"
    assert SecretRef("env:WNG_DB_URL").resolve() == "sqlite:///x.db"
    assert resolve_secrets("env:WNG_DB_URL") == "sqlite:///x.db"


def test_inline_ref_is_url_encoded(monkeypatch) -> None:
    monkeypatch.setenv("WNG_PW", "p@ss/w:rd")
    url = resolve_secrets("postgresql://bob:${env:WNG_PW}@db/app")
    assert url == "postgresql://bob:p%40ss%2Fw%3Ard@db/app"
    assert resolve_secrets("plain text") == "plain text"


def test_missing_env_names_the_ref_only(monkeypatch) -> None:
    monkeypatch.delenv("WNG_MISSING", raising=False)
    with pytest.raises(SecretResolutionError, match="WNG_MISSING"):
        resolve_secret("env:WNG_MISSING")


def test_is_secret_ref_and_bad_refs() -> None:
    assert is_secret_ref("env:A_B")
    assert is_secret_ref("keyring:svc/user")
    assert not is_secret_ref("envx:A")
    assert not is_secret_ref("sqlite://")
    assert not is_secret_ref(3)
    with pytest.raises(SecretResolutionError):
        SecretRef("literal-password")
    with pytest.raises(SecretResolutionError):
        resolve_secret("literal")


def test_keyring_missing_gives_clear_error(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "keyring", None)  # makes ``import keyring`` fail
    with pytest.raises(ConnectorUnavailable) as info:
        resolve_secret("keyring:whoosh/db")
    assert info.value.extra == "keyring"


def test_keyring_value_and_missing_entry(monkeypatch) -> None:
    class FakeKeyring:
        @staticmethod
        def get_password(service: str, user: str) -> str | None:
            return "s3cret" if (service, user) == ("whoosh", "db") else None

    monkeypatch.setitem(sys.modules, "keyring", FakeKeyring)
    assert resolve_secret("keyring:whoosh/db") == "s3cret"
    assert resolve_secrets("mysql://u:${keyring:whoosh/db}@h/d") == "mysql://u:s3cret@h/d"
    with pytest.raises(SecretResolutionError, match="other"):
        resolve_secret("keyring:whoosh/other")
