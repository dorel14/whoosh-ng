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

``explain=True`` attaches to each hit the
:class:`~whoosh.searching.explain.Explanation` of its score in its own index,
and ``facets=["brand"]`` counts the values of a field over every matching
document of the indexes that have that field.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from whoosh.searching.explain import Explanation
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
        explanation: How the index computed :attr:`raw_score`, when the
            search ran with ``explain=True``; None otherwise.
    """

    index: str
    docnum: int
    score: float
    raw_score: float
    rank: int
    index_rank: int
    fields: dict[str, Any]
    explanation: Explanation | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the hit as plain data.

        Returns:
            A dict with the same keys as the attributes; ``explanation`` is
            present only when the hit has one.
        """
        data: dict[str, Any] = {
            "index": self.index,
            "docnum": self.docnum,
            "score": self.score,
            "raw_score": self.raw_score,
            "rank": self.rank,
            "index_rank": self.index_rank,
            "fields": dict(self.fields),
        }
        if self.explanation is not None:
            data["explanation"] = self.explanation.to_dict()
        return data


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
        facets: Field -> value -> number of matching documents, summed over
            the indexes that have the field (values sorted by count, then
            value). Empty unless the search asked for ``facets``.
    """

    hits: list[MultiHit] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    errors: dict[str, BaseException] = field(default_factory=dict)
    fusion: str = "rrf"
    facets: dict[str, dict[Any, int]] = field(default_factory=dict)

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
            "facets": {
                name: {_json_key(value): count for value, count in values.items()}
                for name, values in self.facets.items()
            },
            "hits": [hit.to_dict() for hit in self.hits],
        }


@dataclass
class _IndexHits:
    """Hits of one index before fusion: ``(docnum, raw score, fields, explanation)``."""

    name: str
    hits: list[tuple[int, float, dict[str, Any], Explanation | None]]
    count: int
    facets: dict[str, dict[Any, int]] = field(default_factory=dict)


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

    def __init__(
        self,
        targets: Mapping[str, Any],
        rrf_k: int = 60,
        *,
        searchers: Mapping[str, Any] | None = None,
        executor: Executor | None = None,
    ) -> None:
        """Create the searcher.

        Args:
            targets: Index name -> Whoosh ``Index`` or ``SearchApplication``.
            rrf_k: The ``k`` constant of Reciprocal Rank Fusion.
            searchers: Index name -> ``ThreadLocalSearchers`` to reuse; an
                index without one opens a searcher per search.
            executor: Thread pool for ``parallel`` searches, kept open; a
                pool is made per search without it.

        Raises:
            ValueError: If ``targets`` is empty or ``rrf_k`` is not positive.
        """
        if not targets:
            raise ValueError("MultiIndexSearcher needs at least one index")
        if rrf_k <= 0:
            raise ValueError(f"rrf_k must be positive, got {rrf_k}")
        self.targets = dict(targets)
        self.rrf_k = rrf_k
        self._searchers = dict(searchers or {})
        self._executor = executor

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
        explain: bool = False,
        facets: Sequence[str] | None = None,
        filter: Any = None,  # noqa: A002 - same name as Searcher.search
        mask: Any = None,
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
            explain: Attach to each hit the explanation of its raw score
                (see :attr:`MultiHit.explanation`). This costs one matcher
                walk per hit returned by each index.
            facets: Fields whose values are counted over every matching
                document (see :attr:`MultiResults.facets`). An index without
                one of these fields is left out of that field's counts.
            filter: Only documents matching it are returned. Either one
                ``Query`` applied to every index, or a mapping of index name
                to the ``Query`` (or other ``Searcher.search`` filter) of that
                index; an index missing from the mapping is not filtered.
            mask: Documents matching it are left out. Same forms as
                ``filter``.

        Returns:
            The fused results.

        Raises:
            ValueError: If ``fusion`` or ``on_error`` is unknown, or a weight
                is negative.
            KeyError: If ``indexes``, ``weights``, ``fields``, ``filter`` or
                ``mask`` name an unknown index.
        """
        if fusion not in FUSION_METHODS:
            raise ValueError(f"fusion must be one of {FUSION_METHODS}, got {fusion!r}")
        if on_error not in ("collect", "raise"):
            raise ValueError(f"on_error must be collect|raise, got {on_error!r}")
        # dict.fromkeys drops repeated names, keeping the first occurrence.
        names = list(dict.fromkeys(indexes)) if indexes is not None else list(self.targets)
        weights = dict(weights or {})
        fields = dict(fields or {})
        filters = _per_index(filter)
        masks = _per_index(mask)
        for name in [*names, *weights, *fields, *_names_of(filter), *_names_of(mask)]:
            if name not in self.targets:
                raise KeyError(f"unknown index {name!r}")
        if any(weight < 0 for weight in weights.values()):
            raise ValueError("weights must not be negative")
        take = per_index_limit if per_index_limit is not None else limit
        facet_names = list(dict.fromkeys(facets or ()))

        def run(name: str) -> _IndexHits:
            return _search_one(
                name,
                self.targets[name],
                query,
                take,
                fields.get(name),
                explain,
                facet_names,
                self._searchers.get(name),
                filters(name),
                masks(name),
            )

        results = MultiResults(fusion=fusion)
        collected: list[_IndexHits] = []
        if parallel and len(names) > 1:
            pool_cm: Any = (
                nullcontext(self._executor)
                if self._executor is not None
                else ThreadPoolExecutor(max_workers=len(names))
            )
            with pool_cm as pool:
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
        results.facets = _merge_facets(facet_names, collected)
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
            raw = [hit[1] for hit in part.hits]
            low, high = (min(raw), max(raw)) if raw else (0.0, 0.0)
            for index_rank, (docnum, raw_score, stored, why) in enumerate(part.hits):
                if fusion == "rrf":
                    score = weight / (self.rrf_k + index_rank + 1)
                elif fusion == "minmax":
                    scaled = 1.0 if high == low else (raw_score - low) / (high - low)
                    score = weight * scaled
                else:
                    score = weight * raw_score
                scored.append(
                    MultiHit(part.name, docnum, score, raw_score, 0, index_rank, stored, why)
                )
        scored.sort(key=lambda hit: (-hit.score, hit.index, hit.index_rank))
        kept = scored if limit is None else scored[:limit]
        for rank, hit in enumerate(kept):
            hit.rank = rank
        return kept


def _search_one(
    name: str,
    target: Any,
    query: Any,
    limit: int | None,
    fields: Sequence[str] | None,
    explain: bool = False,
    facets: Sequence[str] = (),
    searchers: Any = None,
    filter: Any = None,  # noqa: A002 - same name as Searcher.search
    mask: Any = None,
) -> _IndexHits:
    """Search one target and copy its hits.

    Args:
        name: The index name.
        target: A Whoosh ``Index`` or a ``SearchApplication``.
        query: Query string or ``Query``.
        limit: Maximum number of hits; None for all.
        fields: Fields for a query string; None for the default.
        explain: Explain each hit's score.
        facets: Fields to count values of; those missing from the schema
            are skipped.
        searchers: ``ThreadLocalSearchers`` of an ``Index`` target to reuse
            instead of opening a searcher.
        filter: Filter passed to ``search`` for this index, or None.
        mask: Mask passed to ``search`` for this index, or None.

    Returns:
        The index's hits, match count and facet counts.

    Raises:
        TypeError: If the target is neither an ``Index`` nor a ``SearchApplication``.
    """
    if _is_application(target):
        schema = target.index.schema
        q = parse_query(query, schema, fields)
        kwargs = _facet_kwargs(schema, facets) | _filter_kwargs(filter, mask)
        results = target.search(q, limit=limit, **kwargs)
        return _copy_hits(name, results, q, explain, kwargs, limit)
    if hasattr(target, "searcher") and hasattr(target, "schema"):
        q = parse_query(query, target.schema, fields)
        kwargs = _facet_kwargs(target.schema, facets) | _filter_kwargs(filter, mask)
        opened: Any = nullcontext(searchers.get()) if searchers is not None else target.searcher()
        with opened as searcher:
            results = searcher.search(q, limit=limit, **kwargs)
            return _copy_hits(name, results, q, explain, kwargs, limit)
    raise TypeError(f"index {name!r}: expected an Index or a SearchApplication, got {target!r}")


def _per_index(value: Any) -> Any:
    """Return ``name -> filter`` for one filter or a per-index mapping."""
    if isinstance(value, Mapping):
        return value.get
    return lambda _name: value


def _names_of(value: Any) -> list[str]:
    """Return the index names of a per-index mapping, else nothing."""
    return list(value) if isinstance(value, Mapping) else []


def _filter_kwargs(filter: Any, mask: Any) -> dict[str, Any]:  # noqa: A002
    """Return the ``filter``/``mask`` search arguments that are set."""
    kwargs: dict[str, Any] = {}
    if filter is not None:
        kwargs["filter"] = filter
    if mask is not None:
        kwargs["mask"] = mask
    return kwargs


def _is_application(target: Any) -> bool:
    from whoosh_modern.application import SearchApplication

    return isinstance(target, SearchApplication)


def _facet_kwargs(schema: Any, facets: Sequence[str]) -> dict[str, Any]:
    """Build the ``groupedby`` argument counting the facets the schema has."""
    from whoosh import sorting

    present = [name for name in facets if name in schema]
    if not present:
        return {}
    return {
        "groupedby": {name: sorting.FieldFacet(name, maptype=sorting.Count) for name in present}
    }


def _copy_hits(
    name: str,
    results: Any,
    q: Any,
    explain: bool,
    kwargs: Mapping[str, Any],
    limit: int | None = None,
) -> _IndexHits:
    """Copy hits out of a ``Results`` so its searcher can close.

    Args:
        name: The index name.
        results: Whoosh ``Results``.
        q: The parsed query, for explanations.
        explain: Explain each hit's score.
        kwargs: The extra search arguments (``groupedby`` for facets).
        limit: Maximum number of hits to copy; None for all.

    Returns:
        The copied hits, the total match count and the facet counts.
    """
    hits = [
        (
            hit.docnum,
            float(hit.score or 0.0),
            dict(hit.fields()),
            results.searcher.explain(q, hit.docnum) if explain else None,
        )
        # Counting facets collects every match: keep only the top ``limit``.
        for hit in results[:limit]
    ]
    facets = {facet: dict(results.groups(facet)) for facet in kwargs.get("groupedby", {})}
    return _IndexHits(name, hits, len(results), facets)


def _merge_facets(names: Sequence[str], parts: Sequence[_IndexHits]) -> dict[str, dict[Any, int]]:
    """Sum the facet counts of every index, most frequent value first."""
    merged: dict[str, dict[Any, int]] = {}
    for facet in names:
        totals: dict[Any, int] = {}
        for part in parts:
            for value, count in part.facets.get(facet, {}).items():
                totals[value] = totals.get(value, 0) + count
        ordered = sorted(totals.items(), key=lambda item: (-item[1], str(item[0])))
        merged[facet] = dict(ordered)
    return merged


def _json_key(value: Any) -> Any:
    """Return a facet value usable as a JSON object key."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)
