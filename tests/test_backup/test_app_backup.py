"""Tests for application backup and restore (BKP-2)."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern import SearchApplication
from whoosh_modern.backup import (
    BackupError,
    DirectoryStore,
    FileStore,
    LocalDestination,
    ManifestError,
    RestoreError,
    SQLiteStore,
    TargetBusyError,
    backup_index,
    load_manifest,
    restore_index,
    sweep_staging,
    verify_backup,
)
from whoosh_modern.backup.manifest import BackupManifest, object_key
from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import Dataset, FieldMapping, FileDatasetStore, MappingSpec, SourceRef
from whoosh_modern.middleware.storage import FileStorageProvider
from whoosh_modern.sync import FileJobStore, SyncManager


def _mapping() -> MappingSpec:
    return MappingSpec(
        (
            FieldMapping("id", role="id", required=True, options={"unique": True}),
            FieldMapping("title", role="text"),
            FieldMapping("price", role="numeric", convert="float"),
        )
    )


def _make_db(path: Path) -> str:
    con = sqlite3.connect(path)
    con.execute("create table items (id integer primary key, title text, price real, ts integer)")
    con.executemany(
        "insert into items values (?,?,?,?)",
        [(1, "alpha", 1.5, 1), (2, "beta", 2.5, 2), (3, "gamma", 3.5, 3)],
    )
    con.commit()
    con.close()
    return f"sqlite:///{path.as_posix()}"


def _dataset(url: str) -> Dataset:
    return Dataset(
        name="items",
        source_ref=SourceRef(
            "sql_table",
            {"connection": url, "table": "items", "id_field": "id", "incremental_field": "ts"},
        ),
        id_field="id",
        mapping=_mapping(),
    )


class _EmptySource:
    """Source with the dataset schema and no document: sync fills the index."""

    name = "empty"

    def __init__(self, schema: Schema) -> None:
        self._schema = schema

    def discover_schema(self) -> Schema:
        return self._schema

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter(())

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        return iter(())

    def health_check(self) -> bool:
        return True


class _Env:
    """An application with checkpoints, datasets and sync jobs on disk."""

    def __init__(self, root: Path, config: Any = None) -> None:
        self.root = root
        self.db = _make_db(root / "src.db")
        self.ds = _dataset(self.db)
        self.datasets = FileDatasetStore(root / "ds")
        self.datasets.save(self.ds)
        self.jobs = FileJobStore(root / "jobs")
        self.checkpoints = FileCheckpointStore(root / "cp")
        self.app = SearchApplication(
            source=_EmptySource(self.ds.build_schema()),
            storage=FileStorageProvider(str(root / "index")),
            config=config,
        )
        self.app.build()
        self.manager = SyncManager(
            self.datasets, lambda _ds: self.app.index, self.jobs, self.checkpoints
        )

    def stores(self) -> list[Any]:
        return [
            DirectoryStore("checkpoints", self.root / "cp"),
            DirectoryStore("datasets", self.root / "ds"),
            DirectoryStore("jobs", self.root / "jobs"),
        ]

    def titles(self) -> set[str]:
        with self.app.index.searcher() as s:
            return {d["title"] for d in s.documents()}

    def sql(self, statement: str) -> None:
        con = sqlite3.connect(self.db.removeprefix("sqlite:///"))
        con.execute(statement)
        con.commit()
        con.close()


@pytest.fixture
def env(tmp_path: Path) -> Iterator[_Env]:
    e = _Env(tmp_path)
    yield e
    e.app.close()


@pytest.fixture
def dest(tmp_path: Path) -> LocalDestination:
    return LocalDestination(tmp_path / "archive")


def test_app_roundtrip_then_incremental_resumes(env: _Env, dest: LocalDestination) -> None:
    env.manager.run("items")
    assert env.titles() == {"alpha", "beta", "gamma"}
    manifest = env.app.backup(dest, stores=env.stores())
    assert {s.name for s in manifest.stores} == {"checkpoints", "datasets", "jobs"}
    assert manifest.format == 3
    verify_backup(dest, manifest.backup_id)

    # Things move on after the backup: a new row is synced, the state advances.
    env.sql("insert into items values (4,'delta',4.5,4)")
    env.manager.run("items")
    assert "delta" in env.titles()
    env.datasets.delete("items")

    restored = env.app.restore(manifest.backup_id, dest, stores=env.stores())
    assert restored.backup_id == manifest.backup_id
    assert env.titles() == {"alpha", "beta", "gamma"}
    assert env.datasets.get("items") is not None
    assert env.checkpoints.load("items") is not None
    assert len(env.jobs.list_runs("items")) == 1
    # Searching works on the reopened index.
    assert env.app.index.doc_count() == 3

    # The restored checkpoint resumes the incremental sync: only the new row is read.
    run = env.manager.run("items")
    assert run.counters.read == 1
    assert run.counters.created == 1
    assert env.titles() == {"alpha", "beta", "gamma", "delta"}


def test_restore_failure_keeps_application_usable(env: _Env, dest: LocalDestination) -> None:
    env.manager.run("items")
    with pytest.raises(BackupError):
        env.app.restore("does-not-exist", dest)
    assert env.titles() == {"alpha", "beta", "gamma"}


def test_reopen_failure_does_not_mask_restore_error(
    env: _Env, dest: LocalDestination, monkeypatch: pytest.MonkeyPatch
) -> None:
    import whoosh.index as windex
    from whoosh_modern.backup import restore as restore_mod

    env.manager.run("items")
    manifest = env.app.backup(dest, stores=env.stores())

    def fail_restore(*_a: Any, **_k: Any) -> Any:
        raise RestoreError("swap and rollback failed; recover from .old-x")

    def fail_open(*_a: Any, **_k: Any) -> Any:
        raise FileNotFoundError("index directory missing")

    monkeypatch.setattr(restore_mod, "restore_index", fail_restore)
    monkeypatch.setattr(windex, "open_dir", fail_open)
    with pytest.raises(RestoreError, match=r"\.old-x"):
        env.app.restore(manifest.backup_id, dest)


def test_secrets_never_in_backup(tmp_path: Path) -> None:
    cfg = WhooshNGConfig(
        cache={"backend": "redis", "redis_url": "redis://:hunter2@cache:6379/0"},
        languages={"api_key": "sk-inline-secret", "ref_key": "x", "token": "env:MY_TOKEN"},
        backup={"hmac_key": "env:BKP_KEY", "destination": str(tmp_path / "arch")},
    )
    env = _Env(tmp_path, cfg)
    try:
        os.environ["BKP_KEY"] = "super-secret-hmac"
        try:
            manifest = env.app.backup()
        finally:
            os.environ.pop("BKP_KEY")
        assert manifest.signed
        blob = b"".join(p.read_bytes() for p in (tmp_path / "arch").rglob("*") if p.is_file())
        for secret in (b"hunter2", b"sk-inline-secret", b"super-secret-hmac"):
            assert secret not in blob
        cfg_file = next(f for f in manifest.files if f.path == "app/config.json")
        doc = json.loads((tmp_path / "arch" / object_key(cfg_file.sha256)).read_text())
        assert doc["languages"]["token"] == "env:MY_TOKEN"
        assert doc["languages"]["api_key"] == "***"
        assert doc["backup"]["hmac_key"] == "env:BKP_KEY"
    finally:
        env.app.close()


def test_inline_hmac_key_refused() -> None:
    with pytest.raises(ValueError, match="reference"):
        WhooshNGConfig(backup={"hmac_key": "plain-text-key"})
    with pytest.raises(ValueError, match="embedding_cache_path"):
        WhooshNGConfig(backup={"include_embedding_cache": True})


def test_embedding_cache_excluded_by_default(tmp_path: Path) -> None:
    cache = tmp_path / "emb.npz"
    cache.write_bytes(b"cache-bytes")
    base = {"destination": str(tmp_path / "arch"), "embedding_cache_path": str(cache)}
    env = _Env(tmp_path, WhooshNGConfig(backup=base))
    try:
        assert not env.app.backup().stores
    finally:
        env.app.close()
    (tmp_path / "b").mkdir()
    base["destination"] = str(tmp_path / "arch-b")
    env2 = _Env(tmp_path / "b", WhooshNGConfig(backup={**base, "include_embedding_cache": True}))
    try:
        manifest = env2.app.backup()
        assert [s.name for s in manifest.stores] == ["embedding_cache"]
        assert manifest.stores[0].files == ("stores/embedding_cache/emb.npz",)
    finally:
        env2.app.close()


def test_config_include_stores(tmp_path: Path) -> None:
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "a.json").write_text("{}")
    (tmp_path / "state" / "a.json.lock").write_text("")
    cfg = WhooshNGConfig(
        backup={
            "destination": str(tmp_path / "arch"),
            "include": [{"name": "state", "path": str(tmp_path / "state")}],
        }
    )
    env = _Env(tmp_path, cfg)
    try:
        manifest = env.app.backup()
        assert manifest.stores[0].files == ("stores/state/a.json",)
    finally:
        env.app.close()


def test_sqlite_store_consistent_under_writer(tmp_path: Path) -> None:
    db = tmp_path / "enrichment.sqlite"
    con = sqlite3.connect(db)
    con.execute("pragma journal_mode=wal")
    con.execute("create table vec (id integer primary key, a integer, b integer)")
    con.commit()
    con.close()
    stop = threading.Event()

    def writer() -> None:
        w = sqlite3.connect(db, timeout=30)
        i = 0
        while not stop.is_set() and i < 5000:
            i += 1
            with w:  # each transaction keeps a == b
                w.execute("insert into vec(a, b) values (?, ?)", (i, i))
        w.close()

    t = threading.Thread(target=writer, daemon=True)
    t.start()
    try:
        time.sleep(0.05)
        out = tmp_path / "copy"
        out.mkdir()
        assert SQLiteStore("enrichment", db).capture(out) == ["enrichment.sqlite"]
    finally:
        stop.set()
        t.join(timeout=30)
    assert not t.is_alive()
    copy = sqlite3.connect(out / "enrichment.sqlite")
    try:
        assert copy.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert copy.execute("select count(*) from vec where a != b").fetchone()[0] == 0
    finally:
        copy.close()


def test_sqlite_and_hook_restore(env: _Env, dest: LocalDestination, tmp_path: Path) -> None:
    env.manager.run("items")
    db = tmp_path / "enrichment.sqlite"
    con = sqlite3.connect(db)
    con.execute("create table vec (id integer, generation integer)")
    con.execute("insert into vec values (1, 1)")
    con.commit()
    con.close()
    seen: list[tuple[bool, str]] = []

    def check(index_dir: Path, store_dir: Path, manifest: BackupManifest) -> None:
        seen.append(
            (
                (index_dir / f"_{manifest.index_name}_{manifest.generation}.toc").is_file(),
                manifest.backup_id,
            )
        )
        c = sqlite3.connect(store_dir / "enrichment.sqlite")
        gens = {r[0] for r in c.execute("select generation from vec")}
        c.close()
        if gens - {1}:
            raise ValueError(f"vector refers to missing generation {gens}")

    store = SQLiteStore("enrichment", db, check=check)
    manifest = env.app.backup(dest, stores=[store])
    con = sqlite3.connect(db)
    con.execute("delete from vec")
    con.commit()
    con.close()
    env.app.restore(manifest.backup_id, dest, stores=[store])
    assert seen == [(True, manifest.backup_id)]
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from vec").fetchone()[0] == 1
    con.close()

    # A store refusing the restore leaves index and store untouched.
    bad_db = tmp_path / "bad.sqlite"
    bad = sqlite3.connect(bad_db)
    bad.execute("create table vec (id integer, generation integer)")
    bad.execute("insert into vec values (1, 99)")
    bad.commit()
    bad.close()
    bad_store = SQLiteStore("enrichment", bad_db, check=check)
    bad_manifest = env.app.backup(dest, stores=[bad_store])
    env.sql("insert into items values (4,'delta',4.5,4)")
    env.manager.run("items")
    with pytest.raises(RestoreError, match="refused"):
        env.app.restore(bad_manifest.backup_id, dest, stores=[bad_store])
    assert "delta" in env.titles()


def test_default_hook_is_noop(tmp_path: Path, env: _Env, dest: LocalDestination) -> None:
    (tmp_path / "f.txt").write_text("x")
    store = FileStore("f", tmp_path / "f.txt")
    manifest = env.app.backup(dest, stores=[store])
    (tmp_path / "f.txt").write_text("changed")
    env.app.restore(manifest.backup_id, dest, stores=[store])
    assert (tmp_path / "f.txt").read_text() == "x"


def test_format_1_manifest_still_readable(env: _Env, dest: LocalDestination) -> None:
    manifest = backup_index(env.app._index_location()[0], dest)  # no state: same as BKP-1
    key = f"{manifest.backup_id}/manifest.json"
    with dest.open_read(key) as fh:
        doc = json.loads(fh.read())
    for f in manifest.files:  # rebuild the legacy per-backup layout
        with (
            dest.open_read(object_key(f.sha256)) as src,
            dest.open_write(f"{manifest.backup_id}/{f.path}") as legacy,
        ):
            legacy.write(src.read())
    doc["format"] = 1
    for k in ("stores", "config"):
        doc.pop(k)
    with dest.open_write(key) as out:
        out.write(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())
    old = load_manifest(dest, manifest.backup_id)
    assert old.format == 1
    assert old.stores == ()
    verify_backup(dest, manifest.backup_id)
    restore_index(dest, manifest.backup_id, env.root / "restored")
    doc["format"] = 99
    with dest.open_write(key) as out:
        out.write(json.dumps(doc).encode())
    with pytest.raises(ManifestError):
        load_manifest(dest, manifest.backup_id)


def test_staging_sweep(env: _Env, dest: LocalDestination) -> None:
    folder = Path(env.app._index_location()[0])
    old = folder / ".bkp-staging-old"
    fresh = folder / ".bkp-staging-fresh"
    for d in (old, fresh):
        d.mkdir()
        (d / "x").write_text("x")
    past = time.time() - 7200
    os.utime(old, (past, past))
    env.app.backup(dest)
    assert not old.exists()
    assert fresh.exists()
    assert sweep_staging(folder, max_age=0) == 1


def test_unsafe_store_path_in_manifest_rejected(env: _Env, dest: LocalDestination) -> None:
    manifest = env.app.backup(dest)
    key = f"{manifest.backup_id}/manifest.json"
    with dest.open_read(key) as fh:
        doc = json.loads(fh.read())
    doc["files"].append({"path": "stores/x/../../evil", "size": 0, "sha256": "0"})
    with dest.open_write(key) as out:
        out.write(json.dumps(doc).encode())
    with pytest.raises(ManifestError):
        load_manifest(dest, manifest.backup_id)


def test_restore_rolls_back_index_and_earlier_stores(
    env: _Env, dest: LocalDestination, tmp_path: Path
) -> None:
    env.manager.run("items")
    (tmp_path / "late.txt").write_text("v1")
    good = DirectoryStore("checkpoints", tmp_path / "cp")
    late = FileStore("late", tmp_path / "late.txt")
    manifest = env.app.backup(dest, stores=[good, late])
    env.sql("insert into items values (4,'delta',4.5,4)")
    env.manager.run("items")
    (tmp_path / "late.txt").write_text("v2")
    cp_before = {p.name: p.read_text() for p in (tmp_path / "cp").iterdir()}

    class Fail(FileStore):
        def swap(self) -> None:
            raise TargetBusyError("store in use")

    bad = Fail("late", tmp_path / "late.txt")
    with pytest.raises((RestoreError, TargetBusyError)):
        env.app.restore(manifest.backup_id, dest, stores=[good, bad])
    assert "delta" in env.titles()  # index rolled back to the pre-restore state
    assert {p.name: p.read_text() for p in (tmp_path / "cp").iterdir()} == cp_before
    assert (tmp_path / "late.txt").read_text() == "v2"
    leftovers = [p.name for p in tmp_path.rglob(".*") if ".old-" in p.name or ".restore-" in p.name]
    assert leftovers == []


def test_double_failure_keeps_old_and_names_it(
    env: _Env, dest: LocalDestination, tmp_path: Path
) -> None:
    env.manager.run("items")
    (tmp_path / "late.txt").write_text("v1")
    good = DirectoryStore("checkpoints", tmp_path / "cp")
    manifest = env.app.backup(dest, stores=[good, FileStore("late", tmp_path / "late.txt")])
    (tmp_path / "late.txt").write_text("v2")

    class Fail(FileStore):
        def swap(self) -> None:
            raise TargetBusyError("store in use")

    class BadRollback(DirectoryStore):
        def rollback(self) -> None:
            raise RestoreError(f"Rollback failed; the original is kept at {self._old}")

    bad_good = BadRollback("checkpoints", tmp_path / "cp")
    with pytest.raises(RestoreError, match="incomplete") as exc_info:
        env.app.restore(
            manifest.backup_id, dest, stores=[bad_good, Fail("late", tmp_path / "late.txt")]
        )
    assert ".old-" in str(exc_info.value)
    assert any(".old-" in p.name for p in tmp_path.iterdir())  # previous store kept on disk
