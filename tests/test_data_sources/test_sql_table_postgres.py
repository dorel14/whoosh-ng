"""PostgreSQL integration test for table mode.

Skipped unless ``WHOOSH_NG_POSTGRES_URL`` is set (CI job ``async-postgres``)
and a synchronous driver (psycopg or psycopg2) is installed.
"""

from __future__ import annotations

import os
import uuid

import pytest

PG_URL = os.environ.get("WHOOSH_NG_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not PG_URL, reason="WHOOSH_NG_POSTGRES_URL is not set")


def _sync_url() -> str:
    assert PG_URL is not None
    for driver in ("psycopg", "psycopg2"):
        try:
            __import__(driver)
        except ImportError:
            continue
        return "postgresql+" + driver + "://" + PG_URL.split("://", 1)[1]
    pytest.skip("no synchronous PostgreSQL driver installed")


def test_keyset_scan_and_resume_on_postgres() -> None:
    import sqlalchemy as sa

    from whoosh_modern.data_sources.checkpoint import Checkpoint
    from whoosh_modern.data_sources.sql_introspection import describe_table
    from whoosh_modern.data_sources.sql_table import SQLTableSource

    url = _sync_url()
    name = f"wng_tbl_{uuid.uuid4().hex[:8]}"
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        conn.execute(sa.text(f'CREATE TABLE "{name}" (id integer PRIMARY KEY, label text)'))
        conn.execute(
            sa.text(f"INSERT INTO \"{name}\" SELECT g, 'r' || g FROM generate_series(1, 25) g")
        )
    try:
        info = describe_table(engine, name)
        assert info.primary_key == ("id",)
        assert info.columns[1].nullable
        src = SQLTableSource(url, name, batch_size=10)
        assert [d["id"] for d in src.iter_documents()] == list(range(1, 26))
        resumed = SQLTableSource(url, name, batch_size=10).scan_from(Checkpoint(tie_break=20))
        assert [d["id"] for d in resumed] == [21, 22, 23, 24, 25]
        with src._get_engine().connect() as conn, pytest.raises(sa.exc.DBAPIError):
            conn.execute(sa.text(f'DELETE FROM "{name}"'))
        src.close()
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text(f'DROP TABLE "{name}"'))
        engine.dispose()
