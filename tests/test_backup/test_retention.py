"""Tests for incremental content-addressed backups, retention and GC (BKP-3)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.backup import (
    BackupManifest,
    IntegrityError,
    LocalDestination,
    apply_retention,
    backup_index,
    collect_garbage,
    list_backups,
    restore_index,
    verify_backup,
)
from whoosh_modern.backup.manifest import object_key

SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))


def _commit(ix, tag: str) -> None:
    with ix.writer() as w:
        for i in range(10):
            w.add_document(id=f"{tag}-{i}", body=f"hello {tag} {i}")


def _objects(dest: LocalDestination) -> set[str]:
    return set(dest.list("objects/"))


def _manifest_at(dest: LocalDestination, backup_id: str, created_at: str, sha: str = "") -> None:
    files = ()
    if sha:
        from whoosh_modern.backup.manifest import ManifestFile

        files = (ManifestFile("index/x", 1, sha),)
    m = BackupManifest(backup_id, created_at, "t", "MAIN", 1, 3, "fp", files)
    with dest.open_write(f"{backup_id}/manifest.json") as out:
        out.write(m.to_bytes())


@pytest.fixture
def dest(tmp_path: Path) -> LocalDestination:
    return LocalDestination(tmp_path / "archive")


def test_second_backup_writes_only_new_objects(tmp_path: Path, dest: LocalDestination) -> None:
    ix = create_in(str(_mk(tmp_path)), SCHEMA)
    _commit(ix, "a")
    m1 = backup_index(ix, dest)
    first = _objects(dest)
    _commit(ix, "b")
    m2 = backup_index(ix, dest)
    new = _objects(dest) - first
    shared = {f.sha256 for f in m1.files} & {f.sha256 for f in m2.files}
    assert shared, "the first segment must be reused"
    assert {object_key(s) for s in shared} <= first
    assert len(new) == len({f.sha256 for f in m2.files} - {f.sha256 for f in m1.files})
    assert len(new) < len(m2.files)
    out = tmp_path / "out"
    restore_index(dest, m2.backup_id, out)
    verify_backup(dest, m1.backup_id)


def _mk(tmp_path: Path) -> Path:
    p = tmp_path / "src"
    p.mkdir()
    return p


def test_corrupted_object_detected_by_verify(tmp_path: Path, dest: LocalDestination) -> None:
    ix = create_in(str(_mk(tmp_path)), SCHEMA)
    _commit(ix, "a")
    m = backup_index(ix, dest)
    p = dest.root / object_key(m.files[-1].sha256)
    p.write_bytes(p.read_bytes()[:-1] + b"\x00")
    with pytest.raises(IntegrityError):
        verify_backup(dest, m.backup_id)


def test_list_backups_and_gc_preserves_referenced(tmp_path: Path, dest: LocalDestination) -> None:
    ix = create_in(str(_mk(tmp_path)), SCHEMA)
    _commit(ix, "a")
    m1 = backup_index(ix, dest)
    _commit(ix, "b")
    m2 = backup_index(ix, dest)
    assert [m.backup_id for m in list_backups(dest)] == [m1.backup_id, m2.backup_id]
    orphan = "objects/ff/" + "f" * 64
    with dest.open_write(orphan) as out:
        out.write(b"orphan")
    assert collect_garbage(dest, grace=3600) == []  # too young
    assert collect_garbage(dest, grace=0) == [orphan]
    verify_backup(dest, m1.backup_id)
    verify_backup(dest, m2.backup_id)


def test_retention_deletes_backup_and_its_exclusive_objects(
    tmp_path: Path, dest: LocalDestination
) -> None:
    ix = create_in(str(_mk(tmp_path)), SCHEMA)
    _commit(ix, "a")
    m1 = backup_index(ix, dest)
    _commit(ix, "b")
    m2 = backup_index(ix, dest)
    assert apply_retention(dest, keep_last=1, grace=0) == [m1.backup_id]
    assert _objects(dest) == {object_key(f.sha256) for f in m2.files}
    verify_backup(dest, m2.backup_id)
    restore_index(dest, m2.backup_id, tmp_path / "out")
    with pytest.raises(ValueError, match="keep_last"):
        apply_retention(dest)


def test_retention_keep_daily_weekly(dest: LocalDestination) -> None:
    stamps = {
        "a": "2026-12-01T08:00:00Z",  # Tuesday, week 49
        "b": "2026-12-01T20:00:00Z",  # same day, newer
        "c": "2026-12-02T08:00:00Z",  # Wednesday, same week
        "d": "2026-12-09T08:00:00Z",  # week 50
        "e": "2026-12-16T08:00:00Z",  # week 51
    }
    for bid, ts in stamps.items():
        _manifest_at(dest, bid, ts)
    # daily=2 keeps the newest of the 2 latest days (e, d)
    assert sorted(apply_retention(dest, keep_daily=2, grace=0)) == ["a", "b", "c"]
    for bid, ts in stamps.items():
        if bid in "abc":
            _manifest_at(dest, bid, ts)
    # weekly=2 keeps the newest of the 2 latest weeks (e, d); keep_last adds nothing new
    assert sorted(apply_retention(dest, keep_weekly=2, keep_last=1, grace=0)) == ["a", "b", "c"]
    # weekly=3 keeps one per week including the week of a/b/c (its newest is c)
    for bid in "abc":
        _manifest_at(dest, bid, stamps[bid])
    assert sorted(apply_retention(dest, keep_weekly=3, grace=0)) == ["a", "b"]


def test_gc_ignores_old_format_backups(dest: LocalDestination) -> None:
    sha = "ab" * 32
    _manifest_at(dest, "x", "2026-01-01T00:00:00Z", sha)
    with dest.open_write(object_key(sha)) as out:
        out.write(b"data")
    past = time.time() - 7200
    os.utime(dest.root / object_key(sha), (past, past))
    assert collect_garbage(dest, grace=3600) == []
