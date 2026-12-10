"""Search middleware that expands queries on demand.

:class:`QueryExpansionMiddleware` plugs a :class:`QueryExpander` into a
middleware chain. A wrapped searcher then accepts ``expand=True``:

    >>> from whoosh.middleware.integration import apply_middleware_to_searcher
    >>> from whoosh_modern.query_expansion import QueryExpansionMiddleware
    >>> from whoosh_modern.query_expansion import QueryExpansionPresets
    >>> expander = QueryExpansionPresets.fast("body")
    >>> searcher = apply_middleware_to_searcher(  # doctest: +SKIP
    ...     ix.searcher(), [QueryExpansionMiddleware(expander)]
    ... )
    >>> results = searcher.search(query, expand=True)  # doctest: +SKIP
    >>> results.expansion.added  # doctest: +SKIP

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING

from whoosh.middleware.base import Middleware
from whoosh.query import Query

if TYPE_CHECKING:
    from whoosh.middleware.context import MiddlewareContext

    from .query_builder import QueryExpander

__all__ = ["QueryExpansionMiddleware"]


logger = logging.getLogger(__name__)


class QueryExpansionMiddleware(Middleware):
    """Expand search queries with a :class:`QueryExpander`.

    The middleware removes the ``expand`` keyword (or ``kwarg``) from the
    search arguments, so the searcher never sees it. When it is true, the
    query object is replaced by its expansion. The
    :class:`ExpansionExplanation` is kept in
    ``context.metadata["expansion"]`` and set as ``results.expansion``.

    Only query objects are expanded: ``find()`` query strings and
    ``search_with_collector`` calls pass through unchanged.

    Put it before a cache middleware so the cache keys on the expanded
    query.

    Args:
        expander: The query expander to apply.
        default: Expand when the call does not pass ``expand``.
        kwarg: Name of the search keyword that turns expansion on or off.
    """

    def __init__(
        self, expander: QueryExpander, *, default: bool = False, kwarg: str = "expand"
    ) -> None:
        self.expander = expander
        self.default = default
        self.kwarg = kwarg

    def before_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Replace the query by its expansion when expansion is on.

        Args:
            context: The search context.

        Returns:
            The context, with ``search_query`` and ``query`` updated when
            terms were added.

        Raises:
            TypeError: If the expansion keyword argument is not a bool.
        """
        kwargs = context.metadata.get("search_kwargs")
        if kwargs is None:
            logger.debug("QueryExpansionMiddleware: no search_kwargs in context, skipping")
            return context
        enabled = kwargs.pop(self.kwarg, self.default)
        if not isinstance(enabled, bool):
            raise TypeError(f"{self.kwarg} must be a bool, got {type(enabled).__name__}")
        query = context.metadata.get("search_query")
        if not enabled or context.searcher is None or not isinstance(query, Query):
            return context
        expanded, explanation = self.expander.expand_query(query, context.searcher)
        context.metadata["expansion"] = explanation
        if expanded is not query:
            context.metadata["search_query"] = expanded
            context.query = str(expanded)
        return context

    def after_search(self, context: MiddlewareContext) -> MiddlewareContext:
        """Attach the expansion explanation to the results.

        Args:
            context: The search context.

        Returns:
            The context.
        """
        explanation = context.metadata.get("expansion")
        if explanation is not None and context.results is not None:
            # A results type without a writable attribute: metadata still has it.
            with contextlib.suppress(AttributeError):
                context.results.expansion = explanation
        return context
