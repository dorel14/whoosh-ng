"""Backup benchmark: full, incremental, lock hold, restore and verify times.

Usage::

    python benchmark/bench_backup.py 2000

Prints one JSON object (seconds). The write-lock hold time is measured by
wrapping ``take_snapshot``.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.backup import LocalDestination, backup_index, restore_index, verify_backup
from whoosh_modern.backup import snapshot as snapshot_mod


def _timed(fn):
    t = time.perf_counter()
    result = fn()
    return result, round(time.perf_counter() - t, 4)


def main(n: int) -> dict:
    """Run the benchmark on an index of ``n`` documents.

    Returns:
        Timings in seconds.
    """
    schema = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "ix").mkdir()
        ix = create_in(str(root / "ix"), schema)
        with ix.writer() as w:
            for i in range(n):
                w.add_document(id=str(i), body=f"document {i} lorem ipsum dolor sit amet")
        dest = LocalDestination(root / "dest")

        lock_times: list[float] = []
        original = snapshot_mod.take_snapshot

        def timed_snapshot(*a, **k):
            t = time.perf_counter()
            try:
                return original(*a, **k)
            finally:
                lock_times.append(time.perf_counter() - t)

        snapshot_mod.take_snapshot = timed_snapshot
        try:
            _, full = _timed(lambda: backup_index(ix, dest))
            with ix.writer() as w:
                w.add_document(id="new", body="one more")
            _, incr = _timed(lambda: backup_index(ix, dest))
        finally:
            snapshot_mod.take_snapshot = original
        m, verify = _timed(lambda: verify_backup(dest, None))
        _, restore = _timed(lambda: restore_index(dest, m.backup_id, root / "restored"))
        ix.close()
    return {
        "docs": n,
        "full_backup_s": full,
        "incremental_backup_s": incr,
        "snapshot_s": [round(t, 4) for t in lock_times],  # upper bound of the lock hold
        "verify_s": verify,
        "restore_s": restore,
    }


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "2000"
    if not arg.isdigit():
        sys.exit(f"usage: {sys.argv[0]} [N_DOCS]  (positive integer, got {arg!r})")
    print(json.dumps(main(int(arg)), indent=2))
