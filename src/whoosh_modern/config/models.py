"""Pydantic models for Whoosh-NG configuration validation.

These models define the schema for ``whoosh-ng.yml`` / ``whoosh-ng.json``
configuration files, enabling validation, IDE support, and hierarchical merging.

Author: dorel14
Version: 3.2.0
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from whoosh_modern.data_sources.secrets import is_secret_ref, redact
from whoosh_modern.enrichment.profile import EnrichmentProfile
from whoosh_modern.linguistics.detection.protocol import LanguageDetector


class FieldConfig(BaseModel):
    """Configuration for a single Whoosh field.

    Attributes:
        type: Whoosh field type (``"text"``, ``"keyword"``, ``"numeric"``,
            ``"datetime"``, ``"boolean"``, ``"id"``).
        language: Optional language code for stemming/stopwords
            (e.g. ``"en"``, ``"fr"``).
        stemming: Whether to apply stemming for this field.
        stopwords: Whether to filter stopwords for this field.
        synonyms: Whether to expand synonyms for this field.
        stored: Whether the field value should be stored in the index.
        sortable: Whether the field should be sortable in search results.
        faceted: Whether the field should be usable for faceted search.
        dictionary_stem_overrides: Optional mapping of word -> stemmed form
            to override the default Snowball stemmer.
    """

    type: str = "text"
    language: str | None = None
    stemming: bool = False
    stopwords: bool = False
    synonyms: bool = False
    stored: bool = True
    sortable: bool = False
    faceted: bool = False
    dictionary_stem_overrides: dict[str, str] = Field(default_factory=dict)

    def effective_language(
        self,
        detector: LanguageDetector | None = None,
        sample_text: str | None = None,
    ) -> str | None:
        """Return the effective language for this field.

        If ``language`` is ``"auto"`` and a ``detector`` is provided with
        ``sample_text``, the detector is used to guess the language from the
        provided text. Without sample text, ``None`` is returned and the
        caller should fall back to runtime detection on document content.

        Args:
            detector: Optional ``LanguageDetector`` instance used when
                ``language == "auto"``.
            sample_text: Optional text sample used for language detection when
                ``language == "auto"``.

        Returns:
            The resolved language code, or ``None``.
        """
        if self.language == "auto":
            if detector is None or not sample_text:
                return None
            return detector.detect(sample_text)
        return self.language


class FuzzyConfig(BaseModel):
    """Fuzzy search configuration.

    Attributes:
        enabled: Whether :meth:`SearchApplication.search` and ``hybrid_search``
            accept typos when the call does not say (``fuzzy=``).
        distance: Most typos accepted in a word: 1, or 2 in a long word (more counts as 2).
    """

    enabled: bool = False
    distance: int = 2


class RankingConfig(BaseModel):
    """Search ranking configuration.

    Attributes:
        title_boost: Boost factor for the title field.
    """

    title_boost: float = 1.0


class AIConfig(BaseModel):
    """AI/extension configuration.

    Attributes:
        enabled: Whether AI features are enabled.
    """

    enabled: bool = False


class SearcherConfig(BaseModel):
    """Searcher configuration.

    Attributes:
        weighting: Optional weighting model name or class identifier
            (e.g. ``"BM25F"``, ``"BM25"``, ``"TF_IDF"``, ``"PL2"``,
            ``"DFree"``, ``"Frequency"``).
    """

    weighting: str | None = None


class SearchConfig(BaseModel):
    """Search behaviour configuration.

    Attributes:
        fuzzy: Fuzzy search settings.
        ranking: Ranking/boost settings.
        ai: AI feature flags.
        searcher: Searcher configuration.
    """

    fuzzy: FuzzyConfig = Field(default_factory=FuzzyConfig)
    ranking: RankingConfig = Field(default_factory=RankingConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    searcher: SearcherConfig = Field(default_factory=SearcherConfig)


class DataSourceConfigModel(BaseModel):
    """Data source configuration.

    Attributes:
        type: Data source type (``"sql"``, ``"rest"``, ``"csv"``, etc.).
        path: Filesystem path (for file-based sources).
        url: Endpoint URL (for REST/GraphQL sources).
        query: Query string (for SQL sources).
        connection: Database connection string: ``sqlite:///file``, a
            ``.db``/``.sqlite`` path (opened with :mod:`sqlite3`) or any
            SQLAlchemy URL. Masked in ``repr``.
        incremental_field: Field used for incremental syncs.
        id_field: Unique identifier field.
        delimiter: CSV delimiter.
        encoding: File encoding.
        document_path: Dotted path to documents in API responses.
        method: HTTP method.
        headers: HTTP headers.
        pagination: Pagination strategy.
        page_size: Items per page.
        timeout: Request timeout in seconds.
        options: Free-form parameters for third-party connectors.
    """

    type: str = "csv"
    path: str | None = None
    url: str | None = None
    query: str | None = None
    connection: str | None = None
    incremental_field: str | None = None
    id_field: str | None = None
    delimiter: str = ","
    encoding: str = "utf-8"
    document_path: str | None = None
    method: str = "GET"
    headers: dict[str, str] = Field(default_factory=dict)
    pagination: str | None = None
    page_size: int = 100
    timeout: int = 30
    options: dict[str, Any] = Field(default_factory=dict)

    def __repr_args__(self) -> Generator[tuple[str | None, Any], None, None]:
        """Yield the ``repr`` arguments with secrets masked.

        Yields:
            ``(name, value)`` pairs where URLs, connection strings, queries
            and headers have credentials replaced by ``***``.
        """
        for name, value in super().__repr_args__():
            if name == "query" and isinstance(value, str):
                value = redact(value[:50])
            elif isinstance(value, str | dict):
                value = redact(value)
            yield name, value


class StorageConfigModel(BaseModel):
    """Storage backend configuration.

    Attributes:
        type: Storage type (``"file"``, ``"s3"``, ``"hybrid"``).
        path: Local filesystem path (for file/hybrid storage).
        bucket: S3 bucket name (for S3/hybrid storage).
        prefix: S3 key prefix.
    """

    type: str = "file"
    path: str | None = None
    bucket: str | None = None
    prefix: str = ""


class EmbeddingConfig(BaseModel):
    """Embedding provider configuration.

    Attributes:
        provider: Embedding provider type (``"onnx"``, ``"sentence-transformers"``,
            ``"fastembed"``, ``"libembedding"``).
        model: Model identifier or name (e.g. ``"bge-small"``, ``"e5-small"``).
        model_path: Path to the ONNX model file.
        tokenizer_dir: Directory containing the tokenizer files.
        pooling: Pooling strategy (``"mean"``, ``"cls"``, ``"max"``).
        normalize: Whether to L2-normalize the output vectors.
        quantization: Optional quantization variant (``"int8"``, ``"fp16"``,
            ``"fp32"``).
        batch_size: Number of texts to embed per batch.
        cache: Whether to cache embeddings locally.
         source_field: Default source field to embed when
            ``embedding_fields`` is not provided.
        target_field: Default target field when ``embedding_fields`` is not
            provided.
        embedding_fields: Sequence of ``{"source_field": ..., "target_field": ...}``
            mappings for multi-field embedding. When provided, the
            ``source_field`` and ``target_field`` defaults are ignored.
        expected_sha256: Optional SHA256 checksum for model integrity
            verification when downloading via ``EmbeddingModelManager``.
        truncate_dim: libembedding only. Matryoshka truncation dimension.
        cache_dir: libembedding only. Model cache directory.
        offline: libembedding only. Never access the network.
        max_length: libembedding only. Maximum token length.
        backend: libembedding only. Backend selection (``"auto"``, ...).
        show_download_progress: libembedding only. Show download progress.
        preferred_quantization: libembedding only. Preferred quantization.
    """

    provider: str | None = "libembedding"
    model: str | None = None
    model_path: str | None = None
    tokenizer_dir: str | None = None
    pooling: str = "mean"
    normalize: bool = True
    quantization: str | None = None
    batch_size: int = 32
    cache: bool = True
    source_field: str = "content"
    target_field: str = "embedding"
    embedding_fields: list[dict[str, str]] | None = None
    expected_sha256: str | None = None
    truncate_dim: int | None = None
    cache_dir: str | None = None
    offline: bool = False
    max_length: int | None = None
    backend: str | None = None
    show_download_progress: bool = False
    preferred_quantization: str | None = None


class LLMExpansionConfig(BaseModel):
    """LLM expander settings (``query_expansion.llm:`` block).

    Attributes:
        generator: Import path ``"package.module:callable"`` of a function
            ``prompt -> text``, resolved when the application is built.
        max_terms: Max terms added.
        weight: Weight of the added terms, in ``(0, 1]``.
        prompt: Optional template with ``{query}`` and ``{max_terms}``.
        on_error: ``"ignore"`` (log and add nothing) or ``"raise"``.
        cache_size: LRU cache size of the answers (``0`` = off).
        timeout: Seconds to wait for the generator, ``None`` for no limit.
    """

    model_config = ConfigDict(extra="forbid")

    generator: str
    max_terms: int = Field(default=5, ge=1)
    weight: float = Field(default=0.3, gt=0, le=1)
    prompt: str | None = None
    on_error: Literal["ignore", "raise"] = "ignore"
    cache_size: int = Field(default=128, ge=0)
    timeout: float | None = Field(default=None, gt=0)

    @field_validator("generator")
    @classmethod
    def _generator_path(cls, value: str) -> str:
        module, _, attr = value.partition(":")
        if not module or not attr:
            raise ValueError("generator must look like 'package.module:callable'")
        return value

    @field_validator("prompt")
    @classmethod
    def _prompt_has_query(cls, value: str | None) -> str | None:
        if value is not None and "{query}" not in value:
            raise ValueError("prompt must contain the {query} placeholder")
        return value


class QueryExpansionConfig(BaseModel):
    """Query expansion configuration (``query_expansion:`` block).

    With ``enabled: true``, ``SearchApplication.search(query, expand=True)``
    expands the query with the chosen
    :class:`whoosh_modern.query_expansion.QueryExpansionPresets` preset.

    Attributes:
        enabled: Whether query expansion is available.
        preset: ``"fast"``, ``"precise"``, ``"semantic"`` or ``"aggressive"``.
        field: Field to expand; default the first TEXT field of the index.
        synonyms: Optional ``{word: [synonyms]}`` dictionary. Required by the
            ``semantic`` preset.
        default: Expand the searches that do not pass ``expand``.
        llm: Optional :class:`LLMExpansionConfig`; its terms are merged with
            those of the preset.
    """

    enabled: bool = False
    preset: Literal["fast", "precise", "semantic", "aggressive"] = "fast"
    field: str | None = None
    synonyms: dict[str, list[str]] | None = None
    default: bool = False
    llm: LLMExpansionConfig | None = None

    @model_validator(mode="after")
    def _semantic_needs_synonyms(self) -> QueryExpansionConfig:
        if self.enabled and self.preset == "semantic" and not self.synonyms:
            raise ValueError("the semantic preset needs a non-empty 'synonyms' dictionary")
        return self


class CacheConfig(BaseModel):
    """Cache configuration (``cache:`` block).

    The cache holds the embedding vectors, so a text is embedded once, also
    across runs and processes with the ``redis`` backend.

    Attributes:
        backend: ``"memory"`` (in-process LRU) or ``"redis"`` (needs the
            ``redis`` extra: ``pip install whoosh-ng[redis]``).
        redis_url: Redis URL (``redis`` backend only).
        maxsize: Maximum number of entries (``memory`` backend only).
        ttl: Seconds before an entry expires; ``None`` for no expiry.
        namespace: Key namespace; default the embedding model name. With the
            ``redis`` backend it is also the key prefix (default ``whoosh:``),
            so apps sharing one Redis should use distinct namespaces.
    """

    backend: Literal["memory", "redis"] = "memory"
    redis_url: str = "redis://localhost:6379/0"
    maxsize: int = Field(default=8192, gt=0)
    ttl: float | None = Field(default=None, gt=0)
    namespace: str | None = None


class RerankChunkConfig(BaseModel):
    """Chunking options of the ``reranking.chunk`` block.

    Long documents are split into overlapping windows scored one by one
    (:class:`whoosh_modern.reranking.ChunkedReranker`).

    Attributes:
        max_words: Words per window.
        overlap: Words shared by two consecutive windows.
        aggregate: ``"max"`` or ``"mean"`` of the window scores.
    """

    model_config = ConfigDict(extra="forbid")

    max_words: int = Field(default=256, gt=0)
    overlap: int = Field(default=32, ge=0)
    aggregate: Literal["max", "mean"] = "max"

    @model_validator(mode="after")
    def _overlap_below_window(self) -> RerankChunkConfig:
        if self.overlap >= self.max_words:
            raise ValueError("overlap must be lower than max_words")
        return self


class RerankingConfig(BaseModel):
    """Reranking configuration (``reranking:`` block).

    Attributes:
        provider: Reranker backend; only ``"libembedding"`` for now (needs
            ``pip install whoosh-ng[libembedding]``).
        model: Reranker model name.
        batch_size: Pairs scored per model call.
        max_length: Maximum tokens per (query, document) pair.
        quantization: Optional quantization mode forwarded to libembedding.
        threads: CPU threads for inference; libembedding's default (``0``)
            uses the usable physical cores since libembedding-ng 2.2.
        backend: Optional libembedding backend (for example ``"llamacpp"``).
        field: Stored field holding the text given to the reranker.
        top_n: Default number of fused candidates sent to the reranker.
        min_score: Default minimum reranker score of a kept result.
        cache: Cache the (query, document) scores in the ``cache:`` backend
            (in memory when there is no ``cache`` block).
        chunk: Score long documents by windows (see :class:`RerankChunkConfig`).
    """

    model_config = ConfigDict(extra="forbid")

    provider: Literal["libembedding"] = "libembedding"
    model: str = "BAAI/bge-reranker-base"
    batch_size: int | None = Field(default=None, gt=0)
    max_length: int | None = Field(default=None, gt=0)
    quantization: str | None = None
    threads: int | None = Field(default=None, ge=0)
    backend: str | None = None
    field: str = "content"
    top_n: int | None = Field(default=None, gt=0)
    min_score: float | None = None
    cache: bool = False
    chunk: RerankChunkConfig | None = None


class BackupStoreConfig(BaseModel):
    """One state store of the ``backup.include`` list.

    Attributes:
        name: Store name in the backup (letters, digits, ``_ . -``).
        path: Directory, SQLite database or file to capture.
        kind: ``"directory"`` (JSON stores such as checkpoints, datasets and
            sync jobs), ``"sqlite"`` (copied with the SQLite online backup
            API; for example EPIC 24's ``enrichment.sqlite``) or ``"file"``.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")
    path: str
    kind: Literal["directory", "sqlite", "file"] = "directory"


class BackupConfig(BaseModel):
    """Application backup configuration (``backup:`` block).

    Attributes:
        destination: Local directory, or ``s3://bucket/prefix``, receiving the backups.
        include: State stores captured in the same backup as the index.
        include_embedding_cache: Also archive the embedding cache file
            (``embedding_cache_path``). Off by default: it can be recomputed.
        embedding_cache_path: Path of the embedding cache (``.npz``).
        hmac_key: Reference (``env:VAR`` or ``keyring:service/user``) of the
            key signing backups with HMAC-SHA256. Inline keys are refused.
        lock_timeout: Seconds to wait for the index write lock.
        staging_max_age: Age in seconds after which a leftover snapshot
            staging directory is removed at the start of a backup.
    """

    model_config = ConfigDict(extra="forbid")

    destination: str | None = None
    include: list[BackupStoreConfig] = Field(default_factory=list)
    include_embedding_cache: bool = False
    embedding_cache_path: str | None = None
    hmac_key: str | None = None
    lock_timeout: float = Field(default=30.0, gt=0)
    staging_max_age: float = Field(default=3600.0, ge=0)

    @field_validator("hmac_key")
    @classmethod
    def _hmac_key_is_a_reference(cls, value: str | None) -> str | None:
        if value is not None and not is_secret_ref(value):
            raise ValueError("backup.hmac_key must be an env:VAR or keyring:service/user reference")
        return value

    @model_validator(mode="after")
    def _cache_needs_path(self) -> BackupConfig:
        if self.include_embedding_cache and not self.embedding_cache_path:
            raise ValueError("backup.include_embedding_cache requires backup.embedding_cache_path")
        names = [st.name for st in self.include]
        if len(set(names)) != len(names):
            raise ValueError("backup.include store names must be unique")
        return self


class WhooshNGConfig(BaseModel):
    """Top-level Whoosh-NG application configuration.

    Attributes:
        index: Index name/path.
        languages: Language configuration.
        fields: Field definitions keyed by field name.
        search: Search behaviour configuration.
        data_source: Data source configuration.
        storage: Storage backend configuration.
        vector: Optional vector search configuration.
        embedding: Optional embedding provider configuration. ``None`` (the
            default) disables embeddings, so building an application never
            downloads a model unless an ``embedding`` section is given.
        language_detection: Optional language detection configuration.
        query_expansion: Optional query expansion configuration. ``None`` (the
            default) leaves ``search(..., expand=...)`` unavailable.
        cache: Optional cache configuration for the embedding vectors. ``None``
            (the default) adds no cache layer.
        reranking: Optional reranker configuration. ``None`` (the default)
            leaves ``hybrid_search`` without a reranking stage.
        backup: Optional application backup configuration (EPIC 23).
        enrichment: Enrichment profiles keyed by source name (EPIC 24, ENR-6).
            Empty by default: nothing is enriched.
    """

    index: str = "default"
    languages: dict[str, Any] = Field(default_factory=dict)
    fields: dict[str, FieldConfig] = Field(default_factory=dict)
    search: SearchConfig = Field(default_factory=SearchConfig)
    data_source: DataSourceConfigModel | None = None
    storage: StorageConfigModel = Field(default_factory=StorageConfigModel)
    vector: dict[str, Any] = Field(default_factory=dict)
    embedding: EmbeddingConfig | None = None
    language_detection: dict[str, Any] = Field(default_factory=dict)
    query_expansion: QueryExpansionConfig | None = None
    cache: CacheConfig | None = None
    reranking: RerankingConfig | None = None
    backup: BackupConfig | None = None
    enrichment: dict[str, EnrichmentProfile] = Field(default_factory=dict)


__all__ = [
    "CacheConfig",
    "AIConfig",
    "BackupConfig",
    "BackupStoreConfig",
    "DataSourceConfigModel",
    "EmbeddingConfig",
    "FieldConfig",
    "FuzzyConfig",
    "LLMExpansionConfig",
    "QueryExpansionConfig",
    "RankingConfig",
    "RerankChunkConfig",
    "RerankingConfig",
    "SearcherConfig",
    "SearchConfig",
    "StorageConfigModel",
    "WhooshNGConfig",
]
