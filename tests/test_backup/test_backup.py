"""Tests for index backup and restore (BKP-1)."""

from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import create_in, open_dir
from whoosh.qparser import QueryParser
from whoosh_modern.backup import (
    BackupNotFoundError,
    IndexLockedError,
    IntegrityError,
    LocalDestination,
    ManifestError,
    RestoreError,
    SignatureError,
    SnapshotError,
    TargetBusyError,
    backup_index,
    restore_index,
    take_snapshot,
    verify_backup,
)
from whoosh_modern.backup.manifest import object_key

SCHEMA = fields.Schema(id=fields.ID(stored=True, unique=True), body=fields.TEXT(stored=True))


def _make_index(path: Path, n: int = 20, batches: int = 1):
    path.mkdir(parents=True, exist_ok=True)
    ix = create_in(str(path), SCHEMA)
    for b in range(batches):
        with ix.writer() as w:
            for i in range(n):
                w.add_document(id=f"{b}-{i}", body=f"hello world batch{b} item{i}")
    return ix


def _search(path: Path, text: str = "hello") -> list[str]:
    ix = open_dir(str(path))
    try:
        with ix.searcher() as s:
            hits = s.search(QueryParser("body", ix.schema).parse(text), limit=None)
            return sorted(h["id"] for h in hits)
    finally:
        ix.close()


@pytest.fixture
def dest(tmp_path: Path) -> LocalDestination:
    return LocalDestination(tmp_path / "archive")


def test_roundtrip_identical_search(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src", batches=3)
    with ix.writer() as w:
        w.delete_by_term("id", "0-3")
    manifest = backup_index(ix, dest)
    assert manifest.generation >= 1
    assert manifest.files
    restored = restore_index(dest, manifest.backup_id, tmp_path / "out")
    assert restored.backup_id == manifest.backup_id
    assert _search(tmp_path / "out") == _search(tmp_path / "src")
    assert "0-3" not in _search(tmp_path / "out")
    assert not [p for p in (tmp_path).iterdir() if p.name.startswith(".")]


def test_backup_from_directory_and_latest(tmp_path: Path, dest: LocalDestination) -> None:
    _make_index(tmp_path / "src")
    m = backup_index(str(tmp_path / "src"), dest)
    restore_index(dest, None, tmp_path / "out")
    assert _search(tmp_path / "out") == _search(tmp_path / "src")
    assert verify_backup(dest).backup_id == m.backup_id
    assert not any(n.startswith(".bkp-staging") for n in os.listdir(tmp_path / "src"))


def test_empty_index(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src", n=0, batches=0)
    m = backup_index(ix, dest)
    assert len(m.files) == 1
    restore_index(dest, m.backup_id, tmp_path / "out")
    assert _search(tmp_path / "out") == []


def test_consistent_under_concurrent_commits(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src", n=5)
    stop = threading.Event()
    errors: list[BaseException] = []

    def writer() -> None:
        i = 0
        while not stop.is_set() and i < 200:
            try:
                with ix.writer(timeout=10) as w:
                    w.add_document(id=f"w{i}", body="hello concurrent")
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
                return
            i += 1

    t = threading.Thread(target=writer, daemon=True)
    t.start()
    try:
        manifests = [backup_index(ix, dest) for _ in range(4)]
    finally:
        stop.set()
        t.join(timeout=60)
    assert not t.is_alive()
    assert not errors
    for n, m in enumerate(manifests):
        out = tmp_path / f"out{n}"
        restore_index(dest, m.backup_id, out)
        ids = _search(out)
        assert {f"0-{i}" for i in range(5)} <= set(ids)  # opens and searches cleanly


def test_flipped_byte_refused(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    m = backup_index(ix, dest)
    seg = next(f for f in m.files if f.path.endswith(".seg") or not f.path.endswith(".toc"))
    p = dest.root / object_key(seg.sha256)
    data = bytearray(p.read_bytes())
    data[len(data) // 2] ^= 0xFF
    p.write_bytes(bytes(data))
    with pytest.raises(IntegrityError):
        verify_backup(dest, m.backup_id)
    out = tmp_path / "out"
    with pytest.raises(IntegrityError):
        restore_index(dest, m.backup_id, out)
    assert not out.exists()
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


def test_hmac(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    m = backup_index(ix, dest, hmac_key=b"k1")
    assert m.signed
    verify_backup(dest, m.backup_id, hmac_key=b"k1")
    with pytest.raises(SignatureError):
        verify_backup(dest, m.backup_id, hmac_key=b"other")
    with pytest.raises(SignatureError):
        restore_index(dest, m.backup_id, tmp_path / "out", hmac_key=b"other")
    assert not (tmp_path / "out").exists()
    restore_index(dest, m.backup_id, tmp_path / "out", hmac_key=b"k1")
    # unsigned backup with a key is refused
    ix2 = _make_index(tmp_path / "src2")
    m2 = backup_index(ix2, dest)
    with pytest.raises(SignatureError):
        verify_backup(dest, m2.backup_id, hmac_key=b"k1")


def test_tampered_manifest_with_hmac(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    m = backup_index(ix, dest, hmac_key=b"k")
    mp = dest.root / m.backup_id / "manifest.json"
    mp.write_bytes(mp.read_bytes().replace(b'"kind":"full"', b'"kind":"fule"'))
    with pytest.raises(SignatureError):
        verify_backup(dest, m.backup_id, hmac_key=b"k")


def test_target_intact_on_failure(tmp_path: Path, dest: LocalDestination) -> None:
    _make_index(tmp_path / "src", n=3)
    m = backup_index(str(tmp_path / "src"), dest)
    _make_index(tmp_path / "target", n=7)
    before = _search(tmp_path / "target")
    p = dest.root / object_key(m.files[0].sha256)
    p.write_bytes(p.read_bytes()[:-1] + b"\x00")
    with pytest.raises(IntegrityError):
        restore_index(dest, m.backup_id, tmp_path / "target")
    assert _search(tmp_path / "target") == before
    assert not [p for p in tmp_path.iterdir() if ".restore-" in p.name or ".old-" in p.name]


def test_restore_replaces_existing_index(tmp_path: Path, dest: LocalDestination) -> None:
    _make_index(tmp_path / "src", n=3)
    m = backup_index(str(tmp_path / "src"), dest)
    _make_index(tmp_path / "target", n=7)
    restore_index(dest, m.backup_id, tmp_path / "target")
    assert _search(tmp_path / "target") == _search(tmp_path / "src")


def test_restore_refuses_foreign_directory(tmp_path: Path, dest: LocalDestination) -> None:
    from whoosh_modern.backup import RestoreError

    _make_index(tmp_path / "src")
    m = backup_index(str(tmp_path / "src"), dest)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "precious.txt").write_text("x")
    with pytest.raises(RestoreError):
        restore_index(dest, m.backup_id, tmp_path / "other")
    assert (tmp_path / "other" / "precious.txt").exists()


def test_hardlink_fallback_copies(
    tmp_path: Path, dest: LocalDestination, monkeypatch: pytest.MonkeyPatch
) -> None:
    ix = _make_index(tmp_path / "src", batches=2)

    def boom(*a: object, **k: object) -> None:
        raise OSError("no hard links")

    monkeypatch.setattr(os, "link", boom)
    snap = take_snapshot(ix)
    try:
        assert snap.linked is False
        assert set(snap.files) == set(os.listdir(snap.directory))
    finally:
        snap.cleanup()
    m = backup_index(ix, dest)
    restore_index(dest, m.backup_id, tmp_path / "out")
    assert _search(tmp_path / "out") == _search(tmp_path / "src")


def test_snapshot_uses_links_and_survives_cleanup(tmp_path: Path) -> None:
    ix = _make_index(tmp_path / "src")
    snap = take_snapshot(ix)
    try:
        assert snap.linked is True
        with ix.writer() as w:
            w.add_document(id="new", body="hello")
        ix.optimize()  # merges segments: old files are cleaned
        assert all((snap.directory / f).is_file() for f in snap.files)
    finally:
        snap.cleanup()


def test_backup_fails_when_writer_holds_lock(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    w = ix.writer()
    try:
        with pytest.raises(IndexLockedError):
            backup_index(ix, dest, lock_timeout=0.2)
    finally:
        w.cancel()
    assert dest.list() == []


def test_restore_refused_while_target_locked(tmp_path: Path, dest: LocalDestination) -> None:
    _make_index(tmp_path / "src", n=3)
    m = backup_index(str(tmp_path / "src"), dest)
    ix = _make_index(tmp_path / "target", n=7)
    before = _search(tmp_path / "target")
    w = ix.writer()
    try:
        with pytest.raises(TargetBusyError):
            restore_index(dest, m.backup_id, tmp_path / "target")
    finally:
        w.cancel()
    assert _search(tmp_path / "target") == before


def test_swap_failure_rolls_back(
    tmp_path: Path, dest: LocalDestination, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_index(tmp_path / "src", n=3)
    m = backup_index(str(tmp_path / "src"), dest)
    _make_index(tmp_path / "target", n=7)
    before = _search(tmp_path / "target")
    real = os.rename
    calls = {"n": 0}

    def flaky(a: object, b: object) -> None:
        calls["n"] += 1
        if calls["n"] == 2:  # second rename: tmp -> target
            raise PermissionError("in use")
        real(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "rename", flaky)
    with pytest.raises(TargetBusyError):
        restore_index(dest, m.backup_id, tmp_path / "target")
    monkeypatch.undo()
    assert _search(tmp_path / "target") == before


def test_partial_backup_is_not_restorable(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    m = backup_index(ix, dest)
    (dest.root / m.backup_id / "manifest.json").unlink()
    with pytest.raises(BackupNotFoundError):
        restore_index(dest, m.backup_id, tmp_path / "out")
    with pytest.raises(BackupNotFoundError):
        restore_index(dest, None, tmp_path / "out")


def test_unsafe_manifest_path_rejected(tmp_path: Path, dest: LocalDestination) -> None:
    ix = _make_index(tmp_path / "src")
    m = backup_index(ix, dest)
    mp = dest.root / m.backup_id / "manifest.json"
    mp.write_bytes(mp.read_bytes().replace(b'"path":"index/', b'"path":"index/../', 1))
    with pytest.raises(ManifestError):
        restore_index(dest, m.backup_id, tmp_path / "out")


def test_destination_key_validation(dest: LocalDestination) -> None:
    from whoosh_modern.backup import DestinationError

    for bad in ("../x", "/abs", "a//b", ""):
        with pytest.raises(DestinationError):
            dest.exists(bad)
    with pytest.raises(DestinationError):
        dest.open_read("missing/key")


def test_open_write_discards_on_error(dest: LocalDestination) -> None:
    def fail() -> None:
        with dest.open_write("a/b") as fh:
            fh.write(b"x")
            raise RuntimeError

    with pytest.raises(RuntimeError):
        fail()
    assert dest.list() == []
    with dest.open_write("a/b") as fh:
        fh.write(b"x")
    assert dest.list("a") == ["a/b"]
    dest.delete("a/b")
    dest.delete("a/b")
    assert dest.list() == []


def test_failed_rollback_keeps_original_index(
    tmp_path: Path, dest: LocalDestination, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_index(tmp_path / "src", n=3)
    m = backup_index(str(tmp_path / "src"), dest)
    _make_index(tmp_path / "target", n=7)
    before = _search(tmp_path / "target")
    real = os.rename
    calls = {"n": 0}

    def flaky(a: object, b: object) -> None:
        calls["n"] += 1
        if calls["n"] >= 2:  # swap and rollback both fail
            raise PermissionError("in use")
        real(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "rename", flaky)
    with pytest.raises(RestoreError, match="original index is kept at") as info:
        restore_index(dest, m.backup_id, tmp_path / "target")
    monkeypatch.undo()
    assert not isinstance(info.value, TargetBusyError)
    olds = [p for p in tmp_path.iterdir() if ".old-" in p.name]
    assert len(olds) == 1
    assert _search(olds[0]) == before


def test_snapshot_copy_failure_is_snapshot_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ix = _make_index(tmp_path / "src")

    def boom(*a: object, **k: object) -> None:
        raise OSError("boom")

    monkeypatch.setattr(os, "link", boom)
    monkeypatch.setattr("shutil.copyfile", boom)
    with pytest.raises(SnapshotError, match="Cannot copy"):
        take_snapshot(ix)
    assert not [p for p in (tmp_path / "src").iterdir() if p.name.startswith(".bkp-staging")]


def test_load_config_missing_listed_file_is_restore_error(
    monkeypatch: pytest.MonkeyPatch, dest: LocalDestination
) -> None:
    from types import SimpleNamespace

    from whoosh_modern.backup import RestoreError, restore

    manifest = SimpleNamespace(config_path="config.json", files=[])
    monkeypatch.setattr(restore, "load_manifest", lambda *_a, **_k: manifest)
    with pytest.raises(RestoreError, match="config.json"):
        restore.load_config(dest)


def test_unreadable_target_index_is_restore_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from whoosh_modern.backup import RestoreError, restore

    (tmp_path / "junk.txt").write_text("x")

    def boom(*_a: object) -> int:
        raise ValueError("corrupt")

    monkeypatch.setattr(restore, "latest_generation", boom)
    with pytest.raises(RestoreError, match="unreadable"):
        restore._check_target(tmp_path, "MAIN")


def test_unresolvable_hmac_key_is_backup_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from whoosh_modern.backup import BackupError
    from whoosh_modern.backup.app_state import resolve_hmac_key

    monkeypatch.delenv("WHOOSH_TEST_NO_SUCH_KEY", raising=False)
    cfg = SimpleNamespace(hmac_key="env:WHOOSH_TEST_NO_SUCH_KEY")
    with pytest.raises(BackupError, match="hmac_key"):
        resolve_hmac_key(None, cfg)
