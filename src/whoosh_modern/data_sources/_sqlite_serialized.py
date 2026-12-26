"""SQLite connection whose calls are serialized between threads.

A statement deadline installs Python callbacks on the connection. A thread
running a statement holds SQLite's connection mutex and needs the GIL to run
them; another thread calling into the same connection can hold the GIL while
it waits for that mutex, which freezes the process (#577). Taking a Python
lock first prevents it: waiting for that lock releases the GIL.

The module name contains ``sqlite`` on purpose: the dialect of a connection
is guessed from the module of its class.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import sqlite3
import threading
from typing import Any

__all__ = ["SerializedConnection"]


class _SerializedCursor(sqlite3.Cursor):
    """Cursor holding its connection's lock during every call into SQLite."""

    def __init__(self, connection: SerializedConnection) -> None:
        super().__init__(connection)
        self._lock = connection.lock

    def execute(self, sql: str, parameters: Any = (), /) -> _SerializedCursor:
        with self._lock:
            super().execute(sql, parameters)
        return self

    def executemany(self, sql: str, parameters: Any, /) -> _SerializedCursor:
        with self._lock:
            super().executemany(sql, parameters)
        return self

    def executescript(self, sql_script: str, /) -> _SerializedCursor:
        with self._lock:
            super().executescript(sql_script)
        return self

    def fetchone(self) -> Any:
        with self._lock:
            return super().fetchone()

    def fetchmany(self, size: int | None = None) -> list[Any]:
        with self._lock:
            return super().fetchmany(self.arraysize if size is None else size)

    def fetchall(self) -> list[Any]:
        with self._lock:
            return super().fetchall()

    def __next__(self) -> Any:
        with self._lock:
            return super().__next__()

    def close(self) -> None:
        with self._lock:
            super().close()


class SerializedConnection(sqlite3.Connection):
    """``sqlite3.Connection`` that several threads can use with callbacks set.

    Pass it as ``factory=`` to :func:`sqlite3.connect`, with
    ``check_same_thread=False``.

    Attributes:
        lock: Re-entrant lock held during every call into SQLite.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.lock = threading.RLock()

    def cursor(self, factory: Any = _SerializedCursor) -> Any:
        with self.lock:
            return super().cursor(factory)

    # The C shortcuts do not call the cursor's Python methods.
    def execute(self, sql: str, parameters: Any = (), /) -> Any:
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql: str, parameters: Any, /) -> Any:
        return self.cursor().executemany(sql, parameters)

    def executescript(self, sql_script: str, /) -> Any:
        return self.cursor().executescript(sql_script)

    def commit(self) -> None:
        with self.lock:
            super().commit()

    def rollback(self) -> None:
        with self.lock:
            super().rollback()

    def close(self) -> None:
        with self.lock:
            super().close()
