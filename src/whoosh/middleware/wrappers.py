# type: ignore
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from whoosh.index import Index

from whoosh.middleware.chain import MiddlewareChain
from whoosh.middleware.context import MiddlewareContext

logger = logging.getLogger(__name__)

_WriteMode = Literal["add", "update"]


class MiddlewareWriter:
    """Wrapper for IndexWriter that executes middleware hooks.

    This wrapper intercepts add_document, update_document, delete_document,
    and commit calls to run middleware before/after operations.

    A middleware may hold a document back by setting
    ``context.metadata["defer_index"]`` (e.g. batch embedding). Such a
    middleware exposes ``drain_ready()``, returning the documents it has
    released, and optionally ``flush()`` (release everything it holds) and
    ``discard_pending()`` (drop everything it holds). Each released document
    is written with the operation it was submitted with: a deferred
    ``update_document`` stays an update.
    """

    def __init__(self, writer: Any, chain: MiddlewareChain) -> None:
        self._writer = writer
        self._chain = chain
        # id(document) -> (document, "add" | "update") for deferred documents.
        # Holding the document keeps its id from being reused.
        self._deferred: dict[int, tuple[dict, _WriteMode]] = {}

    def add_document(self, **fields) -> None:
        self._index_document("add", "add_document", fields)

    def update_document(self, **fields) -> None:
        self._index_document("update", "update_document", fields)

    def _index_document(self, mode: _WriteMode, operation: str, fields: dict) -> None:
        ctx = MiddlewareContext(operation)
        ctx.document = dict(fields)
        ctx = self._chain.run_before("before_index", ctx)
        try:
            if ctx.metadata.get("defer_index"):
                self._deferred[id(ctx.document)] = (ctx.document, mode)
            else:
                self._write(mode, ctx.document)
            self._write_ready()
            ctx = self._chain.run_after("after_index", ctx)
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def delete_document(self, docnum: int | None = None, term: Any = None, **kwargs) -> None:
        ctx = MiddlewareContext("delete_document")
        ctx.metadata["docnum"] = docnum
        ctx.metadata["term"] = term
        ctx = self._chain.run_before("before_delete", ctx)
        try:
            self._writer.delete_document(docnum, term, **kwargs)
            ctx = self._chain.run_after("after_delete", ctx)
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def delete_by_term(self, fieldname: str, text: Any, **kwargs) -> None:
        """Delete the documents containing a term, running the delete hooks.

        Args:
            fieldname: Name of the field holding the term.
            text: Term value (for example a unique identifier).
            **kwargs: Passed to the wrapped writer's ``delete_by_term``.
        """
        ctx = MiddlewareContext("delete_by_term")
        ctx.metadata["term"] = (fieldname, text)
        ctx = self._chain.run_before("before_delete", ctx)
        try:
            self._writer.delete_by_term(fieldname, text, **kwargs)
            ctx = self._chain.run_after("after_delete", ctx)
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def _write(self, mode: _WriteMode, document: dict) -> None:
        if mode == "update":
            self._writer.update_document(**document)
        else:
            self._writer.add_document(**document)

    def _write_ready(self) -> None:
        for mw in self._chain._middlewares:
            drain = getattr(mw, "drain_ready", None)
            if drain is not None:
                for doc in drain():
                    entry = self._deferred.pop(id(doc), None)
                    mode: _WriteMode
                    if entry is None:
                        logger.warning(
                            "%s released a document this writer did not defer; "
                            "writing it with add_document",
                            mw.__class__.__name__,
                        )
                        mode = "add"
                    else:
                        mode = entry[1]
                    self._write(mode, doc)

    def _flush_pending(self) -> None:
        for mw in self._chain._middlewares:
            flush = getattr(mw, "flush", None)
            if flush is not None:
                flush()
        self._write_ready()

    def _discard_pending(self) -> None:
        for mw in self._chain._middlewares:
            discard = getattr(mw, "discard_pending", None)
            if discard is not None:
                discard()
        self._deferred.clear()

    def commit(self, **kwargs) -> None:
        ctx = MiddlewareContext("commit")
        try:
            self._flush_pending()
            self._writer.commit(**kwargs)
            ctx = self._chain.run_after("on_commit", ctx)
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def cancel(self) -> None:
        self._discard_pending()
        self._writer.cancel()

    def __enter__(self) -> MiddlewareWriter:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        # Write (or drop) documents held by middleware first, then let the
        # inner writer run its own exit: BufferedWriter.__exit__ closes the
        # writer and stops its timer, which a plain commit() would not.
        if exc_type is not None:
            self._discard_pending()
            self._writer.__exit__(exc_type, exc_val, exc_tb)
            return
        ctx = MiddlewareContext("commit")
        try:
            self._flush_pending()
            self._writer.__exit__(None, None, None)
            ctx = self._chain.run_after("on_commit", ctx)
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise


class MiddlewareSearcher:
    """Wrapper for Searcher that executes middleware hooks on search operations.

    The context carries the searcher (``context.searcher``) and the search
    keyword arguments (``context.metadata["search_kwargs"]``). When a
    ``before_search`` hook sets ``context.metadata["_cached"]``, the search is
    skipped and ``context.results`` is returned (after the ``after_search``
    hooks). Closing the wrapper runs the ``on_close`` hooks.

    A ``before_search`` hook may rewrite the search: the wrapper runs it with
    ``context.metadata["search_query"]`` (the query object, initially the
    one passed in) and ``context.metadata["search_kwargs"]``, as left by the
    hooks. A hook that replaces the query should also update
    ``context.query``, its string form.
    """

    def __init__(self, searcher: Any, chain: MiddlewareChain) -> None:
        self._searcher = searcher
        self._chain = chain

    def _run(self, operation: str, query: Any, call, kwargs: dict, **metadata) -> Any:
        ctx = MiddlewareContext(operation)
        ctx.query = "" if query is None else str(query)
        ctx.searcher = self._searcher
        ctx.metadata["search_kwargs"] = dict(kwargs)
        ctx.metadata["search_query"] = query
        ctx.metadata.update(metadata)
        ctx = self._chain.run_before("before_search", ctx)
        try:
            if not ctx.metadata.get("_cached"):
                ctx.results = call(
                    ctx.metadata.get("search_query", query),
                    dict(ctx.metadata.get("search_kwargs") or {}),
                )
            ctx = self._chain.run_after("after_search", ctx)
            return ctx.results
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def search(self, query: Any, **kwargs) -> Any:
        return self._run("search", query, lambda q, kw: self._searcher.search(q, **kw), kwargs)

    def search_page(self, query: Any, pagenum: int, **kwargs) -> Any:
        return self._run(
            "search_page",
            query,
            lambda q, kw: self._searcher.search_page(q, pagenum, **kw),
            kwargs,
            pagenum=pagenum,
        )

    def search_with_collector(self, query: Any, collector: Any) -> Any:
        ctx = MiddlewareContext("search_with_collector")
        ctx.query = str(query)
        ctx.searcher = self._searcher
        ctx.collector = collector
        ctx = self._chain.run_before("before_search", ctx)
        try:
            results = self._searcher.search_with_collector(query, collector)
            ctx.results = results
            ctx = self._chain.run_after("after_search", ctx)
            return ctx.results
        except Exception as exc:
            self._chain.run_on_error(ctx, exc)
            raise

    def find(self, defaultfield: str, querystring: str, **kwargs) -> Any:
        # The default field goes into the key as its own part, never joined
        # with the query string (("a b", "c") and ("a", "b c") must differ).
        return self._run(
            "find",
            querystring,
            lambda q, kw: self._searcher.find(defaultfield, q, **kw),
            kwargs,
            defaultfield=defaultfield,
        )

    def close(self) -> None:
        ctx = MiddlewareContext("close")
        ctx.searcher = self._searcher
        try:
            self._chain.run_after("on_close", ctx)
        finally:
            self._searcher.close()

    def __enter__(self) -> MiddlewareSearcher:
        return self

    def __exit__(self, *args) -> None:
        self.close()


__all__ = ["MiddlewareWriter", "MiddlewareSearcher"]
