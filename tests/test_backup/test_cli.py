"""Tests for the whoosh-ng-backup CLI."""

from __future__ import annotations

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.backup.cli import main

SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))


@pytest.fixture
def index_dir(tmp_path):
    d = tmp_path / "ix"
    d.mkdir()
    ix = create_in(str(d), SCHEMA)
    with ix.writer() as w:
        w.add_document(id="1", body="hello")
    ix.close()
    return d


def test_cli_roundtrip(index_dir, tmp_path, capsys, monkeypatch):
    dest = str(tmp_path / "dest")
    monkeypatch.setenv("BKP_KEY", "secret")
    assert main(["--hmac-key-env", "BKP_KEY", "create", str(index_dir), dest]) == 0
    backup_id = capsys.readouterr().out.split()[0]
    assert main(["list", dest]) == 0
    assert backup_id in capsys.readouterr().out
    assert main(["--hmac-key-env", "BKP_KEY", "verify", backup_id, dest]) == 0
    target = str(tmp_path / "restored")
    assert main(["--hmac-key-env", "BKP_KEY", "restore", backup_id, dest, target]) == 0
    assert main(["prune", dest, "--keep-last", "1"]) == 0


def test_cli_exit_codes(index_dir, tmp_path):
    dest = str(tmp_path / "dest")
    assert main(["verify", "nope", dest]) == 1  # unknown backup
    assert main(["--hmac-key-env", "UNSET_BKP_KEY_X", "list", dest]) == 1
    assert main(["prune", dest]) == 2  # no retention option
    assert main(["bogus"]) == 2
