"""Admin UI plugin for Whoosh-NG.

Provides a management interface for index exploration and queries.
Consumes only public APIs (no direct access to internal core objects).

Author: dorel14
Version: 3.1.0
"""

from __future__ import annotations

import asyncio
import warnings
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from whoosh import __version_string__
from whoosh.index import Index
from whoosh.searching.thread_local import ThreadLocalSearchers
from whoosh_modern.linguistics.synonyms.manager import SynonymManager

try:
    from fastapi import Depends, FastAPI, HTTPException  # pyright: ignore[reportMissingImports]
    from fastapi.responses import HTMLResponse  # pyright: ignore[reportMissingImports]
    from pydantic import BaseModel, Field  # pyright: ignore[reportMissingImports]

    class QueryRequest(BaseModel):
        """Body of the query playground endpoint.

        Attributes:
            q: Query string.
            field: Optional default field; the first schema field if omitted.
            limit: Maximum number of hits (1-100).
        """

        q: str = Field(default="", max_length=1000)
        field: str | None = None
        limit: int = Field(default=10, ge=1, le=100)

    class SynonymRequest(BaseModel):
        """Body of the synonym write endpoint.

        Attributes:
            word: Target word.
            synonyms: Synonyms to add.
        """

        word: str = Field(min_length=1, max_length=200)
        synonyms: list[str] = Field(default_factory=list, max_length=100)

    def create_admin_app(
        index: Index,
        prefix: str = "/admin",
        *,
        auth: Callable[..., Any] | None = None,
        allow_write: bool = False,
        synonym_manager: SynonymManager | None = None,
        backup_config: Any | None = None,
    ) -> FastAPI:
        """Create the Admin UI FastAPI application.

        Builds and configures a FastAPI application that exposes endpoints for
        browsing the index schema, viewing statistics, exploring documents,
        executing ad-hoc queries, and managing synonyms.

        Args:
            index: An Index instance to manage.
            prefix: API endpoint prefix.
            auth: FastAPI dependency applied to every admin route. It should
                raise ``HTTPException`` (401/403) to reject a request. When
                ``None`` a ``UserWarning`` is emitted: the UI is open.
            allow_write: Enable state-mutating endpoints. When ``False``
                (default) they answer HTTP 403.
            synonym_manager: Shared synonym store for the app lifetime. A new
                empty ``SynonymManager`` is built once if ``None``.
            backup_config: A ``BackupConfig`` (the ``backup:`` block). When
                given, ``POST/GET {prefix}/backups`` and ``POST
                {prefix}/backups/verify`` are added. They answer HTTP 403
                unless ``auth`` is set, and always use the destination and
                key of this config, never a value from the request. There is
                no restore route: restoring closes and reopens the index.

        Returns:
            A configured FastAPI application with admin routes registered.

        Raises:
            ImportError: If the ``fastapi`` package is not installed.
        """
        if auth is None:
            warnings.warn(
                "admin UI exposed without authentication; pass auth=... and bind to 127.0.0.1",
                UserWarning,
                stacklevel=2,
            )
        # One reusable searcher per thread (searchers are not thread-safe),
        # closed when the app shuts down.
        searchers = ThreadLocalSearchers(index)

        @asynccontextmanager
        async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
            try:
                yield
            finally:
                searchers.close()

        app = FastAPI(title="Whoosh-NG Admin", version=__version_string__, lifespan=lifespan)
        app.state.searchers = searchers
        guard: list[Any] = [Depends(auth)] if auth is not None else []
        # One manager per app so POSTed synonyms survive across requests.
        manager = synonym_manager if synonym_manager is not None else SynonymManager()
        app.state.synonym_manager = manager

        @app.get(f"{prefix}/", response_class=HTMLResponse, dependencies=guard)
        async def index_page() -> str:
            """Render the admin landing page.

            Returns:
                HTML string for the admin home page.
            """
            return "<h1>Whoosh-NG Admin</h1>"

        @app.get(f"{prefix}/stats", dependencies=guard)
        # Plain def for routes that read the index: FastAPI runs them in its
        # thread pool, so a slow read does not block the event loop.
        def stats() -> dict[str, Any]:
            """Retrieve high-level index statistics.

            Returns:
                A dictionary containing the document count and a list of
                schema field names.
            """
            return {
                "index_stats": {
                    "doc_count": index.doc_count(),
                    "schema": list(index.schema.names()),
                }
            }

        @app.get(f"{prefix}/explore", dependencies=guard)
        def explore() -> dict[str, Any]:
            """Browse documents in the index.

            Returns:
                A dictionary with up to 100 documents from the index.
            """
            from whoosh.query import Every

            searcher = searchers.get()
            documents = [dict(hit) for hit in searcher.search(Every(), limit=100)]
            return {"documents": documents}

        @app.get(f"{prefix}/schema", dependencies=guard)
        async def schema_explorer() -> dict[str, Any]:
            """Inspect the index schema.

            Returns:
                A dictionary listing each field name and its type.
            """
            return {
                "fields": [
                    {"name": name, "type": str(field)} for name, field in index.schema.items()
                ]
            }

        @app.post(f"{prefix}/query", dependencies=guard)
        def query_playground(request: QueryRequest) -> dict[str, Any]:
            """Execute a query against the index.

            Args:
                request: Validated query parameters (``q``, ``field``, ``limit``).

            Returns:
                A dictionary with matching hits (including docnum, score,
                and field values) and the total hit count.
            """
            from whoosh.qparser import QueryParser

            query_string = request.q
            field = request.field or (
                index.schema.names()[0] if index.schema.names() else "content"
            )
            parser = QueryParser(field, index.schema)
            query = parser.parse(query_string)
            results = searchers.get().search(query, limit=request.limit)
            hits = [
                {"docnum": hit.docnum, "score": hit.score, "fields": dict(hit)} for hit in results
            ]
            return {"hits": hits, "total": len(results)}

        @app.get(f"{prefix}/synonyms", dependencies=guard)
        async def synonym_list() -> dict[str, Any]:
            """List synonyms for a default word.

            Returns:
                A dictionary with the queried word and its synonyms.
            """
            word = "test"
            return {"word": word, "synonyms": manager.get_synonyms(word)}

        @app.post(f"{prefix}/synonyms", dependencies=guard)
        async def synonym_manager_add(request: SynonymRequest) -> dict[str, Any]:
            """Add synonyms for a given word.

            Args:
                request: Validated body with ``word`` and ``synonyms``.

            Returns:
                A dictionary confirming the operation and listing the
                updated synonyms for the word.
            """
            if not allow_write:
                raise HTTPException(status_code=403, detail="Admin writes are disabled")
            word = request.word
            synonyms = request.synonyms
            manager.add_synonyms(word, synonyms)
            return {"status": "ok", "word": word, "synonyms": manager.get_synonyms(word)}

        if backup_config is not None:

            def _backup_destination() -> Any:
                from whoosh_modern.backup.app_state import resolve_destination

                if auth is None:
                    raise HTTPException(status_code=403, detail="Backup routes require auth")
                return resolve_destination(None, backup_config)

            def _backup_key() -> bytes | None:
                from whoosh_modern.backup.app_state import resolve_hmac_key

                return resolve_hmac_key(None, backup_config)

            def _run_backup(call: Callable[[], Any]) -> Any:
                from whoosh_modern.backup import BackupError

                try:
                    return call()
                except BackupError as exc:
                    raise HTTPException(status_code=500, detail=type(exc).__name__) from exc

            @app.post(f"{prefix}/backups", dependencies=guard)
            async def backup_create() -> dict[str, Any]:
                """Back up the index to the configured destination.

                Returns:
                    The new backup id, generation and file count.
                """
                from whoosh_modern.backup import backup_index
                from whoosh_modern.backup.app_state import build_stores

                dest = _backup_destination()
                m = await asyncio.to_thread(
                    _run_backup,
                    lambda: backup_index(
                        index,
                        dest,
                        hmac_key=_backup_key(),
                        lock_timeout=backup_config.lock_timeout,
                        stores=build_stores(backup_config),
                        staging_max_age=backup_config.staging_max_age,
                    ),
                )
                return {"backup_id": m.backup_id, "generation": m.generation, "files": len(m.files)}

            @app.get(f"{prefix}/backups", dependencies=guard)
            async def backup_list() -> dict[str, Any]:
                """List the complete backups of the configured destination.

                Returns:
                    Backup ids with creation time and generation.
                """
                from whoosh_modern.backup import list_backups

                dest = _backup_destination()
                found = await asyncio.to_thread(_run_backup, lambda: list_backups(dest))
                return {
                    "backups": [
                        {
                            "backup_id": m.backup_id,
                            "created_at": m.created_at,
                            "generation": m.generation,
                        }
                        for m in found
                    ]
                }

            @app.post(f"{prefix}/backups/verify", dependencies=guard)
            async def backup_verify() -> dict[str, Any]:
                """Verify the most recent backup (sizes, SHA-256, HMAC).

                Returns:
                    The verified backup id.
                """
                from whoosh_modern.backup import verify_backup

                dest = _backup_destination()
                m = await asyncio.to_thread(
                    _run_backup, lambda: verify_backup(dest, None, hmac_key=_backup_key())
                )
                return {"status": "ok", "backup_id": m.backup_id}

        return app

    __all__ = ["QueryRequest", "SynonymRequest", "create_admin_app"]

except ImportError as exc:
    raise ImportError(
        "Admin plugin requires fastapi. Install with: pip install whoosh-ng[api]"
    ) from exc
