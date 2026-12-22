"""A registry of named indexes searched together.

:class:`SearchHub` keeps indexes under names, with a default weight each,
groups them into collections, and searches any set of them through
:class:`~whoosh_modern.searching.multi.MultiIndexSearcher`::

    hub = SearchHub()
    hub.register("products", products_ix, weight=2.0)
    hub.register("tickets", tickets_app)
    hub.auto_discover("indexes/")          # one index per subdirectory
    hub.create_collection("crm", ["customers", "orders", "tickets"])
    results = hub.search("john doe", collection="crm")
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from whoosh.index import Index
from whoosh.searching.thread_local import ThreadLocalSearchers
from whoosh_modern.searching.multi import MultiIndexSearcher, MultiResults

logger = logging.getLogger(__name__)

__all__ = ["SearchHub"]


class SearchHub:
    """Named indexes, their default weights and collections.

    Registration and search may happen from different threads: each search
    works on a snapshot of the registry.
    """

    def __init__(self, rrf_k: int = 60) -> None:
        """Create an empty hub.

        Args:
            rrf_k: The ``k`` constant of Reciprocal Rank Fusion.
        """
        self.rrf_k = rrf_k
        self._targets: dict[str, Any] = {}
        self._weights: dict[str, float] = {}
        self._collections: dict[str, list[str]] = {}
        self._lock = threading.Lock()
        # Reused across searches: opening a searcher costs a few ms per segment.
        self._searchers: dict[str, ThreadLocalSearchers] = {}
        self._executor: ThreadPoolExecutor | None = None

    def register(self, name: str, target: Any, weight: float = 1.0, replace: bool = False) -> None:
        """Add an index under ``name``.

        Args:
            name: The index name, reported as ``hit.index``.
            target: A Whoosh ``Index`` or a ``SearchApplication``.
            weight: Default fusion weight of the index.
            replace: Replace an index already registered under ``name``.

        Raises:
            ValueError: If ``name`` is taken (without ``replace``) or the
                weight is negative.
        """
        if weight < 0:
            raise ValueError("weight must not be negative")
        with self._lock:
            if name in self._targets and not replace:
                raise ValueError(f"index {name!r} is already registered")
            self._targets[name] = target
            self._weights[name] = float(weight)
            stale = self._searchers.pop(name, None)
        if stale is not None:
            stale.close()

    def unregister(self, name: str) -> None:
        """Remove an index, also from every collection.

        Args:
            name: The index name.

        Raises:
            KeyError: If no index has that name.
        """
        with self._lock:
            if name not in self._targets:
                raise KeyError(f"unknown index {name!r}")
            del self._targets[name]
            del self._weights[name]
            for members in self._collections.values():
                if name in members:
                    members.remove(name)
            stale = self._searchers.pop(name, None)
        if stale is not None:
            stale.close()

    def close(self) -> None:
        """Close the searchers and the thread pool kept between searches.

        The hub stays usable: a later search opens them again.
        """
        with self._lock:
            searchers = list(self._searchers.values())
            self._searchers.clear()
            executor, self._executor = self._executor, None
        for searchers_of_index in searchers:
            searchers_of_index.close()
        if executor is not None:
            executor.shutdown(wait=False)

    def names(self) -> list[str]:
        """Return the registered index names, in registration order."""
        with self._lock:
            return list(self._targets)

    def weights(self) -> dict[str, float]:
        """Return index name -> default weight, from one consistent snapshot."""
        with self._lock:
            return {name: self._weights[name] for name in self._targets}

    def get(self, name: str) -> Any:
        """Return the index registered under ``name``.

        Raises:
            KeyError: If no index has that name.
        """
        with self._lock:
            if name not in self._targets:
                raise KeyError(f"unknown index {name!r}")
            return self._targets[name]

    def weight(self, name: str) -> float:
        """Return the default weight of an index.

        Raises:
            KeyError: If no index has that name.
        """
        with self._lock:
            if name not in self._weights:
                raise KeyError(f"unknown index {name!r}")
            return self._weights[name]

    def create_collection(self, name: str, members: Iterable[str], replace: bool = False) -> None:
        """Group registered indexes under a collection name.

        Args:
            name: The collection name.
            members: Names of registered indexes.
            replace: Replace a collection already using ``name``.

        Raises:
            KeyError: If a member is not registered.
            ValueError: If ``name`` is taken (without ``replace``) or
                ``members`` is empty.
        """
        members = list(dict.fromkeys(members))
        if not members:
            raise ValueError("a collection needs at least one index")
        with self._lock:
            unknown = [member for member in members if member not in self._targets]
            if unknown:
                raise KeyError(f"unknown index(es) {unknown}")
            if name in self._collections and not replace:
                raise ValueError(f"collection {name!r} already exists")
            self._collections[name] = members

    def delete_collection(self, name: str) -> None:
        """Remove a collection (its indexes stay registered).

        Raises:
            KeyError: If no collection has that name.
        """
        with self._lock:
            if name not in self._collections:
                raise KeyError(f"unknown collection {name!r}")
            del self._collections[name]

    def collections(self) -> dict[str, list[str]]:
        """Return each collection's members (a copy)."""
        with self._lock:
            return {name: list(members) for name, members in self._collections.items()}

    def auto_discover(self, directory: str | Path, weight: float = 1.0) -> list[str]:
        """Register every index found in the subdirectories of ``directory``.

        Each subdirectory holding a Whoosh index is opened and registered
        under the subdirectory's name. Names already registered are skipped,
        and so is an index that fails to open (the error is logged).
        Index directories are trusted input (index files use pickle): only
        point this at directories you control.

        Args:
            directory: The parent directory.
            weight: Default weight of the indexes found.

        Returns:
            The names registered, sorted.

        Raises:
            NotADirectoryError: If ``directory`` is not a directory.
        """
        from whoosh.index import exists_in, open_dir

        root = Path(directory)
        if not root.is_dir():
            raise NotADirectoryError(str(root))
        found: list[str] = []
        for path in sorted(child for child in root.iterdir() if child.is_dir()):
            name = path.name
            with self._lock:
                taken = name in self._targets
            if taken:
                continue
            try:
                if not exists_in(str(path)):
                    continue
                self.register(name, open_dir(str(path)), weight=weight)
            except Exception:
                logger.warning("auto_discover skipped index %r", name, exc_info=True)
                continue
            found.append(name)
        return found

    def search(
        self,
        query: Any,
        limit: int | None = 10,
        *,
        collection: str | None = None,
        indexes: Sequence[str] | None = None,
        weights: Mapping[str, float] | None = None,
        **kwargs: Any,
    ) -> MultiResults:
        """Search a collection, a list of indexes, or every index.

        Args:
            query: Query string or ``whoosh.query.Query``.
            limit: Maximum number of fused hits; None for all.
            collection: Search the members of this collection.
            indexes: Search these indexes (not with ``collection``).
            weights: Weights overriding the registered defaults.
            **kwargs: Passed to
                :meth:`~whoosh_modern.searching.multi.MultiIndexSearcher.search`
                (``fusion``, ``per_index_limit``, ``fields``, ``parallel``,
                ``on_error``).

        Returns:
            The fused results.

        Raises:
            ValueError: If both ``collection`` and ``indexes`` are given, or
                the hub is empty.
            KeyError: If the collection or an index is unknown.
        """
        if collection is not None and indexes is not None:
            raise ValueError("pass collection or indexes, not both")
        with self._lock:
            targets = dict(self._targets)
            merged = dict(self._weights)
            if collection is not None:
                if collection not in self._collections:
                    raise KeyError(f"unknown collection {collection!r}")
                names = list(self._collections[collection])
            else:
                names = list(indexes) if indexes is not None else list(targets)
            for name in names:
                target = targets.get(name)
                if isinstance(target, Index) and name not in self._searchers:
                    self._searchers[name] = ThreadLocalSearchers(target)
            reuse = {name: self._searchers[name] for name in names if name in self._searchers}
            if kwargs.get("parallel") and self._executor is None:
                self._executor = ThreadPoolExecutor(thread_name_prefix="whoosh-hub")
            executor = self._executor
        if not targets:
            raise ValueError("the hub has no index")
        merged.update(weights or {})
        searcher = MultiIndexSearcher(targets, rrf_k=self.rrf_k, searchers=reuse, executor=executor)
        return searcher.search(query, limit, indexes=names, weights=merged, **kwargs)
