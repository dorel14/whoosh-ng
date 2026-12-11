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

    def get(self) -> Any:
        """Return the calling thread's searcher, opened or refreshed as needed.

        The searcher stays open: do not close it. Results it returned stay
        readable in this thread until the index changes and a later
        :meth:`get` refreshes the searcher, or until :meth:`close`.

        Returns:
            An open searcher on the latest version of the index.
        """
        ident = threading.get_ident()
        with self._lock:
            searcher = self._searchers.get(ident)
        if searcher is not None:
            fresh = searcher.refresh()  # same object while the index is unchanged
            if fresh is not searcher:
                with self._lock:
                    self._searchers[ident] = fresh
            return fresh
        searcher = self._index.searcher(**self._kwargs)
        with self._lock:
            alive = {t.ident for t in threading.enumerate()}
            dead = [self._searchers.pop(k) for k in list(self._searchers) if k not in alive]
            self._searchers[ident] = searcher
        for old in dead:  # searchers left by finished threads
            old.close()
        return searcher

    def close(self) -> None:
        """Close every searcher. A later :meth:`get` opens new ones."""
        with self._lock:
            searchers = list(self._searchers.values())
            self._searchers.clear()
        for searcher in searchers:
            searcher.close()


__all__ = ["ThreadLocalSearchers"]
