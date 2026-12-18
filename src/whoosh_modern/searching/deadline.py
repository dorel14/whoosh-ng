"""Searcher proxy that stops each search step once a deadline has passed.

Used to give a search a time budget: :meth:`DeadlineSearcher.search` runs
under a ``TimeLimitCollector`` for the time left, so the worker stops instead
of running on after the caller gave up.
"""

from __future__ import annotations

import time
from typing import Any

from whoosh.searching import TimeLimit


class DeadlineSearcher:
    """Searcher proxy that stops each search step once a deadline passed.

    ``search()`` runs under a ``TimeLimitCollector`` for the time left;
    ``docs_for_query()`` (used by aggregations) checks the deadline first.
    Other attributes are those of the wrapped searcher.

    Args:
        searcher: The searcher to wrap.
        deadline: ``time.monotonic()`` value after which searches stop.
        timeout_error: Exception raised once the deadline has passed.
    """

    def __init__(
        self, searcher: Any, deadline: float, timeout_error: type[Exception] = TimeLimit
    ) -> None:
        self._searcher = searcher
        self._deadline = deadline
        self._timeout_error = timeout_error

    def check(self) -> float:
        """Return the seconds left.

        Returns:
            The time left before the deadline, in seconds.

        Raises:
            Exception: ``timeout_error`` once the deadline has passed.
        """
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise self._timeout_error()
        return left

    def search(self, q: Any, **kwargs: Any) -> Any:
        """Run ``searcher.search`` under a time limit.

        Args:
            q: The query.
            **kwargs: Collector options, as for ``Searcher.search``.

        Returns:
            The search results.
        """
        from whoosh.collectors import TimeLimitCollector

        collector = TimeLimitCollector(
            self._searcher.collector(**kwargs), self.check(), use_alarm=False
        )
        self._searcher.search_with_collector(q, collector)
        return collector.results()

    def docs_for_query(self, q: Any) -> Any:
        """Check the deadline, then return the matching document numbers."""
        self.check()
        return self._searcher.docs_for_query(q)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._searcher, name)
