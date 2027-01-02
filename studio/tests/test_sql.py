"""Creating a dataset from a database table: the workspace, the page, the command line."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from nicegui.testing import user_simulation

from whoosh_modern.datasets import Dataset, DatasetError
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import LocalBackend, Workspace, build_root
from whoosh_ng_studio.__main__ import main
from whoosh_ng_studio.query import QueryRequest


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "erp.db"
    with sqlite3.connect(path) as con:
        con.executescript(
            """
            create table articles(ref varchar(20) primary key, nom text, prix numeric(10, 2),
                                  modifie integer);
            insert into articles values ('A1', 'Chaises', 12.5, 1), ('A2', 'Table', 80, 2);
            create table lignes(commande int, ligne int, article text,
                                primary key(commande, ligne));
            insert into lignes values (1, 1, 'A1'), (1, 2, 'A2');
            create table tarifs(client text, article text, prix numeric(10, 2));
            insert into tarifs values ('C1', 'A1', 10), ('C1', 'A2', 20), ('C2', 'A1', 11),
                                      ('C2', 'A2', 20);
            """
        )
    con.close()
    return path


@pytest.fixture
def backend(tmp_path: Path, db: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalBackend]:
    monkeypatch.setenv("ERP_URL", f"sqlite:///{db}")
    workspace = Workspace(tmp_path / "ws", connections={"erp": "env:ERP_URL", "no": "env:NOPE"})
    made = LocalBackend(SearchHub(), workspace=workspace)
    yield made
    made.close()


def _add(db: Path) -> None:
    with sqlite3.connect(db) as con:
        con.execute("insert into articles values ('A3', 'Lampe', 5, 3)")
    con.close()


def test_a_table_becomes_a_dataset(backend: LocalBackend, db: Path) -> None:
    workspace = backend.workspace
    assert workspace is not None
    assert workspace.tables("erp") == [(None, "articles"), (None, "lignes"), (None, "tarifs")]
    found = workspace.preview(workspace.table_ref("erp", "articles"))
    assert {f.target: f.role for f in found.mapping.fields}["ref"] == "id"
    options = {**found.source_ref.options, "incremental_field": "modifie"}
    ref = replace(found.source_ref, options=options)
    backend.create_dataset(Dataset("articles", ref, "ref", found.mapping))
    assert backend.query("articles", QueryRequest("table")).total == 1
    assert str(db) not in (workspace.directory / "datasets" / "articles.json").read_text()
    backend.sync("articles")
    _add(db)
    run = backend.sync("articles")  # only what changed since
    assert (run.counters.read, run.counters.created) == (1, 1)


def test_a_password_in_clear_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="inline credential"):
        Workspace(tmp_path, connections={"erp": "postgresql://app:hunter2@db/shop"})
    Workspace(tmp_path, connections={"erp": "postgresql://app:${env:DB_PASSWORD}@db/shop"})


async def test_create_from_the_page(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:

        def pick(marker: str, value: str) -> None:
            next(iter(user.find(marker=marker).elements)).value = value

        await user.open("/datasets/new")
        pick("origin", "table")
        await user.should_see(marker="table")
        table = next(iter(user.find(marker="table").elements))
        for _ in range(20):
            await user.should_see(marker="table")
            if table.options:
                break
        table.value = "lignes"
        await user.should_see("C'est une clé de la table", retries=20)
        table.value = "articles"
        await user.should_see("articles : 4 champs", retries=20)
        assert next(iter(user.find(marker="name").elements)).value == "articles"
        pick("changes", "modifie")
        user.find(marker="create").click()
        await user.should_see("2 documents dans l'index « articles ».", retries=50)
        await user.open("/dataset/articles/edit")
        await user.should_see("articles : 4 champs", retries=20)
        await user.should_not_see(marker="upload")
        assert next(iter(user.find(marker="changes").elements)).value == "modifie"
        await user.open("/datasets/new")
        pick("origin", "table")
        await user.should_see(marker="connection")
        pick("connection", "no")
        await user.should_see("Impossible de lire cette base", retries=20)
    options = backend.dataset("articles").source_ref.options
    assert (options["connection"], options["incremental_field"]) == ("env:ERP_URL", "modifie")


def test_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[LocalBackend] = []
    monkeypatch.setattr("whoosh_ng_studio.__main__.run", lambda backend, **_: seen.append(backend))
    space = ["--workspace", str(tmp_path / "ws")]
    main([*space, "--connection", "erp=sqlite:///a.db?x=1"])
    assert seen[0].workspace is not None
    assert seen[0].workspace.connections == {"erp": "sqlite:///a.db?x=1"}
    for wrong in (
        ["--connection", "erp=env:X"],
        [*space, "--connection", "erp"],
        [*space, "--connection", "erp=postgresql://app:hunter2@db/shop"],
    ):
        with pytest.raises(SystemExit):
            main(wrong)
    assert "hunter2" not in capsys.readouterr().err


async def _choose(user, table: str) -> None:
    await user.open("/datasets/new")
    next(iter(user.find(marker="origin").elements)).value = "table"
    await user.should_see(marker="table")
    widget = next(iter(user.find(marker="table").elements))
    for _ in range(20):
        await user.should_see(marker="table")
        if widget.options:
            break
    widget.value = table
    await user.should_see(f"{table} : ", retries=20)


async def test_a_key_of_several_columns(backend: LocalBackend, db: Path) -> None:
    async with user_simulation(build_root(backend)) as user:
        await _choose(user, "lignes")
        assert next(iter(user.find(marker="id-columns").elements)).value == ["commande", "ligne"]
        user.find(marker="create").click()
        await user.should_see("2 documents dans l'index « lignes ».", retries=50)
    dataset = backend.dataset("lignes")
    assert "key_columns" not in dataset.source_ref.options  # the table declares its key
    page = backend.query("lignes", QueryRequest("A2"))
    assert [hit.doc_id for hit in page.hits] == ["1|2"]
    assert page.hits[0].fields["commande"] == 1  # the columns stay fields of their own
    with sqlite3.connect(db) as con:
        con.execute("update lignes set article = 'A9' where ligne = 2")
    con.close()
    assert backend.sync("lignes", "full").counters.updated == 2
    assert backend.query("lignes", QueryRequest("A9")).total == 1


async def test_a_table_without_any_key(backend: LocalBackend, db: Path) -> None:
    async with user_simulation(build_root(backend)) as user:
        await _choose(user, "tarifs")
        columns = next(iter(user.find(marker="id-columns").elements))
        assert columns.value == ["client", "article"]
        await user.should_see("Unique sur les 4 lignes lues.")
        columns.value = ["client"]
        await user.should_see("2 lignes sur 4 ont un identifiant déjà vu")
        user.find(marker="create").click()  # the database is asked, whatever the sample says
        await user.should_see("ne convient pas à toute la table", retries=50)
        assert backend.datasets() == []
        columns.value = ["client", "article"]
        user.find(marker="create").click()
        await user.should_see("4 documents dans l'index « tarifs ».", retries=50)
        await user.open("/dataset/tarifs/edit")
        await user.should_see("tarifs : 3 champs", retries=20)
        assert next(iter(user.find(marker="id-columns").elements)).value == ["client", "article"]
        await user.should_not_see(marker="lost")
    assert backend.dataset("tarifs").source_ref.options["key_columns"] == ["client", "article"]
