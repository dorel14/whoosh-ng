"""Whoosh-NG: a modern search engine built on top of Whoosh.

This package provides a unified search application entry point with
support for multiple data sources, storage backends, analyzers,
middleware, facets, validation, profiling, vector search, embeddings,
and linguistics.

Author: dorel14
Version: 3.2.0
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from whoosh_modern.analysis import (
        AutoCompleteAnalyzer,
        CachedStemmingAnalyzer,
        EdgeNgramAnalyzer,
    )
    from whoosh_modern.analysis.presets import AnalyzerPresets
    from whoosh_modern.application import SearchApplication
    from whoosh_modern.autocomplete import FuzzySuggestProvider, NGramProvider, create_autocomplete
    from whoosh_modern.config.engine import ConfigEngine
    from whoosh_modern.config.models import FieldConfig, WhooshNGConfig
    from whoosh_modern.data_sources import DataSource, ObservableDataSource
    from whoosh_modern.data_sources.config import DataSourceConfig
    from whoosh_modern.data_sources.fast_csv import FastCSVSource
    from whoosh_modern.data_sources.graphql import GraphQLSource
    from whoosh_modern.data_sources.json import JSONSource
    from whoosh_modern.data_sources.pandas_ds import PandasSource
    from whoosh_modern.data_sources.parquet_ds import ParquetSource
    from whoosh_modern.data_sources.peewee_ds import PeeweeSource
    from whoosh_modern.data_sources.polars_ds import PolarsSource
    from whoosh_modern.data_sources.pydantic import PydanticSource
    from whoosh_modern.data_sources.rest import RESTSource
    from whoosh_modern.data_sources.sql import SQLSource
    from whoosh_modern.data_sources.sqlalchemy_ds import SQLAlchemySource
    from whoosh_modern.data_sources.tortoise_ds import TortoiseSource
    from whoosh_modern.embeddings.protocol import EmbeddingProvider
    from whoosh_modern.embeddings.sentence_transformers_provider import (
        SentenceTransformersProvider,
    )
    from whoosh_modern.exceptions import (
        DataSourceError,
        DocumentIterationError,
        SchemaDiscoveryError,
        ValidationError,
    )
    from whoosh_modern.facets import FacetManager
    from whoosh_modern.fields.search_as_you_type import SEARCH_AS_YOU_TYPE
    from whoosh_modern.indexing import (
        BatchAnalyzer,
        BatchIndexWriter,
        CompiledDataSource,
        ModernIndexBuilder,
        ParallelIndexBuilder,
    )
    from whoosh_modern.linguistics import (
        LANG_SYNONYMS,
        EnglishAnalyzer,
        FrenchAnalyzer,
        GermanAnalyzer,
        ItalianAnalyzer,
        JSONSynonymProvider,
        SpanishAnalyzer,
        SQLiteSynonymStore,
        StaticSynonymProvider,
        SynonymCompiler,
        SynonymExpansionMiddleware,
        SynonymManager,
        SynonymProvider,
        YAMLSynonymProvider,
    )
    from whoosh_modern.linguistics.analyzers import MultiLanguageAnalyzer
    from whoosh_modern.linguistics.detection import (
        LangDetectProvider,
        LanguageDetector,
        StopwordDetector,
    )
    from whoosh_modern.linguistics.dictionary_stem_override import DictionaryStemOverride
    from whoosh_modern.linguistics.explain import (
        AnalysisExplanation,
        ExplainAnalyzer,
        TokenExplanation,
    )
    from whoosh_modern.linguistics.registry import (
        LanguageProfile,
        LanguageRegistry,
        StemmerRegistry,
        get_default_registry,
    )
    from whoosh_modern.linguistics.wiktionary_indexer import WiktionaryIndexer
    from whoosh_modern.middleware import (
        AnalyzerMiddleware,
        CacheMiddleware,
        FileStorageProvider,
        LoggingMiddleware,
        MiddlewarePipeline,
        QueryRewriteMiddleware,
        RankingMiddleware,
        RetryMiddleware,
        S3StorageProvider,
        SearchMiddleware,
        SQLiteStorageProvider,
        StemmingMiddleware,
        StorageMiddleware,
        SynonymMiddleware,
    )
    from whoosh_modern.profiling import (
        AnalyzerCache,
        AnalyzerStepProfiler,
        AutoCacheAdvisor,
        BatchSizeOptimizer,
        CacheAnalyzer,
        CommitProfilerV2,
        FieldAnalyzerCache,
        FieldProfiler,
        IndexProfiler,
        MemoryProfiler,
        MetricsCollector,
        NgramProfiler,
        NgramProfilerReport,
        StemmerProfiler,
        StemmerProfilerReport,
        profile_commit,
    )
    from whoosh_modern.schema_discovery import SchemaDiscovery
    from whoosh_modern.searching import HybridSearcher
    from whoosh_modern.storage import (
        AsyncFileStorage,
        AsyncHybridStorage,
        CachedObjectStorage,
        FileStorage,
        FileStorageProvider,
        HybridStorage,
        S3Storage,
        SnapshotStorage,
    )
    from whoosh_modern.validation import ValidationFramework
    from whoosh_modern.vector.hnswlib_provider import HnswlibProvider
    from whoosh_modern.views import SearchView
    from whoosh_modern.writer import ModernIndex

_LAZY_EXPORTS: dict[str, str] = {
    "AutoCompleteAnalyzer": "whoosh_modern.analysis",
    "CachedStemmingAnalyzer": "whoosh_modern.analysis",
    "EdgeNgramAnalyzer": "whoosh_modern.analysis",
    "AnalyzerPresets": "whoosh_modern.analysis.presets",
    "SearchApplication": "whoosh_modern.application",
    "FuzzySuggestProvider": "whoosh_modern.autocomplete",
    "NGramProvider": "whoosh_modern.autocomplete",
    "create_autocomplete": "whoosh_modern.autocomplete",
    "ConfigEngine": "whoosh_modern.config.engine",
    "FieldConfig": "whoosh_modern.config.models",
    "WhooshNGConfig": "whoosh_modern.config.models",
    "DataSource": "whoosh_modern.data_sources",
    "ObservableDataSource": "whoosh_modern.data_sources",
    "DataSourceConfig": "whoosh_modern.data_sources.config",
    "FastCSVSource": "whoosh_modern.data_sources.fast_csv",
    "GraphQLSource": "whoosh_modern.data_sources.graphql",
    "JSONSource": "whoosh_modern.data_sources.json",
    "PandasSource": "whoosh_modern.data_sources.pandas_ds",
    "ParquetSource": "whoosh_modern.data_sources.parquet_ds",
    "PeeweeSource": "whoosh_modern.data_sources.peewee_ds",
    "PolarsSource": "whoosh_modern.data_sources.polars_ds",
    "PydanticSource": "whoosh_modern.data_sources.pydantic",
    "RESTSource": "whoosh_modern.data_sources.rest",
    "SQLSource": "whoosh_modern.data_sources.sql",
    "SQLAlchemySource": "whoosh_modern.data_sources.sqlalchemy_ds",
    "TortoiseSource": "whoosh_modern.data_sources.tortoise_ds",
    "EmbeddingProvider": "whoosh_modern.embeddings.protocol",
    "SentenceTransformersProvider": "whoosh_modern.embeddings.sentence_transformers_provider",
    "DataSourceError": "whoosh_modern.exceptions",
    "DocumentIterationError": "whoosh_modern.exceptions",
    "SchemaDiscoveryError": "whoosh_modern.exceptions",
    "ValidationError": "whoosh_modern.exceptions",
    "FacetManager": "whoosh_modern.facets",
    "SEARCH_AS_YOU_TYPE": "whoosh_modern.fields.search_as_you_type",
    "BatchAnalyzer": "whoosh_modern.indexing",
    "BatchIndexWriter": "whoosh_modern.indexing",
    "CompiledDataSource": "whoosh_modern.indexing",
    "ModernIndexBuilder": "whoosh_modern.indexing",
    "ParallelIndexBuilder": "whoosh_modern.indexing",
    "LANG_SYNONYMS": "whoosh_modern.linguistics",
    "EnglishAnalyzer": "whoosh_modern.linguistics",
    "FrenchAnalyzer": "whoosh_modern.linguistics",
    "GermanAnalyzer": "whoosh_modern.linguistics",
    "ItalianAnalyzer": "whoosh_modern.linguistics",
    "JSONSynonymProvider": "whoosh_modern.linguistics",
    "SpanishAnalyzer": "whoosh_modern.linguistics",
    "SQLiteSynonymStore": "whoosh_modern.linguistics",
    "StaticSynonymProvider": "whoosh_modern.linguistics",
    "SynonymCompiler": "whoosh_modern.linguistics",
    "SynonymExpansionMiddleware": "whoosh_modern.linguistics",
    "SynonymManager": "whoosh_modern.linguistics",
    "SynonymProvider": "whoosh_modern.linguistics",
    "YAMLSynonymProvider": "whoosh_modern.linguistics",
    "MultiLanguageAnalyzer": "whoosh_modern.linguistics.analyzers",
    "LangDetectProvider": "whoosh_modern.linguistics.detection",
    "LanguageDetector": "whoosh_modern.linguistics.detection",
    "StopwordDetector": "whoosh_modern.linguistics.detection",
    "DictionaryStemOverride": "whoosh_modern.linguistics.dictionary_stem_override",
    "AnalysisExplanation": "whoosh_modern.linguistics.explain",
    "ExplainAnalyzer": "whoosh_modern.linguistics.explain",
    "TokenExplanation": "whoosh_modern.linguistics.explain",
    "LanguageProfile": "whoosh_modern.linguistics.registry",
    "LanguageRegistry": "whoosh_modern.linguistics.registry",
    "StemmerRegistry": "whoosh_modern.linguistics.registry",
    "get_default_registry": "whoosh_modern.linguistics.registry",
    "WiktionaryIndexer": "whoosh_modern.linguistics.wiktionary_indexer",
    "AnalyzerMiddleware": "whoosh_modern.middleware",
    "CacheMiddleware": "whoosh_modern.middleware",
    "FileStorageProvider": "whoosh_modern.storage",
    "LoggingMiddleware": "whoosh_modern.middleware",
    "MiddlewarePipeline": "whoosh_modern.middleware",
    "QueryRewriteMiddleware": "whoosh_modern.middleware",
    "RankingMiddleware": "whoosh_modern.middleware",
    "RetryMiddleware": "whoosh_modern.middleware",
    "S3StorageProvider": "whoosh_modern.middleware",
    "SearchMiddleware": "whoosh_modern.middleware",
    "SQLiteStorageProvider": "whoosh_modern.middleware",
    "StemmingMiddleware": "whoosh_modern.middleware",
    "StorageMiddleware": "whoosh_modern.middleware",
    "SynonymMiddleware": "whoosh_modern.middleware",
    "AnalyzerCache": "whoosh_modern.profiling",
    "AnalyzerStepProfiler": "whoosh_modern.profiling",
    "AutoCacheAdvisor": "whoosh_modern.profiling",
    "BatchSizeOptimizer": "whoosh_modern.profiling",
    "CacheAnalyzer": "whoosh_modern.profiling",
    "CommitProfilerV2": "whoosh_modern.profiling",
    "FieldAnalyzerCache": "whoosh_modern.profiling",
    "FieldProfiler": "whoosh_modern.profiling",
    "IndexProfiler": "whoosh_modern.profiling",
    "MemoryProfiler": "whoosh_modern.profiling",
    "MetricsCollector": "whoosh_modern.profiling",
    "NgramProfiler": "whoosh_modern.profiling",
    "NgramProfilerReport": "whoosh_modern.profiling",
    "StemmerProfiler": "whoosh_modern.profiling",
    "StemmerProfilerReport": "whoosh_modern.profiling",
    "profile_commit": "whoosh_modern.profiling",
    "SchemaDiscovery": "whoosh_modern.schema_discovery",
    "HybridSearcher": "whoosh_modern.searching",
    "AsyncFileStorage": "whoosh_modern.storage",
    "AsyncHybridStorage": "whoosh_modern.storage",
    "CachedObjectStorage": "whoosh_modern.storage",
    "FileStorage": "whoosh_modern.storage",
    "HybridStorage": "whoosh_modern.storage",
    "S3Storage": "whoosh_modern.storage",
    "SnapshotStorage": "whoosh_modern.storage",
    "ValidationFramework": "whoosh_modern.validation",
    "HnswlibProvider": "whoosh_modern.vector.hnswlib_provider",
    "SearchView": "whoosh_modern.views",
    "ModernIndex": "whoosh_modern.writer",
}


def __getattr__(name: str) -> Any:
    """Resolve public re-exports lazily (PEP 562).

    Importing ``whoosh_modern`` must work without optional extras (pydantic,
    numpy, ...); each name is imported from its defining module on first use.

    Args:
        name: Attribute requested on the package.

    Returns:
        The re-exported object.

    Raises:
        AttributeError: If ``name`` is not a public export.
    """
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted([*globals(), *_LAZY_EXPORTS])


__all__ = [
    "SearchApplication",
    "ConfigEngine",
    "FieldConfig",
    "WhooshNGConfig",
    "FileStorage",
    "S3Storage",
    "SnapshotStorage",
    "CachedObjectStorage",
    "HybridStorage",
    "AsyncHybridStorage",
    "AsyncFileStorage",
    "DataSource",
    "ObservableDataSource",
    "SQLSource",
    "SQLAlchemySource",
    "RESTSource",
    "FastCSVSource",
    "JSONSource",
    "GraphQLSource",
    "PydanticSource",
    "PandasSource",
    "PolarsSource",
    "ParquetSource",
    "PeeweeSource",
    "TortoiseSource",
    "DataSourceConfig",
    "FacetManager",
    "ValidationFramework",
    "SchemaDiscovery",
    "SearchView",
    "MiddlewarePipeline",
    "RetryMiddleware",
    "LoggingMiddleware",
    "CacheMiddleware",
    "StorageMiddleware",
    "FileStorageProvider",
    "SQLiteStorageProvider",
    "S3StorageProvider",
    "SearchMiddleware",
    "QueryRewriteMiddleware",
    "RankingMiddleware",
    "AnalyzerMiddleware",
    "StemmingMiddleware",
    "SynonymMiddleware",
    "SynonymProvider",
    "StaticSynonymProvider",
    "YAMLSynonymProvider",
    "JSONSynonymProvider",
    "SQLiteSynonymStore",
    "SynonymCompiler",
    "SynonymManager",
    "SynonymExpansionMiddleware",
    "LANG_SYNONYMS",
    "WiktionaryIndexer",
    "FrenchAnalyzer",
    "EnglishAnalyzer",
    "GermanAnalyzer",
    "SpanishAnalyzer",
    "ItalianAnalyzer",
    "FuzzySuggestProvider",
    "NGramProvider",
    "create_autocomplete",
    "DataSourceError",
    "SchemaDiscoveryError",
    "DocumentIterationError",
    "ValidationError",
    "ModernIndex",
    "BatchIndexWriter",
    "BatchAnalyzer",
    "CompiledDataSource",
    "ModernIndexBuilder",
    "IndexProfiler",
    "MemoryProfiler",
    "MetricsCollector",
    "AnalyzerStepProfiler",
    "AutoCacheAdvisor",
    "BatchSizeOptimizer",
    "CacheAnalyzer",
    "CommitProfilerV2",
    "FieldProfiler",
    "AnalyzerCache",
    "FieldAnalyzerCache",
    "NgramProfiler",
    "NgramProfilerReport",
    "StemmerProfiler",
    "StemmerProfilerReport",
    "profile_commit",
    "ParallelIndexBuilder",
    # Linguistics
    "LanguageDetector",
    "StopwordDetector",
    "LangDetectProvider",
    "LanguageRegistry",
    "StemmerRegistry",
    "LanguageProfile",
    "get_default_registry",
    "MultiLanguageAnalyzer",
    "ExplainAnalyzer",
    "AnalysisExplanation",
    "TokenExplanation",
    "DictionaryStemOverride",
    # Config
    "SEARCH_AS_YOU_TYPE",
    # Vector / Embeddings
    "HnswlibProvider",
    "HybridSearcher",
    "EmbeddingProvider",
    "SentenceTransformersProvider",
    # Analysis presets
    "AutoCompleteAnalyzer",
    "EdgeNgramAnalyzer",
    "AnalyzerPresets",
    "CachedStemmingAnalyzer",
]
