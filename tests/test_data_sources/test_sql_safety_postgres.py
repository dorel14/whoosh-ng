"""PostgreSQL integration tests for read-only sessions and statement timeouts.

Skipped unless ``WHOOSH_NG_POSTGRES_URL`` is set (CI job ``async-postgres``),
for example ``postgresql+asyncpg://whoosh:whoosh@localhost:5432/whoosh``.
"""

from __future__ import annotations

import os
import time
import uuid

import pytest
import pytest_asyncio

PG_URL = os.environ.get("WHOOSH_NG_POSTGRES_URL")

pytestmark = [
    pytest.mark.skipif(not PG_URL, reason="WHOOSH_NG_POSTGRES_URL is not set"),
    pytest.mark.asyncio,
]

pytest.importorskip("asyncpg")
pytest.importorskip("greenlet")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from whoosh_modern.data_sources.errors import UnsafeQueryError  # noqa: E402
from whoosh_modern.data_sources.sql_safety import (  # noqa: E402
    SQLSafety,
    install_engine_safety,
    validate_select_only,
)
from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource  # noqa: E402


@pytest_asyncio.fixture
async def engine():
    assert PG_URL is not None
    eng = create_async_engine(PG_URL)
    install_engine_safety(eng, SQLSafety(statement_timeout_ms=500))
    yield eng
    await eng.dispose()


async def test_read_only_session_refuses_writes(engine) -> None:
    name = f"whoosh_ro_{uuid.uuid4().hex[:8]}"
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError, match="read-only"):
            await conn.execute(text(f"CREATE TABLE {name} (a int)"))
    async with engine.connect() as conn:
        assert (await conn.execute(text("SHOW default_transaction_read_only"))).scalar() == "on"


async def test_read_only_refuses_modifying_cte(engine) -> None:
    assert PG_URL is not None
    name = f"whoosh_cte_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(PG_URL)
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE TABLE {name} (a int)"))
    sql = f"WITH x AS (INSERT INTO {name} VALUES (1) RETURNING a) SELECT * FROM x"
    try:
        # The validator refuses this text; the session must refuse it too.
        with pytest.raises(UnsafeQueryError):
            validate_select_only(sql, "postgres")
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError, match="read-only"):
                await conn.execute(text(sql))
        async with admin.connect() as conn:
            assert (await conn.execute(text(f"SELECT count(*) FROM {name}"))).scalar() == 0
    finally:
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP TABLE {name}"))
        await admin.dispose()


async def test_statement_timeout_cancels_slow_query(engine) -> None:
    start = time.monotonic()
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError, match="statement timeout"):
            await conn.execute(text("SELECT pg_sleep(10)"))
    assert time.monotonic() - start < 8
    async with engine.connect() as conn:
        assert (await conn.execute(text("SHOW statement_timeout"))).scalar() == "500ms"


async def test_source_from_url_is_read_only() -> None:
    assert PG_URL is not None
    async with AsyncSQLAlchemySource(
        PG_URL,
        "SELECT generate_series(1, 300) AS n",
        allow_free_query=True,
        safety=SQLSafety(statement_timeout_ms=5000, preview_limit=7),
    ) as source:
        assert len(await source.apreview()) == 7
        async with source._get_engine().connect() as conn:  # pyright: ignore[reportPrivateUsage]
            with pytest.raises(DBAPIError, match="read-only"):
                await conn.execute(text("CREATE TEMP TABLE x (a int)"))
