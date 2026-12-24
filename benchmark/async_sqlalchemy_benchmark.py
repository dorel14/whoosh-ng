"""Compare SQLAlchemySource and AsyncSQLAlchemySource indexing throughput.

Both sources read the same generated table and feed the same Whoosh schema;
only the read path differs. For each run it reports documents per second and
the peak of Python allocations (``tracemalloc``), measured in a separate pass
so that tracing does not slow the timed run.

Not collected by pytest. Examples::

    python benchmark/async_sqlalchemy_benchmark.py --rows 100000
    python benchmark/async_sqlalchemy_benchmark.py --rows 20000 \\
        --url postgresql+asyncpg://user:pass@localhost:5432/db --json out.json

With ``--url`` (PostgreSQL), the sync source needs a sync driver: install
``psycopg[binary]`` (or pass ``--sync-url``). The benchmark creates and drops
its own table ``whoosh_bench``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sqlite3
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

TABLE = "whoosh_bench"
QUERY = f"SELECT id, title, body, score, updated_at FROM {TABLE} ORDER BY id"
WORDS = ("alpha", "beta", "gamma", "delta", "search", "index", "query", "token", "field", "score")


def _row(i: int) -> tuple[int, str, str, int, str]:
    body = " ".join(WORDS[(i + k) % len(WORDS)] for k in range(24))
    return (i, f"title {i}", f"{body} doc{i}", i % 1000, f"2024-01-01T00:{i % 60:02d}:00")


def _make_sqlite(path: Path, rows: int) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        f"CREATE TABLE {TABLE} (id INTEGER PRIMARY KEY, title TEXT, body TEXT, "
        "score INTEGER, updated_at TEXT)"
    )
    conn.executemany(f"INSERT INTO {TABLE} VALUES (?, ?, ?, ?, ?)", map(_row, range(rows)))
    conn.commit()
    conn.close()


async def _make_postgres(url: str, rows: int) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
            await conn.execute(
                text(
                    f"CREATE TABLE {TABLE} (id integer PRIMARY KEY, title text, body text, "
                    "score integer, updated_at text)"
                )
            )
            insert = text(f"INSERT INTO {TABLE} VALUES (:id, :title, :body, :score, :updated_at)")
            for start in range(0, rows, 5000):
                chunk = [
                    dict(zip(("id", "title", "body", "score", "updated_at"), _row(i), strict=True))
                    for i in range(start, min(rows, start + 5000))
                ]
                await conn.execute(insert, chunk)
    finally:
        await engine.dispose()


async def _drop_postgres(url: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
    finally:
        await engine.dispose()


def _new_index(directory: Path) -> Any:
    from whoosh.fields import ID, NUMERIC, TEXT, Schema
    from whoosh.index import create_in

    directory.mkdir(parents=True, exist_ok=True)
    schema = Schema(
        id=NUMERIC(stored=True),
        title=TEXT(stored=True),
        body=TEXT,
        score=NUMERIC,
        updated_at=ID,
    )
    return create_in(str(directory), schema)


def run_sync(sync_url: str, directory: Path, batch_size: int) -> int:
    """Index with the blocking SQLAlchemySource."""
    from sqlalchemy import create_engine

    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
    from whoosh_modern.indexing.batch_writer import BatchIndexWriter

    engine = create_engine(sync_url)
    try:
        source = SQLAlchemySource(engine, QUERY, allow_free_query=True)
        total = 0
        with BatchIndexWriter(_new_index(directory), batch_size=batch_size) as writer:
            for batch in source.stream_batches(batch_size):
                total += writer.add_batch(batch)
        return total
    finally:
        engine.dispose()


async def run_async(url: str, directory: Path, batch_size: int) -> int:
    """Index with AsyncSQLAlchemySource and aindex."""
    from whoosh_modern.data_sources.sqlalchemy_async_ds import AsyncSQLAlchemySource
    from whoosh_modern.indexing.async_writer import aindex

    async with AsyncSQLAlchemySource(
        url, QUERY, fetch_size=batch_size, allow_free_query=True
    ) as source:
        report = await aindex(source, _new_index(directory), batch_size=batch_size)
    return report.documents


def _measure(label: str, rows: int, fn: Callable[[Path], int], workdir: Path) -> dict[str, Any]:
    started = time.perf_counter()
    count = fn(workdir / f"{label}-time")
    elapsed = time.perf_counter() - started
    if count != rows:
        raise RuntimeError(f"{label}: indexed {count} documents, expected {rows}")

    tracemalloc.start()
    try:
        fn(workdir / f"{label}-mem")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {
        "source": label,
        "rows": rows,
        "seconds": round(elapsed, 3),
        "docs_per_second": round(rows / elapsed),
        "peak_python_mb": round(peak / 2**20, 1),
    }


def _print_table(results: list[dict[str, Any]]) -> None:
    headers = ("source", "rows", "seconds", "docs_per_second", "peak_python_mb")
    widths = [max(len(h), *(len(str(r[h])) for r in results)) for h in headers]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True))
    print(line)
    print("  ".join("-" * w for w in widths))
    for r in results:
        print("  ".join(str(r[h]).ljust(w) for h, w in zip(headers, widths, strict=True)))


def main(argv: list[str] | None = None) -> int:
    """Run the benchmark and print (and optionally save) the results."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rows", type=int, default=100_000, help="rows to generate")
    parser.add_argument("--batch-size", type=int, default=1000, help="rows per batch")
    parser.add_argument("--url", help="async PostgreSQL URL (default: SQLite + aiosqlite)")
    parser.add_argument("--sync-url", help="sync URL for the blocking source")
    parser.add_argument("--json", type=Path, help="write the results to this JSON file")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="whoosh-bench-") as tmp:
        workdir = Path(tmp)
        if args.url:
            async_url = args.url
            sync_url = args.sync_url or async_url.replace("+asyncpg", "+psycopg")
            backend = "postgresql"
            asyncio.run(_make_postgres(async_url, args.rows))
        else:
            db = workdir / "bench.db"
            _make_sqlite(db, args.rows)
            async_url = f"sqlite+aiosqlite:///{db.as_posix()}"
            sync_url = args.sync_url or f"sqlite:///{db.as_posix()}"
            backend = "sqlite"
        try:
            results = [
                _measure(
                    "sync",
                    args.rows,
                    lambda d: run_sync(sync_url, d, args.batch_size),
                    workdir,
                ),
                _measure(
                    "async",
                    args.rows,
                    lambda d: asyncio.run(run_async(async_url, d, args.batch_size)),
                    workdir,
                ),
            ]
        finally:
            if args.url:
                asyncio.run(_drop_postgres(async_url))

    print(f"backend={backend} python={platform.python_version()} {platform.platform()}")
    _print_table(results)
    if args.json:
        payload = {
            "backend": backend,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "batch_size": args.batch_size,
            "results": results,
        }
        args.json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
