"""What a real SQL table brings that files do not: references, decimals, UUID keys."""

from __future__ import annotations

from datetime import time
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from whoosh_modern.data_sources.errors import ConnectionFailed
from whoosh_modern.data_sources.secrets import holds_secret
from whoosh_modern.datasets import DatasetError, SourceRef
from whoosh_modern.discovery import analyze

sqlalchemy = pytest.importorskip("sqlalchemy")

from whoosh_modern.data_sources.sql_table import SQLTableSource, source_tables  # noqa: E402


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("env:DB_URL", False),
        ("postgresql://app:${env:DB_PASSWORD}@db/shop", False),
        ("postgresql://app:${keyring:erp/app}@db/shop?token=${env:TOKEN}", False),
        ("postgresql://app@db/shop", False),
        ("postgresql://app:hunter2@db/shop", True),
        ("postgresql://app:hunter${env:X}@db/shop", True),
        ("postgresql://db/shop?password=hunter2", True),
    ],
)
def test_holds_secret(text: str, secret: bool) -> None:
    assert holds_secret(text) is secret
    if secret:
        with pytest.raises(DatasetError, match="inline credential"):
            SourceRef("sql_table", {"connection": text})
    else:
        assert SourceRef("sql_table", {"connection": text}).options["connection"] == text


def test_source_tables(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'a.db'}"
    engine = sqlalchemy.create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql("create table b(x int)")
        conn.exec_driver_sql("create table a(x int)")
        conn.exec_driver_sql("create view v as select * from a")
    engine.dispose()
    assert source_tables(url) == ((None, "a"), (None, "b"))
    with pytest.raises(ConnectionFailed) as caught:
        source_tables(f"sqlite:///{tmp_path}/nope/a.db")
    assert "Cannot list the tables" in str(caught.value)


def test_types_only_a_database_returns() -> None:
    rows = [
        {
            "price": Decimal("12.50"),
            "count": Decimal("3"),
            "uid": UUID(int=n),
            "opens": time(8, 30),
        }
        for n in range(3)
    ]
    report = analyze(rows)
    kinds = {f.name: f.normalized_type for f in report.fields}
    assert kinds == {"price": "float", "count": "int", "uid": "string", "opens": "string"}


def test_keys_declared_by_the_table(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'a.db'}"
    engine = sqlalchemy.create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql("create table n(id numeric(10, 0) primary key, v numeric(10, 2))")
        conn.exec_driver_sql("insert into n values (1, 2), (2, 3)")
        conn.exec_driver_sql("create table u(t text, id char(36) primary key)")
        for n in range(3):
            conn.exec_driver_sql("insert into u values (?, ?)", (f"title {n}", str(UUID(int=n))))
    engine.dispose()
    for table, kinds in (("n", ["int", "float"]), ("u", ["string", "string"])):
        source = SQLTableSource(url, table)
        report = analyze(source)
        source.close()
        assert report.id_candidates[0] == "id"
        assert [f.normalized_type for f in report.fields] == kinds
