"""Creating a dataset from a file: the workspace and the page."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import user_simulation

from whoosh_modern.data_sources.encoding import detect_encoding
from whoosh_modern.datasets import Dataset, DatasetError, FieldMapping
from whoosh_modern.datasets.propose import set_role
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import LocalBackend, OperationUnavailableError, Workspace, build_root
from whoosh_ng_studio.__main__ import main
from whoosh_ng_studio.create_page import slug
from whoosh_ng_studio.query import QueryRequest
from whoosh_ng_studio.workspace import DatasetCreationError

ROWS = [
    "Réf;Désignation;Prix;Famille;Créé le",
    "A1;Chaises pliantes;12,50;Mobilier;2026-01-05",
    "A2;Béton prêt à l'emploi;abc;Gros œuvre;2026-02-06",
    "A3;Table;80,00;Mobilier;",
    *(f"B{n};Carton {n};{n},00;Divers;2026-03-{n:02}" for n in range(10, 20)),
]


@pytest.fixture
def files(tmp_path: Path) -> Path:
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "stock.csv").write_bytes("\n".join(ROWS).encode("cp1252"))
    return folder


@pytest.fixture
def backend(tmp_path: Path, files: Path) -> Iterator[LocalBackend]:
    workspace = Workspace(tmp_path / "ws", source_roots=[files])
    made = LocalBackend(SearchHub(), workspace=workspace)
    yield made
    made.close()


def _dataset(backend: LocalBackend, path: Path, name: str = "stock") -> Dataset:
    assert backend.workspace is not None
    found = backend.workspace.preview(backend.workspace.source_ref(path))
    ids = [field.target for field in found.mapping.fields if field.role == "id"]
    return Dataset(name, found.source_ref, ids[0], found.mapping)


# -- workspace ---------------------------------------------------------------------------


def test_a_french_windows_file_is_read_without_any_setting(
    backend: LocalBackend, files: Path
) -> None:
    dataset = _dataset(backend, files / "stock.csv")
    roles = {field.target: field.role for field in dataset.mapping.fields}
    assert roles == {
        "Réf": "id",
        "Désignation": "text",
        "Prix": "numeric",  # although one price is not a number
        "Famille": "keyword",
        "Créé_le": "date",
    }
    run = backend.create_dataset(dataset)
    assert (run.counters.created, run.counters.errors, run.counters.unreadable) == (13, 0, 1)
    page = backend.query("stock", QueryRequest("béton"))
    assert [hit.doc_id for hit in page.hits] == ["A2"]
    assert dict(page.facets["Famille"]) == {"Gros œuvre": 1}  # written as in the file


def test_the_workspace_is_found_again(backend: LocalBackend, files: Path, tmp_path: Path) -> None:
    backend.create_dataset(_dataset(backend, files / "stock.csv"))
    again = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws"))
    assert [(s.name, s.doc_count) for s in again.indexes()] == [("stock", 13)]
    assert again.operations().create
    assert again.operations().sync
    with (files / "stock.csv").open("ab") as file:
        file.write(b"\nA4;Lampe;5,00;Mobilier;2026-03-01")
    assert again.sync("stock", "full").counters.created == 1
    assert again.query("stock", QueryRequest("lampe")).total == 1
    again.close()


def test_a_failed_creation_keeps_nothing(
    backend: LocalBackend, files: Path, tmp_path: Path
) -> None:
    dataset = _dataset(backend, files / "stock.csv")
    gone = replace(dataset.source_ref, options={**dataset.source_ref.options, "path": "/nope.csv"})
    with pytest.raises(DatasetCreationError, match="nope"):
        backend.create_dataset(replace(dataset, source_ref=gone))
    assert backend.datasets() == []
    assert backend.indexes() == []
    assert not (tmp_path / "ws" / "indexes" / "stock").exists()
    backend.create_dataset(dataset)  # the name is free again
    with pytest.raises(DatasetError, match="déjà pris"):
        backend.create_dataset(dataset)
    assert backend.query("stock", QueryRequest("table")).total == 1  # and the first one is intact


def test_creation_is_off_without_a_workspace(backend: LocalBackend, files: Path) -> None:
    dataset = _dataset(backend, files / "stock.csv")
    plain = LocalBackend(SearchHub())
    assert not plain.operations().create
    with pytest.raises(OperationUnavailableError):
        plain.create_dataset(dataset)


@pytest.mark.parametrize(
    "name", ["../../evil.csv", "C:\\temp\\evil.csv", "/etc/evil.csv", ".evil.csv"]
)
def test_an_uploaded_name_stays_in_the_workspace(backend: LocalBackend, name: str) -> None:
    assert backend.workspace is not None
    path = backend.workspace.upload_path(name)
    assert path.name == "evil.csv"
    assert path.parent.parent == backend.workspace.directory / "files"
    assert path != backend.workspace.upload_path(name)


def test_refused_files(backend: LocalBackend, files: Path, tmp_path: Path) -> None:
    workspace = backend.workspace
    assert workspace is not None
    with pytest.raises(ValueError, match=r"inconnu.*\.csv"):
        workspace.upload_path("run.exe")
    (tmp_path / "secret.csv").write_text("a\n1")
    for raw in (str(tmp_path / "secret.csv"), "../secret.csv"):
        with pytest.raises(ValueError, match="hors des dossiers"):
            workspace.server_path(raw)
    assert workspace.server_path("stock.csv") == (files / "stock.csv").resolve()
    (files / "empty.csv").write_text("a,b\n")
    with pytest.raises(ValueError, match="aucune ligne"):
        workspace.preview(workspace.source_ref(files / "empty.csv"))


def test_discard_spares_files_in_use(backend: LocalBackend, files: Path) -> None:
    workspace = backend.workspace
    assert workspace is not None
    used, unused = workspace.upload_path("stock.csv"), workspace.upload_path("stock.csv")
    for path in (used, unused):
        path.parent.mkdir(parents=True)
        path.write_bytes((files / "stock.csv").read_bytes())
    backend.create_dataset(_dataset(backend, used))
    for path in (used, unused, files / "stock.csv"):
        workspace.discard(path)
    assert (used.exists(), unused.exists(), (files / "stock.csv").exists()) == (True, False, True)


def test_json_names_become_valid_field_names(backend: LocalBackend, files: Path) -> None:
    rows = [{"_id": "a", "full name": "Ada", "full-name": "L"}, {"_id": "b", "full name": "Alan"}]
    (files / "people.jsonl").write_text("\n".join(map(json.dumps, rows)))
    dataset = _dataset(backend, files / "people.jsonl", "people")
    assert [field.target for field in dataset.mapping.fields] == ["id", "full_name", "full_name_2"]
    assert backend.create_dataset(dataset).counters.created == 2


@pytest.mark.parametrize(
    ("data", "encoding"),
    [
        ("é".encode(), "utf-8"),
        (b"\xef\xbb\xbfa", "utf-8-sig"),
        ("é".encode("utf-16"), "utf-16"),
        (b"a" * ((1 << 20) - 1) + "é".encode(), "utf-8"),  # cut between two chunks
        (b"a" * (1 << 20) + b"\xe9", "cp1252"),
        ("é".encode()[:1], "cp1252"),
        (b"", "utf-8"),
    ],
)
def test_detect_encoding(tmp_path: Path, data: bytes, encoding: str) -> None:
    path = tmp_path / "file.csv"
    path.write_bytes(data)
    assert detect_encoding(path) == encoding


def test_set_role_brings_the_conversion() -> None:
    field = FieldMapping("n", analyzer="fr")
    number = set_role(field, "numeric", "string")
    assert (number.convert, number.options["numtype"], number.analyzer) == ("float", "float", None)
    assert set_role(field, "numeric", "int").options["numtype"] == "int"
    assert set_role(field, "stored", "int").convert is None


def test_slug() -> None:
    assert slug("Étude n°2 (final)") == "etude-n-2-final"
    assert slug("***") == ""


# -- page --------------------------------------------------------------------------------


async def _read(user, name: str = "stock.csv") -> None:
    await user.open("/datasets/new")
    user.find(marker="server-path").type(name)
    user.find(marker="use-path").click()


async def test_create_from_the_page(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        user.find(marker="new-dataset").click()
        await user.should_see("Nouveau dataset")
        await _read(user)
        await user.should_see(marker="file-read", retries=20)
        assert next(iter(user.find(marker="name").elements)).value == "stock"
        next(iter(user.find(marker="language").elements)).value = "fr"
        next(iter(user.find(marker="target-Désignation").elements)).value = "nom"
        user.find(marker="create").click()
        await user.should_see("13 documents dans l'index « stock ».", retries=50)
        await user.should_see("1 valeur illisible laissée de côté.")
        user.find(marker="go-query").click()
        await user.should_see(marker="query-input")
    page = backend.query("stock", QueryRequest("chaise pliante"))
    assert [hit.fields["nom"] for hit in page.hits] == ["Chaises pliantes"]


async def test_the_page_says_what_to_fix(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:
        await _read(user, "../nope.csv")
        await user.should_see("Fichier refusé")
        await _read(user)
        await user.should_see(marker="file-read", retries=20)

        def pick(marker: str, value: str) -> None:
            next(iter(user.find(marker=marker).elements)).value = value

        pick("id-columns", [])
        await user.should_see("Choisissez l'identifiant de chaque ligne.")
        user.find(marker="create").click()
        await user.should_see("À corriger")
        pick("id-columns", ["Famille"])
        await user.should_see("seule la dernière ligne sera gardée")
        pick("name", "Mon stock")
        user.find(marker="create").click()
        await user.should_see("le nom n'accepte que")
        pick("name", "familles")
        user.find(marker="create").click()
        await user.should_see("3 documents dans l'index « familles ».", retries=50)
        await user.should_see("10 lignes de même identifiant")


async def test_settings_read_the_file_again(backend: LocalBackend, files: Path) -> None:
    (files / "days.csv").write_text("id,day\na,25/12/2026\nb,26/12/2026\n")
    async with user_simulation(build_root(backend)) as user:
        await _read(user, "days.csv")
        await user.should_see(marker="file-read", retries=20)
        assert next(iter(user.find(marker="role-day").elements)).value != "date"
        next(iter(user.find(marker="setting-date_format").elements)).value = "%d/%m/%Y"
        await user.should_see("date et heure", retries=20)
        assert next(iter(user.find(marker="role-day").elements)).value == "date"


async def test_page_without_a_workspace() -> None:
    async with user_simulation(build_root(LocalBackend(SearchHub()))) as user:
        await user.open("/datasets/new")
        await user.should_see(marker="create-off")
        await user.should_not_see(kind=ui.upload)


def test_command_line(tmp_path: Path, files: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[LocalBackend] = []
    monkeypatch.setattr("whoosh_ng_studio.__main__.run", lambda backend, **_: seen.append(backend))
    main(["--workspace", str(tmp_path / "ws"), "--source-root", str(files)])
    assert seen[0].workspace is not None
    assert seen[0].workspace.source_roots == (files,)
    with pytest.raises(SystemExit):
        main(["--source-root", str(files)])


async def test_order_lines_get_a_composed_identifier(backend: LocalBackend, files: Path) -> None:
    lines = [f"{n // 3};{n % 3};Article {n % 4};{n % 2}" for n in range(30)]
    (files / "lignes.csv").write_text("\n".join(["id;ligne;libelle;qte", *lines]))
    async with user_simulation(build_root(backend)) as user:
        await _read(user, "lignes.csv")
        await user.should_see("Unique sur les 30 lignes lues.", retries=20)
        assert next(iter(user.find(marker="id-columns").elements)).value == ["id", "ligne"]
        user.find(marker="create").click()
        await user.should_see("30 documents dans l'index « lignes ».", retries=50)
    dataset = backend.dataset("lignes")
    assert dataset.id_field == "id_2"  # the file already has an "id" column
    hits = backend.query("lignes", QueryRequest("*", limit=50)).hits
    assert {hit.doc_id for hit in hits} == {f"{n // 3}|{n % 3}" for n in range(30)}
