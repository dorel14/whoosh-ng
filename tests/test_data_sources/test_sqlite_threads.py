"""A SQLite source with a statement deadline can be used by several threads."""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from whoosh_modern.data_sources.sql import SQLSource, open_connection
from whoosh_modern.data_sources.sql_safety import SQLSafety, dbapi_dialect

# Run in a child process: the deadlock holds the GIL, so no in-process
# timeout could interrupt it.
SCRIPT = """
import sys, threading
from whoosh_modern.data_sources.sql import open_connection
from whoosh_modern.data_sources.sql_safety import SQLSafety

conn = open_connection(sys.argv[1], SQLSafety(read_only=False, statement_timeout_ms=30000))
conn.execute("create table t(i integer)")
conn.executemany("insert into t values (?)", [(i,) for i in range(5000)])
conn.commit()
errors = []

def work():
    try:
        for _ in range(20):
            cursor = conn.cursor()
            cursor.execute("select i from t order by i desc")
            total = 0
            while batch := cursor.fetchmany(100):
                total += len(batch)
            assert total == 5000
            assert len(list(conn.execute("select i from t limit 50"))) == 50
    except Exception as exc:
        errors.append(exc)

threads = [threading.Thread(target=work) for _ in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
assert not errors, errors
"""


def test_threads_share_a_connection_with_a_deadline(tmp_path: Path) -> None:
    subprocess.run([sys.executable, "-c", SCRIPT, str(tmp_path / "t.db")], check=True, timeout=120)


@pytest.mark.parametrize("timeout_ms", [None, 1000])
def test_connection_is_still_recognised_as_sqlite(tmp_path: Path, timeout_ms: int | None) -> None:
    conn = open_connection(str(tmp_path / "t.db"), SQLSafety(statement_timeout_ms=timeout_ms))
    try:
        assert dbapi_dialect(conn) == "sqlite"
    finally:
        conn.close()


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_incremental_sync_with_a_deadline(tmp_path: Path) -> None:
    """A datetime is bound as ISO text on a serialized connection too."""
    conn = open_connection(
        str(tmp_path / "t.db"), SQLSafety(read_only=False, statement_timeout_ms=1000)
    )
    conn.execute("create table t(id integer, updated_at text)")
    conn.execute("insert into t values (1, '2020-01-01 00:00:00'), (2, '2030-01-01 00:00:00')")
    conn.commit()
    source = SQLSource(
        conn, "select * from t", incremental_field="updated_at", allow_free_query=True
    )
    try:
        changed = [doc["id"] for doc in source.iter_changes(datetime(2025, 1, 1))]
    finally:
        conn.close()
    assert changed == [2]
