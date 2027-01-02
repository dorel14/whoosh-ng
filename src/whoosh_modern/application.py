"""SearchApplication: unified entry point for Whoosh-NG.

Orchestrates DataSource -> SchemaDiscovery -> Index -> search/autocomplete/synonyms/plugins.

Author: dorel14
Version: 3.3.0
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from typing import Any, Literal

from whoosh.index import Index
from whoosh.plugins.storage_base import SyncStorageProvider
from whoosh_modern.data_sources import DataSource
from whoosh_modern.linguistics.detection.protocol import LanguageDetector
from whoosh_modern.linguistics.dictionary_stem_override import DictionaryStemOverride
from whoosh_modern.linguistics.synonyms.manager import SynonymManager
from whoosh_modern.linguistics.wiktionary_indexer import WiktionaryIndexer
from whoosh_modern.middleware.storage import FileStorageProvider
from whoosh_modern.searching.fuzzy import FuzzyOptions, fuzzy_query
from whoosh_modern.views import SearchView

logger = logging.getLogger(__name__)

#: Number of stored vectors added to the vector provider per call.
_VECTOR_LOAD_BATCH = 1000


def _pop_offset(kwargs: dict[str, Any]) -> int:
    """Pop ``offset`` from hybrid search options and widen ``limit`` to cover it.

    Raises:
        ValueError: If ``offset`` is negative.
    """
    offset = kwargs.pop("offset", 0) or 0
    if offset < 0:
        raise ValueError("offset must not be negative")
    if offset:
        kwargs["limit"] = kwargs.get("limit", 10) + offset
    return offset


class SearchApplication:
    """Unified search application entry point.

    Example::

        from whoosh_modern import SearchApplication, SQLSource
        from whoosh_modern.storage import FileStorage

        app = SearchApplication(
            source=SQLSource(query="SELECT * FROM products", connection=engine),
            storage=FileStorage("indexdir"),
        )
        app.build()
        results = app.index.search("laptop")

    Attributes:
        _source: Optional DataSource providing documents.
        _storage: Optional storage provider for index files.
        _index: The built Whoosh Index (None until ``build`` is called).
        _schema: The Whoosh Schema discovered from the data source.
        _wiktionary_indexer: Optional WiktionaryIndexer for synonym enrichment.
        _synonym_manager: Optional SynonymManager populated from the Wiktionary index.
        _language_detector: Optional language detector for multilingual indexing.
        _dictionary_stem_overrides: Optional dictionary stem overrides.
    """

    def __init__(
        self,
        source: DataSource | None = None,
        storage: SyncStorageProvider | None = None,
        wiktionary_indexer: WiktionaryIndexer | None = None,
        language_detector: LanguageDetector | None = None,
        dictionary_stem_overrides: dict[str, str] | None = None,
        embedding_provider: Any | None = None,
        embedding_fields: list[dict[str, str]] | None = None,
        config: Any | None = None,
        searcher: Any | None = None,
        fields: dict[str, Any] | None = None,
        on_schema_change: str = "error",
        vector_provider: Any | None = None,
        vector_store: Any | None = None,
        enrichment_index_id: str = "default",
        vector_refresh_interval: float | None = None,
        plugin_manager: Any | None = None,
        reranker: Any | None = None,
        rerank_field: str | None = None,
    ) -> None:
        """Initialize the SearchApplication.

        Args:
            source: Optional DataSource providing documents for indexing.
            storage: Optional storage provider for index files.
            wiktionary_indexer: Optional WiktionaryIndexer whose synonyms
                will be loaded into the synonym expansion middleware.
            language_detector: Optional language detector used when
                ``language="auto"`` is set on fields. When provided, the
                detector is called on each document to resolve the language
                and inject a ``_language`` stored field.
            dictionary_stem_overrides: Optional mapping of word -> stemmed form
                to override the default Snowball stemmer.
            embedding_provider: Optional embedding provider used to enrich
                documents with dense vectors before indexing.
            embedding_fields: Optional sequence of ``{"source_field": ..., "target_field": ...}``
                mappings for multi-field embedding. When provided, the
                ``source_field`` / ``target_field`` defaults from the
                embedding configuration are ignored.
            config: Optional :class:`whoosh_modern.config.models.WhooshNGConfig`
                instance used to resolve embedding defaults (``source_field``,
                ``target_field``, ``embedding_fields``) when they are not
                explicitly provided as constructor arguments.
            searcher: Optional searcher configuration. Can be a
                :class:`whoosh_modern.config.models.SearcherConfig` instance,
                or a ``dict`` that will be converted to ``SearcherConfig``.
                When provided, ``search()`` uses the configured weighting
                model instead of the default.
            fields: Optional field type overrides (field types or aliases such as
                ``"text"``/``"numeric"``) that win over schema inference.
            on_schema_change: What to do when an existing index was built with a
                different schema: ``"error"`` (default, raises
                :class:`SchemaMismatchError`), ``"rebuild"``, ``"warn"`` or ``"ignore"``.
            vector_provider: Optional :class:`whoosh.vector.base.VectorProvider`.
                :meth:`build` fills it with the stored embedding vectors of the
                index (documents need a stored id field), and
                :meth:`hybrid_search` fuses it with the text search.
            vector_store: Optional ``SqliteVectorStore`` (EPIC 24). Its vectors
                reach ``vector_provider`` through :meth:`refresh_vectors`, and its
                database joins :meth:`backup` / :meth:`restore`.
            enrichment_index_id: Index id of this application in the outbox.
            vector_refresh_interval: Seconds between automatic
                :meth:`refresh_vectors` calls (default ``None``: off).
            plugin_manager: Optional :class:`whoosh.plugins.manager.PluginManager`
                holding the components of this application (vector and
                embedding providers, middlewares) under the name ``"default"``.
            reranker: Optional :class:`whoosh_modern.reranking.BaseReranker`
                applied by :meth:`hybrid_search` after fusion (``rerank=False``
                turns it off for one call).
            rerank_field: Stored field holding the text given to the reranker.
                Defaults to ``config.reranking.field``, then ``"content"``.
        """
        self._source = source
        self._fields = fields
        self._on_schema_change = on_schema_change
        self._storage = storage
        self._index: Index | None = None
        self._schema: Any = None
        self._wiktionary_indexer = wiktionary_indexer
        self._synonym_manager: SynonymManager | None = None
        self._language_detector = language_detector
        self._dictionary_stem_overrides = DictionaryStemOverride(dictionary_stem_overrides)
        self._embedding_provider = embedding_provider
        self._embedding_fields = embedding_fields
        self._vector_provider = vector_provider
        self._vector_store = vector_store
        self._enrichment_index_id = enrichment_index_id
        self._vector_refresh_interval = vector_refresh_interval
        self._vector_seq = 0  # watermark of this instance
        self._refreshed_ids: set[str] = set()
        self._refresh_lock = threading.Lock()
        self._refresh_stop = threading.Event()
        self._refresh_thread: threading.Thread | None = None
        self._reranker = reranker
        self._rerank_field = rerank_field
        # Ids loaded into the vector provider by the last build(), removed on rebuild.
        self._loaded_vector_ids: list[str] = []
        self._plugin_manager = plugin_manager
        self._config = config
        self._searcher = self._resolve_searcher_config(searcher)
        # Searcher kept open so returned Results stay usable; refreshed when
        # the index changes, closed by close().
        # One searcher per thread: a searcher is not safe to share between
        # threads (posting reads seek a shared file position).
        self._open_searchers: dict[int, Any] = {}
        self._searcher_lock = threading.Lock()
        # Serialises build(): two concurrent builds would write the same index
        # and reload the vector provider at the same time.
        self._build_lock = threading.Lock()
        self._facet_manager: tuple[Any, Any] | None = None
        self._expansion: Any = None

    def close(self) -> None:
        """Release resources owned by the application.

        Closes the searcher kept open for :meth:`search` and the embedding
        provider. Results returned by :meth:`search` cannot be read after this.
        """
        self._refresh_stop.set()
        thread = self._refresh_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        with self._searcher_lock:
            searchers, self._open_searchers = list(self._open_searchers.values()), {}
        for searcher in searchers:
            searcher.close()
        provider = self._embedding_provider
        close = getattr(provider, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> SearchApplication:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _index_location(self) -> tuple[str, str]:
        """Return ``(directory, index name)`` of the file-based index.

        Raises:
            RuntimeError: If the index is not built, or is not file-based.
        """
        from whoosh.filedb.filestore import FileStorage

        if self._index is None:
            raise RuntimeError("Call build() before backing up or restoring the index")
        storage = getattr(self._index, "storage", None)
        if not isinstance(storage, FileStorage):
            raise RuntimeError("Only file-based indexes can be backed up or restored")
        return str(storage.folder), str(getattr(self._index, "indexname", "MAIN"))

    def backup(
        self,
        destination: Any | None = None,
        *,
        stores: Sequence[Any] | None = None,
        hmac_key: bytes | str | None = None,
    ) -> Any:
        """Back up the index and the application state in one backup.

        The index is snapshotted first, then the state stores of the
        ``backup:`` block (checkpoints, datasets, sync jobs, EPIC 24's
        ``enrichment.sqlite``...) and ``stores``, plus the configuration without
        secrets. The embedding cache is archived only if
        ``backup.include_embedding_cache`` is set.

        Args:
            destination: A ``BackupDestination`` or a directory; defaults to
                ``backup.destination``.
            stores: Extra :class:`whoosh_modern.backup.StateStore` objects.
            hmac_key: Signing key; defaults to the ``backup.hmac_key`` reference.

        Returns:
            The :class:`whoosh_modern.backup.BackupManifest`.

        Raises:
            RuntimeError: If the index is not built or not file-based.
            whoosh_modern.backup.BackupError: On any backup failure.
        """
        from whoosh_modern.backup.app_state import (
            build_stores,
            config_document,
            resolve_destination,
            resolve_hmac_key,
        )
        from whoosh_modern.backup.snapshot import backup_index

        folder, name = self._index_location()
        cfg = getattr(self._config, "backup", None)
        return backup_index(
            folder,
            resolve_destination(destination, cfg),
            indexname=name,
            hmac_key=resolve_hmac_key(hmac_key, cfg),
            lock_timeout=getattr(cfg, "lock_timeout", 30.0),
            stores=build_stores(cfg, self._with_enrichment_store(stores)),
            config=config_document(self._config),
            staging_max_age=getattr(cfg, "staging_max_age", 3600.0),
        )

    def restore(
        self,
        backup_id: str | None = None,
        destination: Any | None = None,
        *,
        stores: Sequence[Any] | None = None,
        hmac_key: bytes | str | None = None,
        verify: bool = True,
    ) -> Any:
        """Restore a backup of the index and the application state.

        Closes the open searchers first (on Windows, open files block the
        swap), restores into a temporary directory, verifies it and swaps it
        in, then reopens the index and reloads the vector provider. If the
        restore fails the previous index is reopened untouched.

        Args:
            backup_id: Backup to restore; the latest if ``None``.
            destination: A ``BackupDestination`` or a directory; defaults to
                ``backup.destination``.
            stores: Extra state stores to restore.
            hmac_key: Signing key; defaults to the ``backup.hmac_key`` reference.
            verify: Check every file against the manifest (default).

        Returns:
            The restored :class:`whoosh_modern.backup.BackupManifest`.

        Raises:
            RuntimeError: If the index is not built or not file-based.
            whoosh_modern.backup.BackupError: If the restore is refused.
        """
        from whoosh.index import open_dir
        from whoosh_modern.backup.app_state import (
            build_stores,
            resolve_destination,
            resolve_hmac_key,
        )
        from whoosh_modern.backup.restore import restore_index

        folder, name = self._index_location()
        cfg = getattr(self._config, "backup", None)
        dest = resolve_destination(destination, cfg)
        key = resolve_hmac_key(hmac_key, cfg)
        state = build_stores(cfg, self._with_enrichment_store(stores))
        with self._build_lock:
            with self._searcher_lock:
                stale, self._open_searchers = list(self._open_searchers.values()), {}
            for searcher in stale:
                searcher.close()

            def reopen() -> None:
                index = open_dir(folder, indexname=name)
                with self._searcher_lock:
                    self._index = index
                    self._facet_manager = None
                self._schema = index.schema
                self._fill_vector_provider(index)
                self.refresh_vectors(force=True)

            try:
                manifest = restore_index(
                    dest, backup_id, folder, hmac_key=key, verify=verify, stores=state
                )
            except BaseException:
                # Reopen the index left in place, but never let a reopen
                # failure (index absent after a failed rollback) hide the
                # restore error that names the recovery path.
                try:
                    reopen()
                except Exception:
                    logger.warning("Cannot reopen index after failed restore", exc_info=True)
                raise
            reopen()
        return manifest

    def _resolve_searcher_config(self, searcher: Any | None) -> Any | None:
        """Resolve the searcher configuration.

        Args:
            searcher: Raw searcher config from constructor or config object.

        Returns:
            A ``SearcherConfig`` instance, or ``None``.
        """
        if searcher is None and self._config is not None:
            return self._config.search.searcher
        if isinstance(searcher, dict):
            from whoosh_modern.config.models import SearcherConfig

            return SearcherConfig(**searcher)
        return searcher

    @property
    def index(self) -> Index:
        """Return the built index.

        Returns:
            The Whoosh Index object.

        Raises:
            RuntimeError: If ``build()`` has not been called yet.
        """
        if self._index is None:
            raise RuntimeError("Call build() before accessing the index")
        return self._index

    @property
    def vector_provider(self) -> Any | None:
        """Return the vector provider used by :meth:`hybrid_search`, if any."""
        return self._vector_provider

    @property
    def reranker(self) -> Any | None:
        """The reranker applied by :meth:`hybrid_search`, or ``None``."""
        return self._reranker

    @property
    def plugin_manager(self) -> Any | None:
        """Return the plugin manager holding the application components, if any."""
        return self._plugin_manager

    @property
    def language_detector(self) -> LanguageDetector | None:
        """Return the optional language detector.

        Returns:
            The ``LanguageDetector`` instance, or ``None`` if not provided.
        """
        return self._language_detector

    @property
    def synonym_manager(self) -> SynonymManager:
        """Return the synonym manager populated from the Wiktionary index.

        If a ``wiktionary_indexer`` was provided at construction time, the
        manager is populated lazily on first access, even if ``build()``
        has not been called yet.

        Returns:
            The SynonymManager instance. If no Wiktionary indexer was
            provided, an empty manager is returned.
        """
        if self._synonym_manager is None:
            self._synonym_manager = SynonymManager()
            if self._wiktionary_indexer is not None:
                self._synonym_manager.import_wiktionary_index(self._wiktionary_indexer._index_dir)  # pyright: ignore[reportPrivateUsage]
        return self._synonym_manager

    def _detect_language(self, document: dict[str, Any]) -> str | None:
        """Detect the language of a document using the configured detector.

        Args:
            document: The document dict from the data source.

        Returns:
            An ISO 639-1 language code, or ``None`` if detection fails.
        """
        if self._language_detector is None:
            return None
        texts: list[str] = []
        for value in document.values():
            if isinstance(value, str):
                texts.append(value)
            elif isinstance(value, list):
                texts.extend(str(v) for v in value if isinstance(v, str))
        joined = " ".join(texts).strip()
        if not joined:
            return None
        return self._language_detector.detect(joined)

    def build(self) -> SearchApplication:
        """Build the index from the data source.

        Returns:
            self for chaining.

        Raises:
            ValueError: If no data source was provided.
        """
        with self._build_lock:
            return self._build()

    def _build(self) -> SearchApplication:
        """Build the index; the caller holds ``_build_lock``.

        Returns:
            self for chaining.

        Raises:
            ValueError: If no data source was provided.
        """
        if self._source is None:
            raise ValueError("A source is required to build the index")

        index_path = self._resolve_index_path()

        view = SearchView(
            name="search_application",
            source=self._source,
            fields=self._field_overrides(),
            on_schema_change=self._on_schema_change,
        )
        if self._embedding_provider is not None:
            from whoosh_modern.middleware.embedding import EmbeddingMiddleware

            embedding_config = getattr(self._config, "embedding", None)
            source_field = getattr(embedding_config, "source_field", "content")
            target_field = getattr(embedding_config, "target_field", "embedding")
            embedding_fields = self._embedding_fields or getattr(
                embedding_config, "embedding_fields", None
            )
            view.middleware = [
                *getattr(view, "middleware", []),
                EmbeddingMiddleware(
                    embedding_provider=self._embedding_provider,
                    source_field=source_field,
                    target_field=target_field,
                    embedding_fields=embedding_fields,
                    # Use default batch_size (32) for batch embedding optimization
                ),
            ]
        with self._searcher_lock:
            stale, self._open_searchers = list(self._open_searchers.values()), {}
        for searcher in stale:
            searcher.close()
        index = view.build(index_path)
        self._view = view
        self._adopt(index)
        return self

    def open(self) -> SearchApplication:
        """Open the index already built in ``storage``, without reading the source.

        Searches an index built earlier, by this application or another
        process: search, facets, explain, hybrid search and reranking work as
        after :meth:`build`, and the vector provider is filled from the
        stored vectors. No source is needed. Index files use pickle: open
        only directories you control.

        Returns:
            self for chaining.

        Raises:
            ValueError: If ``storage`` is not a :class:`FileStorageProvider`.
            FileNotFoundError: If the storage holds no index.
        """
        from whoosh.index import exists_in, open_dir

        if not isinstance(self._storage, FileStorageProvider):
            raise ValueError("open() needs a FileStorageProvider storage")
        path = self._storage.root
        with self._build_lock:
            if not exists_in(path):
                raise FileNotFoundError(f"no index in {path}")
            # Open first: if it fails, the current index and searchers stay usable.
            index = open_dir(path)
            with self._searcher_lock:
                stale, self._open_searchers = list(self._open_searchers.values()), {}
            for searcher in stale:
                searcher.close()
            self._adopt(index)
        return self

    def _adopt(self, index: Index) -> None:
        """Make ``index`` the application's index; the caller holds ``_build_lock``."""
        with self._searcher_lock:
            self._index = index
            self._facet_manager = None
        # The index schema, with the field overrides: queries must be parsed
        # with the analyzers the documents were indexed with.
        self._schema = index.schema
        self._fill_vector_provider(index)
        self.refresh_vectors(force=True)
        self._start_periodic_refresh()
        if self._config is not None:
            from whoosh_modern.config.engines.query_expansion import QueryExpansionEngine

            self._expansion = QueryExpansionEngine(self._config).build(index.schema)

    def _id_field(self) -> str:
        """Return the stored field that identifies a document.

        The configured ``id_field``, else the one of the source given in code,
        else ``id``; an index without an ``id`` field (opened without its
        source) falls back to its only unique stored field.
        """
        data_source = getattr(self._config, "data_source", None)
        declared = getattr(data_source, "id_field", None) or getattr(self._source, "id_field", None)
        if isinstance(declared, str) and declared:
            return declared
        schema = self._index.schema if self._index is not None else None
        if schema is not None and "id" not in schema:
            unique = [n for n, field in schema.items() if field.unique and field.stored]
            if len(unique) == 1:
                return unique[0]
        return "id"

    def _vector_field(self) -> str:
        """Return the field holding the document embedding."""
        embedding = getattr(self._config, "embedding", None)
        return getattr(embedding, "target_field", None) or "embedding"

    def _with_enrichment_store(self, stores: Sequence[Any] | None) -> list[Any]:
        """Add the enrichment database to the state stores unless already declared."""
        out = list(stores or ())
        path = getattr(self._vector_store, "path", None)
        if path is None or any(getattr(s, "path", None) == path for s in out):
            return out
        from whoosh_modern.enrichment.backup import enrichment_state_store

        return [
            *out,
            enrichment_state_store(
                path, index_id=self._enrichment_index_id, id_field=self._id_field()
            ),
        ]

    def refresh_vectors(self, force: bool = False) -> int:
        """Apply the vector store changes since this instance's watermark.

        Change events add or replace a vector in the vector provider, delete
        events (tombstones) remove it. Each instance keeps its own watermark
        (the store ``seq``), so several applications can read one store.

        Args:
            force: Drop every vector this method loaded and replay the store
                from the start.

        Returns:
            The number of events applied (0 without a vector store or provider).
        """
        provider, store = self._vector_provider, self._vector_store
        if provider is None or store is None:
            return 0
        with self._refresh_lock:
            if force:
                if self._refreshed_ids and hasattr(provider, "remove"):
                    provider.remove(sorted(self._refreshed_ids))
                self._refreshed_ids = set()
                self._vector_seq = 0
            # The watermark only moves past events the provider has applied, so
            # a provider error leaves them to be replayed by the next call.
            applied, batch, last = 0, [], self._vector_seq

            def flush(upto: int) -> None:
                nonlocal batch
                if batch:
                    provider.add(batch)
                    self._refreshed_ids.update(doc_id for doc_id, _ in batch)
                    batch = []
                self._vector_seq = upto

            for rec in store.iter_changes(self._vector_seq):
                prev, last = last, rec.seq
                if rec.index_id != self._enrichment_index_id or rec.kind != "dense":
                    continue
                applied += 1
                if rec.vector is None:
                    flush(prev)  # the delete itself is not applied yet
                    provider.remove([rec.doc_id])
                    self._refreshed_ids.discard(rec.doc_id)
                    self._vector_seq = last
                    continue
                if rec.doc_id in self._refreshed_ids:
                    provider.remove([rec.doc_id])
                    self._refreshed_ids.discard(rec.doc_id)
                batch.append((rec.doc_id, rec.vector))
                if len(batch) >= _VECTOR_LOAD_BATCH:
                    flush(last)
            flush(last)
        return applied

    def _start_periodic_refresh(self) -> None:
        """Start the refresh daemon thread once, when an interval is configured."""
        interval = self._vector_refresh_interval
        if not interval or self._vector_store is None or self._refresh_thread is not None:
            return
        self._refresh_stop.clear()

        def loop() -> None:
            while not self._refresh_stop.wait(interval):
                try:
                    self.refresh_vectors()
                except Exception:
                    logger.exception("periodic vector refresh failed")

        self._refresh_thread = threading.Thread(target=loop, name="vector-refresh", daemon=True)
        self._refresh_thread.start()

    def _fill_vector_provider(self, index: Index) -> None:
        """Load the stored embedding vectors of ``index`` into the vector provider.

        Documents without a stored id or vector are skipped. Vectors loaded
        by a previous ``build()`` are removed first, so a rebuild neither
        duplicates vectors nor keeps those of deleted documents. Vectors are
        added in batches, without holding every stored document in memory.
        """
        provider = self._vector_provider
        if provider is None:
            return
        if self._loaded_vector_ids and hasattr(provider, "remove"):
            provider.remove(self._loaded_vector_ids)
        self._loaded_vector_ids = []
        id_field, vector_field = self._id_field(), self._vector_field()
        batch: list[tuple[str, Any]] = []
        with index.searcher() as searcher:
            for stored in searcher.all_stored_fields():
                if stored.get(id_field) is None or stored.get(vector_field) is None:
                    continue
                doc_id = str(stored[id_field])
                batch.append((doc_id, stored[vector_field]))
                self._loaded_vector_ids.append(doc_id)
                if len(batch) >= _VECTOR_LOAD_BATCH:
                    provider.add(batch)
                    batch = []
        if batch:
            provider.add(batch)

    def hybrid_search(
        self,
        query: Any,
        *,
        query_vector: Sequence[float] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Search the text index and the vector provider, and fuse both rankings.

        Args:
            query: Query string or Query object, as for :meth:`search`.
            query_vector: Vector of the query. Defaults to the embedding of the
                query string when an embedding provider is set.
            **kwargs: Passed on to
                :meth:`whoosh_modern.searching.hybrid.HybridSearcher.search`
                (``limit``, ``alpha``, ``method``, ...). ``offset=n`` skips the
                ``n`` best fused results (paging; ranks stay global). ``expand=True`` expands
                the text query when a ``query_expansion`` block is configured.
                ``fuzzy`` applies to the text side, as for :meth:`search`.
                ``timelimit=seconds`` gives the search a time budget: the text
                search stops with ``whoosh.searching.TimeLimit`` once it is spent.
                With a reranker, ``rerank=False`` skips it for this call,
                ``rerank_top_n`` and ``rerank_min_score`` override the
                ``reranking`` block defaults.

        Returns:
            The list of ``HybridResult``.

        Raises:
            RuntimeError: If ``build()`` has not been called, or no vector
                provider is configured.
            ValueError: If ``rerank=True`` and no reranker is set.
        """
        offset = _pop_offset(kwargs)
        hybrid, query, query_vector, kwargs = self._prepare_hybrid(query, query_vector, kwargs)
        return hybrid.search(query, query_vector=query_vector, **kwargs)[offset:]

    def hybrid_search_explained(
        self,
        query: Any,
        *,
        query_vector: Sequence[float] | None = None,
        **kwargs: Any,
    ) -> list[tuple[Any, Any]]:
        """Run :meth:`hybrid_search` and explain every result, in one search pass.

        Args:
            query: Query string or Query object.
            query_vector: Vector of the query, as for :meth:`hybrid_search`.
            **kwargs: As for :meth:`hybrid_search`.

        Returns:
            ``(HybridResult, SearchExplanation)`` pairs, best first.

        Raises:
            RuntimeError: If ``build()`` has not been called, or no vector
                provider is configured.
        """
        offset = _pop_offset(kwargs)
        hybrid, query, query_vector, kwargs = self._prepare_hybrid(query, query_vector, kwargs)
        return hybrid.search_explained(query, query_vector=query_vector, **kwargs)[offset:]

    def vector_search(
        self,
        query: str | None = None,
        *,
        query_vector: Sequence[float] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[Any]:
        """Search the vector provider only, without the text index.

        The ranking is the provider's own: nothing is rescored here.
        Documents the provider returns but the index no longer holds are
        skipped, so a page may be shorter than ``limit``.

        Args:
            query: Text embedded with the embedding provider when
                ``query_vector`` is not given.
            query_vector: Vector of the query.
            limit: Maximum number of results.
            offset: Number of top results skipped (for paging).

        Returns:
            The :class:`~whoosh_modern.searching.hybrid.VectorResult` list,
            best first.

        Raises:
            RuntimeError: If no index is open or no vector provider is set.
            ValueError: If there is neither a vector nor a way to embed
                ``query``, or ``limit``/``offset`` is out of range.
        """
        from whoosh_modern.searching.hybrid import VectorResult

        if self._index is None:
            raise RuntimeError("Call build() or open() before searching")
        if self._vector_provider is None:
            raise RuntimeError("vector_search() needs a vector provider")
        if limit < 1 or offset < 0:
            raise ValueError("limit must be at least 1 and offset not negative")
        if query_vector is None:
            if query is None or self._embedding_provider is None:
                raise ValueError("pass query_vector, or a query with an embedding provider set")
            query_vector = self._embedding_provider.embed(query)
        hits = self._vector_provider.search(query_vector, k=offset + limit)
        searcher = self._current_searcher()
        id_field = self._id_field()
        results = []
        for rank, hit in enumerate(hits):
            if rank < offset:
                continue
            docnum = searcher.document_number(**{id_field: hit.doc_id})
            if docnum is None:
                continue
            fields = dict(searcher.stored_fields(docnum))
            results.append(VectorResult(hit.doc_id, float(hit.score), rank, fields))
        return results

    @property
    def can_embed(self) -> bool:
        """Whether a query string can be turned into a vector (embedding provider set)."""
        return self._embedding_provider is not None

    def _prepare_hybrid(
        self, query: Any, query_vector: Sequence[float] | None, kwargs: dict[str, Any]
    ) -> tuple[Any, Any, Sequence[float] | None, dict[str, Any]]:
        """Build the HybridSearcher and resolve the query, its vector and the options."""
        if self._index is None:
            raise RuntimeError("Call build() before searching")
        if self._vector_provider is None:
            raise RuntimeError("hybrid_search needs a vector provider (config 'vector' section)")
        from whoosh_modern.searching.hybrid import HybridSearcher

        kwargs = dict(kwargs)
        reranker = self._resolve_reranker(kwargs)
        fuzzy = self._fuzzy_options(kwargs.pop("fuzzy", None))
        timelimit = kwargs.pop("timelimit", None)
        searcher: Any = self._current_searcher()
        if timelimit is not None:
            import time

            from whoosh_modern.searching.deadline import DeadlineSearcher

            searcher = DeadlineSearcher(searcher, time.monotonic() + timelimit)
        if query_vector is None and isinstance(query, str) and self._embedding_provider is not None:
            query_vector = self._embedding_provider.embed(query)
        if timelimit is not None:
            searcher.check()  # the embedding may have used the whole budget
        expansion = self._expansion
        expander = None
        if expansion is not None and kwargs.pop("expand", expansion.default):
            expander = expansion.expander
        kwargs.pop("expand", None)
        hybrid = HybridSearcher(
            searcher,
            self._vector_provider,
            id_field=self._id_field(),
            query_expander=expander,
            reranker=reranker,
            rerank_field=self._resolved_rerank_field(),
        )
        if isinstance(query, str):
            prepared = self.prepare_query(query)
            if prepared is not query and kwargs.get("rerank_query") is None:
                kwargs["rerank_query"] = query  # the model reads what was typed
            query = prepared
        if fuzzy is not None:
            from whoosh_modern.searching.parsing import parse_query

            parsed = parse_query(
                query,
                self._index.schema,
                fields=kwargs.pop("fields", None),
                group=kwargs.pop("group", "and"),
            )
            if isinstance(query, str) and kwargs.get("rerank_query") is None:
                kwargs["rerank_query"] = query
            query = fuzzy_query(parsed, self._current_searcher(), fuzzy)
        return hybrid, query, query_vector, kwargs

    def _reranking_config(self) -> Any | None:
        """Return the ``reranking`` config block, or ``None``."""
        return getattr(self._config, "reranking", None)

    def _resolved_rerank_field(self) -> str:
        """Return the stored field that holds the text given to the reranker."""
        if self._rerank_field is not None:
            return self._rerank_field
        settings = self._reranking_config()
        return settings.field if settings is not None else "content"

    def _resolve_reranker(self, kwargs: dict[str, Any]) -> Any | None:
        """Pop the rerank options of one call and return the reranker to use.

        Fills ``rerank_top_n`` and ``rerank_min_score`` with the ``reranking``
        block defaults when the call gives none.
        """
        rerank = kwargs.pop("rerank", None)
        if rerank and self._reranker is None:
            raise ValueError(
                "rerank=True needs a reranker (reranker= argument or 'reranking' block)"
            )
        if rerank is False or self._reranker is None:
            kwargs.pop("rerank_top_n", None)
            kwargs.pop("rerank_min_score", None)
            return None
        settings = self._reranking_config()
        if settings is not None:
            if kwargs.get("rerank_top_n") is None and settings.top_n is not None:
                kwargs["rerank_top_n"] = settings.top_n
            if kwargs.get("rerank_min_score") is None and settings.min_score is not None:
                kwargs["rerank_min_score"] = settings.min_score
        return self._reranker

    def _field_overrides(self) -> dict[str, Any] | None:
        """Return the field types that win over schema inference.

        The configuration's ``fields`` (type, stored, sortable, language,
        stemming, stop words, stem overrides) come first; the ``fields``
        given to the constructor win over them.
        """
        config = self._config
        if config is None or not getattr(config, "fields", None):
            return self._fields
        from whoosh_modern.config.engines.schema import SchemaEngine

        overrides = self._dictionary_stem_overrides.rules
        built = SchemaEngine(config, overrides).build_fields()
        return {**built, **(self._fields or {})}

    def _resolve_index_path(self) -> str:
        """Resolve a filesystem path where the index will be built.

        The path is derived from the configured storage provider when it is
        filesystem-backed (exposing a public ``root``), otherwise a temporary
        directory is used. This avoids reaching into provider internals.

        Returns:
            An absolute directory path suitable for ``create_in``.
        """
        if self._storage is None:
            import tempfile

            return tempfile.mkdtemp()
        if isinstance(self._storage, FileStorageProvider):
            return self._storage.root
        import tempfile

        return tempfile.mkdtemp()

    def search_fields(self) -> list[str] | None:
        """Return the fields a tool should search by default, or ``None`` if it may choose.

        A subclass whose schema has many fields names the ones meant for free
        text; Search Studio follows it.
        """
        return None

    @property
    def languages(self) -> tuple[str, ...]:
        """Language codes that :meth:`language_scope` accepts (none by default)."""
        return ()

    def language_scope(self, language: str) -> tuple[list[str], Any]:
        """Return the fields to search for ``language`` and the filter that goes with them.

        Raises:
            ValueError: If the application does not offer ``language``.
        """
        raise ValueError(f"this application does not search by language ({language!r})")

    def prepare_query(self, text: str) -> Any:
        """Return what to search for ``text``: a rewritten string, or a query object.

        The default returns ``text``. A subclass applies here what it knows of
        its domain (synonyms, identifiers...), so that :meth:`search`,
        the text side of :meth:`hybrid_search` and Search Studio find the same
        documents. Embeddings and rerankers still read ``text`` itself.
        """
        return text

    def search(
        self,
        query: Any,
        *,
        fields: Sequence[str] | None = None,
        group: Literal["and", "or"] = "and",
        fuzzy: bool | FuzzyOptions | None = None,
        **kwargs: Any,
    ) -> Any:
        """Search the index.

        Args:
            query: Query string (searched in every TEXT field) or pre-parsed
                Query object.
            fields: Fields searched by the unprefixed terms of a query
                string; default every TEXT field. Ignored for Query objects.
            group: ``"and"`` (default, every term must match) or ``"or"``
                (any term matches) for a query string. Ignored for Query
                objects.
            fuzzy: ``True`` also finds the close spellings of each word (see
                :func:`~whoosh_modern.searching.fuzzy.fuzzy_query`), or the
                options to do so; default the ``search.fuzzy`` configuration.
            **kwargs: Additional keyword arguments forwarded to
                ``Searcher.search()``. With a ``query_expansion`` config
                block, ``expand=True`` (or ``False``) turns the query
                expansion on (or off) for this search; the expansion is then
                in ``results.expansion``.

        Returns:
            Search results object from the Whoosh searcher. The application
            keeps that searcher open, so the results (hits, stored fields,
            ``len()``, highlights) stay readable until the index changes and
            a later search refreshes the searcher, or until :meth:`close`.

        Raises:
            RuntimeError: If ``build()`` has not been called yet.
        """
        if self._index is None:
            raise RuntimeError("Call build() before searching")
        if isinstance(query, str):
            from whoosh_modern.searching.parsing import parse_query

            query = parse_query(
                query, self._schema or self._index.schema, fields=fields, group=group
            )

        searcher = self._current_searcher()
        options = self._fuzzy_options(fuzzy)
        if options is not None:
            query = fuzzy_query(query, searcher, options)
        if self._expansion is not None:
            from whoosh.middleware.integration import apply_middleware_to_searcher

            searcher = apply_middleware_to_searcher(searcher, [self._expansion])
        return searcher.search(query, **kwargs)

    def _fuzzy_options(self, fuzzy: bool | FuzzyOptions | None) -> FuzzyOptions | None:
        """Return the typo tolerance of one search, ``None`` for an exact search."""
        if isinstance(fuzzy, FuzzyOptions):
            return fuzzy
        settings = self._config.search.fuzzy if self._config is not None else None
        if fuzzy is None:
            fuzzy = settings is not None and settings.enabled
        if not fuzzy:
            return None
        distance = settings.distance if settings is not None else 2
        return FuzzyOptions(max_edits=min(max(distance, 1), 2))

    def explain(self, query: Any, docnum: int, *, limit: int | None = 10) -> Any:
        """Explain how a document scores and ranks for a query.

        Args:
            query: Query string (searched in every TEXT field) or pre-parsed
                Query object, as for :meth:`search`.
            docnum: Number of the document to explain (``hit.docnum``).
            limit: Number of results the search returns, used to find the
                document's rank. None ranks over all matches.

        Returns:
            A :class:`~whoosh_modern.searching.explanation.SearchExplanation`
            with the analyzed query terms and the BM25F score tree.

        Raises:
            RuntimeError: If ``build()`` has not been called yet.
            ValueError: If ``docnum`` is not in the index.
        """
        if self._index is None:
            raise RuntimeError("Call build() before searching")
        from whoosh_modern.searching.explanation import explain_lexical
        from whoosh_modern.searching.parsing import parse_query

        text = query if isinstance(query, str) else None
        parsed = parse_query(query, self._schema or self._index.schema)
        explanation = explain_lexical(self._current_searcher(), parsed, docnum, limit=limit)
        if text is not None:
            explanation.query = text
        return explanation

    @property
    def facet_manager(self) -> Any:
        """FacetManager: Facets of the index, built on first use.

        Fields marked ``faceted`` in the configuration use their configured
        facet; the other fields use the facet auto-discovered from their type.

        Raises:
            RuntimeError: If ``build()`` has not been called yet.
        """
        index = self._index
        if index is None:
            raise RuntimeError("Call build() before using facets")
        cached = self._facet_manager
        if cached is not None and cached[0] is index:
            return cached[1]
        from whoosh_modern.facets import FacetManager

        # The index schema includes the field overrides applied at build time.
        schema = index.schema
        if self._config is not None and getattr(self._config, "fields", None):
            from whoosh_modern.config.engines.facet import FacetEngine

            manager = FacetEngine(self._config, schema).build()
        else:
            manager = FacetManager(schema)
        with self._searcher_lock:
            # A concurrent build() may have replaced the index meanwhile: never
            # cache a manager made for the old one.
            if self._index is index:
                self._facet_manager = (index, manager)
        return manager

    def faceted_search(
        self,
        query: Any,
        *,
        facets: Any = (),
        filters: dict[str, Any] | None = None,
        disjunctive: bool = True,
        limit: int | None = 10,
        **kwargs: Any,
    ) -> Any:
        """Search with facet filters and return the hits with facet counts.

        See :func:`whoosh_modern.searching.faceted.faceted_search`; facet
        names are resolved with :attr:`facet_manager`.

        Args:
            query: Query string (searched in every TEXT field) or Query.
            facets: Facet names, or a mapping name -> core facet.
            filters: Facet name -> selected value or list of values.
            disjunctive: Count a filtered facet without its own filter.
            limit: Maximum number of hits; None for all.
            **kwargs: Passed on to ``Searcher.search``.

        Returns:
            A :class:`~whoosh_modern.searching.faceted.FacetedResults`. It
            stays readable like :meth:`search` results.

        Raises:
            RuntimeError: If ``build()`` has not been called yet.
        """
        if self._index is None:
            raise RuntimeError("Call build() before searching")
        from whoosh_modern.searching.faceted import faceted_search

        return faceted_search(
            self._current_searcher(),
            query,
            facets=facets,
            filters=filters,
            facet_manager=self.facet_manager,
            disjunctive=disjunctive,
            limit=limit,
            **kwargs,
        )

    def _current_searcher(self) -> Any:
        """Return this thread's searcher, opening or refreshing it as needed."""
        assert self._index is not None
        ident = threading.get_ident()
        with self._searcher_lock:
            searcher = self._open_searchers.get(ident)
        if searcher is None:
            weighting = getattr(self._searcher, "weighting", None) if self._searcher else None
            if weighting is not None:
                searcher = self._index.searcher(weighting=weighting)
            else:
                searcher = self._index.searcher()
            dead: list[Any] = []
            with self._searcher_lock:
                alive = {t.ident for t in threading.enumerate()}
                for other in [k for k in self._open_searchers if k not in alive]:
                    dead.append(self._open_searchers.pop(other))
                self._open_searchers[ident] = searcher
            for old in dead:  # searchers of finished threads
                old.close()
        else:
            # Returns the same searcher when the index has not changed.
            fresh = searcher.refresh()
            if fresh is not searcher:
                with self._searcher_lock:
                    self._open_searchers[ident] = fresh
                searcher = fresh
        return searcher


__all__ = ["SearchApplication"]
