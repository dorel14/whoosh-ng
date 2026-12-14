"""Search several indexes at once and fuse their results.

:class:`MultiIndexSearcher` runs one query on several named indexes, each with
its own schema and analyzers, and merges the hits into one ranked list. BM25
scores of different indexes are not comparable (their idf and average field
lengths differ), so the default fusion, Reciprocal Rank Fusion, only uses each
hit's rank inside its index::

    from whoosh_modern.searching.multi import MultiIndexSearcher

    multi = MultiIndexSearcher({"products": products_ix, "docs": docs_app})
    results = multi.search("iphone", limit=20, weights={"products": 2.0})
    for hit in results:
        print(hit.index, hit.score, hit.fields)

A target is a Whoosh ``Index`` or a
:class:`~whoosh_modern.application.SearchApplication`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from whoosh_modern.searching.parsing import parse_query

__all__ = ["FUSION_METHODS", "MultiHit", "MultiIndexSearcher", "MultiResults"]

#: Accepted values of ``MultiIndexSearcher.search(fusion=...)``.
FUSION_METHODS = ("rrf", "minmax", "raw")


@dataclass
class MultiHit:
    """One fused hit.

    Attributes:
        index: Name of the index the hit comes from.
        docnum: Document number inside that index.
        score: Fused score, used for the global ranking.
        raw_score: Score given by the index's own searcher.
        rank: Position in the fused list, from 0.
        index_rank: Position in its index's results, from 0.
        fields: Stored fields of the document (a copy).
    """

    index: str
    docnum: int
    score: float
    raw_score: float
    rank: int
    index_rank: int
    fields: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Return the hit as plain data.

        Returns:
            A dict with the same keys as the attributes.
        """
        return {
            "index": self.index,
            "docnum": self.docnum,
            "score": self.score,
            "raw_score": self.raw_score,
            "rank": self.rank,
            "index_rank": self.index_rank,
            "fields": dict(self.fields),
        }


@dataclass
class MultiResults:
    """Fused results of a multi-index search.

    Attributes:
        hits: The fused hits, best first.
        counts: Number of matching documents per index (all matches, not only
            the hits returned).
        errors: Exception raised by each index that failed (with
            ``on_error="collect"``).
        fusion: The fusion method used.
    """

    hits: list[MultiHit] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    errors: dict[str, BaseException] = field(default_factory=dict)
    fusion: str = "rrf"

    def __iter__(self) -> Any:
        """Iterate over the hits, best first."""
        return iter(self.hits)

    def __len__(self) -> int:
        """Return the number of hits returned."""
        return len(self.hits)

    def __getitem__(self, item: int) -> MultiHit:
        """Return the hit at position ``item``."""
        return self.hits[item]

    @property
    def total(self) -> int:
        """int: Matching documents over all indexes."""
        return sum(self.counts.values())

    def to_dict(self) -> dict[str, Any]:
        """Return the results as plain data (errors as their messages).

        Returns:
            A JSON-ready dict.
        """
        return {
            "fusion": self.fusion,
            "total": self.total,
            "counts": dict(self.counts),
            "errors": {name: repr(exc) for name, exc in self.errors.items()},
            "hits": [hit.to_dict() for hit in self.hits],
        }


@dataclass
class _IndexHits:
    """Hits of one index before fusion: ``(docnum, raw score, fields)``."""

    name: str
    hits: list[tuple[int, float, dict[str, Any]]]
    count: int


class MultiIndexSearcher:
    """Run one query on several indexes and fuse the results.

    Fusion methods:

    * ``"rrf"`` (default): ``score = weight / (rrf_k + rank)``, rank counted
      from 1 inside each index. Needs no tuning and ignores score scales.
    * ``"minmax"``: each index's scores are scaled to ``[0, 1]`` (all 1.0
      when they are equal), then multiplied by the weight.
    * ``"raw"``: the raw scores multiplied by the weight. Raw scores of
      different indexes are not comparable; use it only for indexes built
      alike.
    """

    def __init__(self, targets: Mapping[str, Any], rrf_k: int = 60) -> None:
        """Create the searcher.

        Args:
            targets: Index name -> Whoosh ``Index`` or ``SearchApplication``.
            rrf_k: The ``k`` constant of Reciprocal Rank Fusion.

        Raises:
            ValueError: If ``targets`` is empty or ``rrf_k`` is not positive.
        """
        if not targets:
            raise ValueError("MultiIndexSearcher needs at least one index")
        if rrf_k <= 0:
            raise ValueError(f"rrf_k must be positive, got {rrf_k}")
        self.targets = dict(targets)
        self.rrf_k = rrf_k

    def search(
        self,
        query: Any,
        limit: int | None = 10,
        *,
        fusion: str = "rrf",
        weights: Mapping[str, float] | None = None,
        per_index_limit: int | None = None,
        fields: Mapping[str, Sequence[str]] | None = None,
        indexes: Sequence[str] | None = None,
        parallel: bool = False,
        on_error: str = "collect",
    ) -> MultiResults:
        """Search the indexes and return the fused results.

        Args:
            query: A query string, parsed for each index against its own
                fields, or a ``whoosh.query.Query`` used as is (an index
                without its fields simply returns no hits for them).
            limit: Maximum number of fused hits; None for all.
            fusion: ``"rrf"``, ``"minmax"`` or ``"raw"``.
            weights: Index name -> weight (default 1.0).
            per_index_limit: Hits taken from each index before fusion;
                default ``limit``.
            fields: Index name -> fields searched by a query string in that
                index (default: its ``TEXT`` fields).
            indexes: Names of the indexes to search; default all.
            parallel: Search the indexes at the same time, one thread each.
            on_error: ``"collect"`` keeps going when an index fails and
                reports the error in :attr:`MultiResults.errors`;
                ``"raise"`` re-raises it.

        Returns:
            The fused results.

        Raises:
            ValueError: If ``fusion`` or ``on_error`` is unknown, or a weight
                is negative.
            KeyError: If ``indexes``, ``weights`` or ``fields`` name an
                unknown index.
        """
        if fusion not in FUSION_METHODS:
            raise ValueError(f"fusion must be one of {FUSION_METHODS}, got {fusion!r}")
        if on_error not in ("collect", "raise"):
            raise ValueError(f"on_error must be collect|raise, got {on_error!r}")
        # dict.fromkeys drops repeated names, keeping the first occurrence.
        names = list(dict.fromkeys(indexes)) if indexes is not None else list(self.targets)
        weights = dict(weights or {})
        fields = dict(fields or {})
        for name in [*names, *weights, *fields]:
            if name not in self.targets:
                raise KeyError(f"unknown index {name!r}")
        if any(weight < 0 for weight in weights.values()):
            raise ValueError("weights must not be negative")
        take = per_index_limit if per_index_limit is not None else limit

        def run(name: str) -> _IndexHits:
            return _search_one(name, self.targets[name], query, take, fields.get(name))

        results = MultiResults(fusion=fusion)
        collected: list[_IndexHits] = []
        if parallel and len(names) > 1:
            with ThreadPoolExecutor(max_workers=len(names)) as pool:
                futures = {name: pool.submit(run, name) for name in names}
                outcomes = [(name, futures[name]) for name in names]
                for name, future in outcomes:
                    try:
                        collected.append(future.result())
                    except Exception as exc:
                        if on_error == "raise":
                            raise
                        results.errors[name] = exc
        else:
            for name in names:
                try:
                    collected.append(run(name))
                except Exception as exc:
                    if on_error == "raise":
                        raise
                    results.errors[name] = exc

        for part in collected:
            results.counts[part.name] = part.count
        results.hits = self._fuse(collected, fusion, weights, limit)
        return results

    def _fuse(
        self,
        parts: list[_IndexHits],
        fusion: str,
        weights: Mapping[str, float],
        limit: int | None,
    ) -> list[MultiHit]:
        """Score, sort and cut the hits of every index.

        Args:
            parts: Hits per index, in index rank order.
            fusion: The fusion method.
            weights: Index name -> weight.
            limit: Maximum number of hits; None for all.

        Returns:
            The fused hits, best first. Ties are broken by index name, then
            index rank, so the order is stable.
        """
        scored: list[MultiHit] = []
        for part in parts:
            weight = float(weights.get(part.name, 1.0))
            raw = [score for _, score, _ in part.hits]
            low, high = (min(raw), max(raw)) if raw else (0.0, 0.0)
            for index_rank, (docnum, raw_score, stored) in enumerate(part.hits):
                if fusion == "rrf":
                    score = weight / (self.rrf_k + index_rank + 1)
                elif fusion == "minmax":
                    scaled = 1.0 if high == low else (raw_score - low) / (high - low)
                    score = weight * scaled
                else:
                    score = weight * raw_score
                scored.append(MultiHit(part.name, docnum, score, raw_score, 0, index_rank, stored))
        scored.sort(key=lambda hit: (-hit.score, hit.index, hit.index_rank))
        kept = scored if limit is None else scored[:limit]
        for rank, hit in enumerate(kept):
            hit.rank = rank
        return kept


def _search_one(
    name: str, target: Any, query: Any, limit: int | None, fields: Sequence[str] | None
) -> _IndexHits:
    """Search one target and copy its hits.

    Args:
        name: The index name.
        target: A Whoosh ``Index`` or a ``SearchApplication``.
        query: Query string or ``Query``.
        limit: Maximum number of hits; None for all.
        fields: Fields for a query string; None for the default.

    Returns:
        The index's hits and match count.

    Raises:
        TypeError: If the target is neither an ``Index`` nor a ``SearchApplication``.
    """
    if _is_application(target):
        q = parse_query(query, target.index.schema, fields) if fields else query
        results = target.search(q, limit=limit)
        return _copy_hits(name, results)
    if hasattr(target, "searcher") and hasattr(target, "schema"):
        with target.searcher() as searcher:
            results = searcher.search(parse_query(query, target.schema, fields), limit=limit)
            return _copy_hits(name, results)
    raise TypeError(f"index {name!r}: expected an Index or a SearchApplication, got {target!r}")


def _is_application(target: Any) -> bool:
    from whoosh_modern.application import SearchApplication

    return isinstance(target, SearchApplication)


def _copy_hits(name: str, results: Any) -> _IndexHits:
    """Copy hits out of a ``Results`` so its searcher can close.

    Args:
        name: The index name.
        results: Whoosh ``Results``.

    Returns:
        The copied hits and the total match count.
    """
    hits = [(hit.docnum, float(hit.score or 0.0), dict(hit.fields())) for hit in results]
    return _IndexHits(name, hits, len(results))
