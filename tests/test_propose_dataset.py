"""From a real-life source to a dataset, with the engine alone."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.datasets import DatasetError, FileDatasetStore
from whoosh_modern.datasets.propose import (
    EmptySourceError,
    api_ref,
    file_ref,
    preview_source,
    propose_dataset,
    table_ref,
)
from whoosh_modern.sync import FileJobStore, SyncManager

ROWS = [
    f"{n // 3};{n % 3};Chaise pliante en bois de hêtre n°{n % 5};{n},50;{n % 28 + 1:02}/04/2026"
    for n in range(40)
]
LINES = ["Commande;Ligne;Désignation;Prix;Créé le", *ROWS, "99;0;Béton;abc;01/05/2026"]


@pytest.fixture
def orders(tmp_path: Path) -> Path:
    path = tmp_path / "commandes.csv"
    path.write_bytes("\n".join(LINES).encode("cp1252"))
    return path


def test_a_french_windows_file_without_studio(orders: Path, tmp_path: Path) -> None:
    dataset = propose_dataset("commandes", file_ref(orders, date_format="%d/%m/%Y"))
    roles = {f.target: f.role for f in dataset.mapping.fields}
    assert roles == {
        "Commande": "numeric",
        "Ligne": "numeric",
        "Désignation": "text",
        "Prix": "numeric",  # although one price is not a number
        "Créé_le": "date",
        "id": "id",
    }
    assert dataset.validate() == []
    store = FileDatasetStore(tmp_path / "datasets")
    store.save(dataset)
    index = RamStorage().create_index(dataset.build_schema())
    jobs, checkpoints = FileJobStore(tmp_path / "jobs"), FileCheckpointStore(tmp_path / "cp")
    run = SyncManager(store, index, jobs, checkpoints).run("commandes", "full")
    assert (run.counters.created, run.counters.errors, run.counters.unreadable) == (41, 0, 1)
    with index.searcher() as searcher:
        assert searcher.document(id="99|0")["Désignation"] == "Béton"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_encoding_auto(tmp_path: Path, encoding: str) -> None:
    (tmp_path / "a.csv").write_bytes("id,nom\n1,Été\n".encode(encoding))
    (tmp_path / "a.json").write_bytes('[{"id": 1, "nom": "Été"}]'.encode(encoding))
    for source in (
        FastCSVSource(str(tmp_path / "a.csv"), encoding="auto"),
        JSONSource(str(tmp_path / "a.json"), encoding="auto"),
    ):
        assert [row["nom"] for row in source.iter_documents()] == ["Été"]
    assert FastCSVSource(str(tmp_path / "nope.csv"), encoding="auto").encoding == "utf-8"


def test_a_table_without_key(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    with sqlite3.connect(path) as con:
        con.execute("create table tarifs(client text, article text, prix numeric(10, 2))")
        con.executemany(
            "insert into tarifs values (?, ?, ?)",
            [(f"C{n % 3}", f"A{n // 3}", n) for n in range(9)],
        )
    con.close()
    pytest.importorskip("sqlalchemy")
    dataset = propose_dataset("tarifs", table_ref(f"sqlite:///{path}", "tarifs"))
    assert dataset.source_ref.options["key_columns"] == ["client", "article"]


def test_api_ref() -> None:
    api = {"url": "https://h/v1/", "auth": {"type": "bearer", "token": "env:T"}}
    ref = api_ref(api, "products?active=1", pagination="page", document_path=None)
    assert ref.options == {
        **api,
        "url": "https://h/v1/products?active=1",
        "pagination": "page",
        "flatten": True,
    }
    with pytest.raises(ValueError, match="under the URL"):
        api_ref(api, "%2e%2e/admin")


def test_what_cannot_be_proposed(tmp_path: Path) -> None:
    (tmp_path / "empty.csv").write_text("a,b\n")
    (tmp_path / "same.csv").write_text("a,b\n1,2\n1,2\n")
    with pytest.raises(EmptySourceError):
        preview_source(file_ref(tmp_path / "empty.csv"))
    with pytest.raises(DatasetError, match="choose the identifier"):
        propose_dataset("same", file_ref(tmp_path / "same.csv"))
    with pytest.raises(ValueError, match="no connector"):
        file_ref(tmp_path / "a.exe")


def test_import_order() -> None:
    """Importing it first works: datasets and sync use each other."""
    code = "import whoosh_modern.datasets.propose, whoosh_modern.sync"
    subprocess.run([sys.executable, "-c", code], check=True)
