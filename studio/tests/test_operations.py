"""Operations (STD-5): LocalBackend sync, enrichment and backup methods and the operations page."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")

from nicegui.testing import user_simulation

from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern import SearchApplication
from whoosh_modern.backup import BackupError
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import (
    Dataset,
    FieldMapping,
    FileDatasetStore,
    MappingSpec,
    SourceRef,
)
from whoosh_modern.enrichment import JobIdempotencyKey, SqliteEnrichmentStore
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.storage import FileStorage
from whoosh_modern.sync import FileJobStore, SyncManager
from whoosh_ng_studio import (
    LocalBackend,
    OperationUnavailableError,
    UnknownDatasetError,
    UnknownIndexError,
    build_root,
)


class _Source:
    name = "fake"

    def discover_schema(self) -> Schema:
        return Schema(id=ID(stored=True), title=TEXT(stored=True))

    def iter_documents(self) -> Iterator[dict[str, Any]]:
        return iter([{"id": "a", "title": "alpha"}])

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        yield [{"id": "a", "title": "alpha"}]

    def health_check(self) -> bool:
        return True


@pytest.fixture
def sync_manager(tmp_path: Path) -> SyncManager:
    db = tmp_path / "items.db"
    con = sqlite3.connect(db)
    con.execute("create table items (id integer primary key, title text)")
    con.executemany("insert into items values (?,?)", [(1, "alpha"), (2, "beta")])
    con.commit()
    con.close()
    ds = Dataset(
        name="items",
        source_ref=SourceRef(
            "sql_table",
            {
                "connection": f"sqlite:///{db.as_posix()}",
                "table": "items",
                "id_field": "id",
            },
        ),
        id_field="id",
        mapping=MappingSpec(
            (
                FieldMapping("id", role="id", required=True, options={"unique": True}),
                FieldMapping("title", role="text"),
            )
        ),
    )
    store = FileDatasetStore(tmp_path / "ds")
    store.save(ds)
    index = RamStorage().create_index(ds.build_schema())
    return SyncManager(
        store, index, FileJobStore(tmp_path / "jobs"), FileCheckpointStore(tmp_path / "cp")
    )


def _empty_datasets(tmp_path: Path) -> FileDatasetStore:
    return FileDatasetStore(tmp_path / "nods")


@pytest.fixture
def enrichment(tmp_path: Path) -> SqliteEnrichmentStore:
    store = SqliteEnrichmentStore(tmp_path / "e.sqlite")
    store.enqueue(JobIdempotencyKey("ix", "a", 1, "dense", "m", "p"), "h")
    store.reconcile(lambda _i, _d: "h", "ix")
    return store


def _sync_backend(manager: SyncManager, tmp_path: Path) -> LocalBackend:
    # The datasets the sync_manager fixture saved in tmp_path / "ds".
    return LocalBackend(SearchHub(), FileDatasetStore(tmp_path / "ds"), sync=manager)


# -- backend ----------------------------------------------------------------------


def test_operations_flags(
    indexes_dir: Path, sync_manager: SyncManager, enrichment: SqliteEnrichmentStore, tmp_path: Path
) -> None:
    assert not any(vars(LocalBackend(SearchHub()).operations()).values())
    ops = LocalBackend(SearchHub(), sync=sync_manager).operations()
    assert (ops.sync, ops.enrichment, ops.backups) == (True, False, False)
    ops = LocalBackend(SearchHub(), enrichment=enrichment).operations()
    assert (ops.sync, ops.enrichment, ops.backups) == (False, True, False)
    ops = LocalBackend(SearchHub(), backups=tmp_path / "b").operations()
    assert (ops.sync, ops.enrichment, ops.backups) == (False, False, True)


def test_operations_unavailable_without_services(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    calls = [
        lambda: backend.sync("x"),
        lambda: backend.sync_history("x"),
        backend.enrichment_status,
        lambda: backend.set_enrichment_paused("ix", "dense", True),
        lambda: backend.backups("books"),
        lambda: backend.backup("books"),
        lambda: backend.verify_backup("books", "id"),
    ]
    for call in calls:
        with pytest.raises(OperationUnavailableError):
            call()
    backend.close()


def test_sync_unknown_dataset(sync_manager: SyncManager, tmp_path: Path) -> None:
    backend = _sync_backend(sync_manager, tmp_path)
    with pytest.raises(UnknownDatasetError):
        backend.sync("nope")
    with pytest.raises(UnknownDatasetError):
        backend.sync_history("nope")


def test_sync_then_history_newest_first(sync_manager: SyncManager, tmp_path: Path) -> None:
    backend = _sync_backend(sync_manager, tmp_path)
    assert backend.sync_history("items") == []
    first = backend.sync("items", "full")
    second = backend.sync("items", "full")
    assert (first.counters.read, first.counters.created) == (2, 2)
    history = backend.sync_history("items")
    assert [r.run_id for r in history] == [second.run_id, first.run_id]
    assert len(backend.sync_history("items", limit=1)) == 1


def test_enrichment_status_and_pause(enrichment: SqliteEnrichmentStore) -> None:
    backend = LocalBackend(SearchHub(), enrichment=enrichment)
    (queue,) = backend.enrichment_status()
    assert (queue.index_id, queue.kind, queue.depth, queue.paused) == ("ix", "dense", 1, False)
    backend.set_enrichment_paused("ix", "dense", True)
    assert backend.enrichment_status()[0].paused
    backend.set_enrichment_paused("ix", "dense", False)
    assert not backend.enrichment_status()[0].paused


def test_backup_on_a_plain_index(indexes_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "backups"
    backend = LocalBackend.from_paths([indexes_dir])
    backend.backup_root = root
    assert backend.backups("books") == []
    manifest = backend.backup("books")
    assert [m.backup_id for m in backend.backups("books")] == [manifest.backup_id]
    assert backend.verify_backup("books", manifest.backup_id).backup_id == manifest.backup_id
    backend.close()


def test_backup_on_a_search_application(tmp_path: Path) -> None:
    app = SearchApplication(source=_Source(), storage=FileStorage(str(tmp_path / "app")))
    app.build()
    hub = SearchHub()
    hub.register("app", app)
    backend = LocalBackend(hub, backups=tmp_path / "backups")
    manifest = backend.backup("app")
    assert [m.backup_id for m in backend.backups("app")] == [manifest.backup_id]
    assert backend.verify_backup("app", manifest.backup_id).backup_id == manifest.backup_id
    backend.close()
    app.close()


def test_backup_errors(indexes_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "backups"
    backend = LocalBackend.from_paths([indexes_dir])
    backend.backup_root = root
    with pytest.raises(BackupError):
        backend.verify_backup("books", "nope")
    with pytest.raises(UnknownIndexError):
        backend.backups("ghost")
    assert not (root / "ghost").exists()
    backend.close()


# -- page -------------------------------------------------------------------------


async def test_nav_links_to_operations(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        await user.should_see(marker="nav-operations")
    backend.close()


async def test_page_without_service(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="operations-off")
    backend.close()


async def test_page_with_only_backups(indexes_dir: Path, tmp_path: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    backend.backup_root = tmp_path / "backups"
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="backups")
        await user.should_not_see(marker="sync")
        await user.should_not_see(marker="enrichment")
        await user.should_not_see(marker="operations-off")
    backend.close()


async def test_sync_section_without_datasets(tmp_path: Path, sync_manager: SyncManager) -> None:
    backend = LocalBackend(SearchHub(), _empty_datasets(tmp_path), sync=sync_manager)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="sync-empty")
    backend.close()


async def test_sync_section_runs_a_sync(sync_manager: SyncManager, tmp_path: Path) -> None:
    backend = _sync_backend(sync_manager, tmp_path)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="sync-none")
        user.find(marker="sync-mode").elements.pop().set_value("full")
        user.find(marker="sync-run").click()
        await user.should_see(marker="sync-history", retries=100)
        await user.should_not_see(marker="sync-none")
    assert len(backend.sync_history("items")) == 1
    backend.close()


async def test_enrichment_section_pauses_a_queue(enrichment: SqliteEnrichmentStore) -> None:
    backend = LocalBackend(SearchHub(), enrichment=enrichment)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="enrichment-queue")
        user.find(marker="enrichment-toggle").click()
        await user.should_see("Reprendre")
        assert enrichment.is_paused("ix", "dense")
        user.find(marker="enrichment-toggle").click()
        await user.should_see("Mettre en pause")
        assert not enrichment.is_paused("ix", "dense")
        user.find(marker="enrichment-refresh").click()
    backend.close()


async def test_enrichment_section_without_queue(tmp_path: Path) -> None:
    backend = LocalBackend(SearchHub(), enrichment=SqliteEnrichmentStore(tmp_path / "e.sqlite"))
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="enrichment-empty")
    backend.close()


async def test_backup_section_backs_up_and_verifies(indexes_dir: Path, tmp_path: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    backend.backup_root = tmp_path / "backups"
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="backup-none")
        user.find(marker="backup-run").click()
        await user.should_see(marker="backup-list", retries=100)
        await user.should_see(marker="backup-choice")
        user.find(marker="backup-verify").click()
        await user.should_see("intacte", retries=100)
    assert len(backend.backups("books")) == 1
    backend.close()


async def test_backup_section_without_index(tmp_path: Path) -> None:
    backend = LocalBackend(SearchHub(), backups=tmp_path / "b")
    async with user_simulation(build_root(backend)) as user:
        await user.open("/operations")
        await user.should_see(marker="backup-empty")
    backend.close()
