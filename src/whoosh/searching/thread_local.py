"""One open searcher per thread, refreshed when the index changes.

A :class:`~whoosh.searching.Searcher` is not safe to share between threads:
posting reads seek and read a shared file position. Opening a searcher for
every request is safe but costs a few milliseconds per segment. This helper
keeps one searcher per thread instead, and refreshes it when the index has a
new generation.
"""

from __future__ import annotations

import threading
from typing import Any


class ThreadLocalSearchers:
    """Keep one searcher per thread for an index.

    Args:
        index: The index to search.
        **searcher_kwargs: Forwarded to ``index.searcher()`` (for example
            ``weighting``).
    """

    def __init__(self, index: Any, **searcher_kwargs: Any) -> None:
        self._index = index
        self._kwargs = searcher_kwargs
        self._searchers: dict[int, Any] = {}
        self._lock = threading.Lock()
        self._closed = False

    def get(self) -> Any:
        """Return the calling thread's searcher, opened or reopened as needed.

        The searcher stays open: do not close it. Results it returned stay
        readable in this thread until the index changes and a later
        :meth:`get` reopens the searcher, or until :meth:`close`. A reopened
        searcher gets the same ``searcher_kwargs`` as the first one.

        Returns:
            An open searcher on the latest version of the index.

        Raises:
            RuntimeError: If :meth:`close` was called.
        """
        ident = threading.get_ident()
        with self._lock:
            if self._closed:
                raise RuntimeError("ThreadLocalSearchers is closed")
            searcher = self._searchers.get(ident)
        if searcher is not None and searcher.up_to_date():
            return searcher
        new = self._index.searcher(**self._kwargs)
        with self._lock:
            if self._closed:  # close() ran while the searcher was opening
                stale = [new]
            else:
                alive = {t.ident for t in threading.enumerate()}
                stale = [self._searchers.pop(k) for k in list(self._searchers) if k not in alive]
                old = self._searchers.get(ident)
                if old is not None:
                    stale.append(old)  # out of date: replaced below
                self._searchers[ident] = new
        for s in stale:  # out of date, from finished threads, or opened too late
            s.close()
        if new.is_closed:
            raise RuntimeError("ThreadLocalSearchers is closed")
        return new

    def close(self) -> None:
        """Close every searcher. A later :meth:`get` raises ``RuntimeError``."""
        with self._lock:
            self._closed = True
            searchers = list(self._searchers.values())
            self._searchers.clear()
        for searcher in searchers:
            searcher.close()


__all__ = ["ThreadLocalSearchers"]
