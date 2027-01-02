"""Changing and deleting a dataset: the workspace and the pages."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from nicegui.testing import user_simulation

from whoosh_modern.datasets import Dataset, DatasetError, FileDatasetStore, MappingSpec
from whoosh_modern.datasets.propose import keep_choices, set_role
from whoosh_modern.searching.hub import SearchHub
from whoosh_modern.sync import SyncError
from whoosh_ng_studio import LocalBackend, OperationUnavailableError, Workspace, build_root
from whoosh_ng_studio.query import QueryRequest
from whoosh_ng_studio.workspace import DatasetCreationError

FIRST = "ref;nom;prix;famille\nA1;Chaises pliantes;12;Mobilier\nA2;Table;80;Mobilier\n"
SECOND = "ref;nom;prix;couleur\nA2;Table ronde;80,5;Bleu\nA3;Lampe;5,25;Rouge\nA4;Lit;99,9;Bleu\n"


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[LocalBackend]:
    files = tmp_path / "files"
    files.mkdir()
    (files / "stock.csv").write_text(FIRST)
    (files / "new.csv").write_text(SECOND)
    made = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws", source_roots=[files]))
    yield made
    made.close()


def _create(backend: LocalBackend, *, upload: bool = False) -> Dataset:
    workspace = backend.workspace
    assert workspace is not None
    path = workspace.server_path("stock.csv")
    if upload:
        path = workspace.upload_path("stock.csv")
        path.parent.mkdir(parents=True)
        path.write_text(FIRST)
    found = workspace.preview(workspace.source_ref(path))
    backend.create_dataset(Dataset("stock", found.source_ref, "ref", found.mapping))
    return backend.dataset("stock")


def _in_french(dataset: Dataset) -> Dataset:
    fields = [replace(f, analyzer="fr") if f.source == "nom" else f for f in dataset.mapping.fields]
    return replace(dataset, mapping=MappingSpec(tuple(fields)))


def _indexes(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "ws" / "indexes").glob("*/*"))


# -- workspace ---------------------------------------------------------------------------


def test_a_change_indexes_again(backend: LocalBackend, tmp_path: Path) -> None:
    dataset = _create(backend)
    request = QueryRequest("chaise")
    assert backend.query("stock", request).total == 0
    run = backend.update_dataset(_in_french(dataset))
    assert run.counters.created == 2
    assert backend.query("stock", request).total == 1
    assert backend.dataset("stock").version == 2
    assert backend.dataset("stock").created == dataset.created
    assert len(_indexes(tmp_path)) == 1  # the old index is gone
    again = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws"))
    assert again.query("stock", request).total == 1
    assert again.sync("stock", "full").counters.updated == 2
    again.close()


def test_a_failed_change_changes_nothing(backend: LocalBackend, tmp_path: Path) -> None:
    dataset = _create(backend)
    ref = dataset.source_ref
    gone = replace(ref, options={**ref.options, "path": str(tmp_path / "nope.csv")})
    with pytest.raises(DatasetCreationError, match="nope"):
        backend.update_dataset(replace(dataset, source_ref=gone))
    with pytest.raises(DatasetError):
        backend.update_dataset(replace(dataset, mapping=MappingSpec()))
    assert backend.dataset("stock") == dataset
    assert backend.query("stock", QueryRequest("table")).total == 1
    assert len(_indexes(tmp_path)) == 1


def test_a_change_based_on_an_old_version_is_refused(backend: LocalBackend) -> None:
    dataset = _create(backend)
    backend.update_dataset(_in_french(dataset))
    with pytest.raises(DatasetError, match="a changé entre-temps"):
        backend.update_dataset(dataset)
    assert backend.query("stock", QueryRequest("chaise")).total == 1


def test_the_old_index_answers_until_the_switch(backend: LocalBackend) -> None:
    dataset = _create(backend)
    seen: list[int] = []
    workspace = backend.workspace
    assert workspace is not None
    workspace.update(
        _in_french(dataset),
        switch=lambda _: seen.append(backend.query("stock", QueryRequest("table")).total),
    )
    assert seen == [1]


def test_deleting_leaves_the_file_of_the_user(backend: LocalBackend, tmp_path: Path) -> None:
    _create(backend)
    backend.delete_dataset("stock")
    assert backend.datasets() == []
    assert backend.indexes() == []
    assert _indexes(tmp_path) == []
    assert not (tmp_path / "ws" / "indexes" / "stock").exists()
    assert (tmp_path / "files" / "stock.csv").read_text() == FIRST
    _create(backend)  # the name is free, and the history starts again
    assert len(backend.sync_history("stock")) == 1


def test_uploaded_files_go_with_their_dataset(backend: LocalBackend, tmp_path: Path) -> None:
    dataset = _create(backend, upload=True)
    uploaded = Path(dataset.source_ref.options["path"])
    workspace = backend.workspace
    assert workspace is not None
    assert workspace.uploaded(uploaded)
    found = workspace.preview(workspace.source_ref(workspace.server_path("new.csv")))
    mapping = keep_choices(found.mapping, dataset.mapping)
    backend.update_dataset(replace(dataset, source_ref=found.source_ref, mapping=mapping))
    assert not uploaded.exists()
    assert {h.doc_id for h in backend.query("stock", QueryRequest("")).hits} <= {"A2", "A3", "A4"}
    assert {s.name: s.doc_count for s in backend.indexes()} == {"stock": 3}  # A1 is gone
    backend.delete_dataset("stock")
    assert (tmp_path / "files" / "new.csv").exists()


def test_only_datasets_of_the_workspace_change(backend: LocalBackend, tmp_path: Path) -> None:
    dataset = _create(backend)
    store = FileDatasetStore(tmp_path / "ws" / "datasets")
    for other in (
        LocalBackend(SearchHub(), store),
        LocalBackend(SearchHub(), store, workspace=Workspace(tmp_path / "other")),
    ):
        assert not other.can_change("stock")
        with pytest.raises(OperationUnavailableError):
            other.delete_dataset("stock")
        with pytest.raises(OperationUnavailableError):
            other.update_dataset(dataset)
    assert not backend.can_change("nope")
    assert not backend.can_change("../stock")


def test_a_dataset_being_synchronized_is_not_deleted(backend: LocalBackend) -> None:
    _create(backend)
    workspace = backend.workspace
    assert workspace is not None
    refused: list[str] = []

    def during(_counters) -> None:
        for act in (workspace.sync.run, backend.delete_dataset):
            try:
                act("stock")
            except SyncError as exc:
                refused.append(str(exc))

    workspace.sync._batch_size = 1
    workspace.sync.run("stock", "full", progress=during)
    assert len(refused) >= 2
    assert backend.query("stock", QueryRequest("table")).total == 1


def test_keep_choices(backend: LocalBackend) -> None:
    dataset = _in_french(_create(backend))
    renamed = [
        replace(f, target="couleur") if f.source == "famille" else f for f in dataset.mapping.fields
    ]
    workspace = backend.workspace
    assert workspace is not None
    found = workspace.preview(workspace.source_ref(workspace.server_path("new.csv")))
    kept = {f.source: f for f in keep_choices(found.mapping, MappingSpec(tuple(renamed))).fields}
    assert list(kept) == ["ref", "nom", "prix", "couleur"]
    assert kept["nom"].analyzer == "fr"
    assert kept["prix"].options["numtype"] == "float"  # the prices now have decimals
    assert kept["prix"].convert == "float"
    # A new column neither takes the identifier nor the name of another field.
    swapped = MappingSpec(
        (
            set_role(found.mapping.fields[0], "id", "string"),
            replace(set_role(found.mapping.fields[1], "text", "string"), target="nom"),
        )
    )
    old = MappingSpec((set_role(replace(swapped.fields[1], target="ref"), "id", "string"),))
    result = keep_choices(swapped, old).fields
    assert [(f.target, f.role) for f in result] == [("ref_2", "keyword"), ("ref", "id")]


# -- pages -------------------------------------------------------------------------------


def _widget(user, marker: str):
    return next(iter(user.find(marker=marker).elements))


async def test_edit_from_the_page(backend: LocalBackend) -> None:
    dataset = _create(backend)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/dataset/stock")
        user.find(marker="edit").click()
        await user.should_see(marker="file-read", retries=20)
        assert _widget(user, "language").value == ""
        _widget(user, "role-famille").value = "text"
        _widget(user, "language").value = "fr"
        user.find(marker="save").click()
        await user.should_see("2 documents dans l'index « stock ».", retries=50)
    changed = backend.dataset("stock")
    assert changed.version == dataset.version + 1
    assert {f.source for f in changed.mapping.fields if f.analyzer == "fr"} == {"nom", "famille"}
    assert backend.query("stock", QueryRequest("chaise")).total == 1


async def test_another_file_keeps_the_choices(backend: LocalBackend) -> None:
    backend.update_dataset(_in_french(_create(backend)))
    async with user_simulation(build_root(backend)) as user:
        await user.open("/dataset/stock/edit")
        await user.should_see(marker="file-read", retries=20)
        assert _widget(user, "language").value == "fr"
        user.find(marker="server-path").type("new.csv")
        user.find(marker="use-path").click()
        await user.should_see("seront supprimés : famille.", retries=20)
        await user.should_see("Nouveaux champs : couleur.")
        assert _widget(user, "language").value == "fr"
        user.find(marker="save").click()
        await user.should_see("3 documents dans l'index « stock ».", retries=50)
    assert backend.query("stock", QueryRequest("lampes")).total == 1


async def test_a_missing_file_can_be_replaced(backend: LocalBackend, tmp_path: Path) -> None:
    _create(backend)
    (tmp_path / "files" / "stock.csv").unlink()
    async with user_simulation(build_root(backend)) as user:
        await user.open("/dataset/stock/edit")
        await user.should_see("Lecture impossible", retries=20)
        user.find(marker="server-path").type("new.csv")
        user.find(marker="use-path").click()
        await user.should_see(marker="save", retries=20)


async def test_delete_from_the_page(backend: LocalBackend) -> None:
    _create(backend)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/dataset/stock")
        user.find(marker="delete").click()
        await user.should_see("son index (2 documents)")
        user.find(marker="cancel").click()
        await user.should_not_see(marker="confirm-delete", retries=20)
        assert backend.can_change("stock")
        user.find(marker="delete").click()
        await user.should_see(marker="confirm")
        user.find(marker="confirm").click()
        await user.should_see("Aucun dataset. Créez-en un", retries=20)
    assert backend.datasets() == []


async def test_pages_of_a_dataset_from_elsewhere(backend: LocalBackend, tmp_path: Path) -> None:
    _create(backend)
    plain = LocalBackend(SearchHub(), FileDatasetStore(tmp_path / "ws" / "datasets"))
    async with user_simulation(build_root(plain)) as user:
        await user.open("/dataset/stock")
        await user.should_not_see(marker="edit")
        await user.should_not_see(marker="delete")
        await user.open("/dataset/stock/edit")
        await user.should_see(marker="edit-off")
