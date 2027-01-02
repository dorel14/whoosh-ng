import type {SidebarsConfig} from '@docusaurus/plugin-content-docs';

const sidebars: SidebarsConfig = {
  // Full site sidebar — shown on homepage and pages without a scoped sidebar
  docs: {
    Core: [
      {
        type: 'doc',
        id: 'index',
        label: 'Overview',
      },
      {type: 'doc', id: 'core/index', label: 'Core'},
      'stability',
      'upstream-fixes',
      'core/quickstart',
      'core/installation',
      {
        type: 'category',
        label: 'Classic Features',
        items: [
          'core/intro',
          'core/core-concepts',
          'core/analysis',
          'core/indexing',
          'core/searching',
          'core/query',
          'core/schema',
          'core/stemming',
          'core/ngrams',
          'core/dates',
          'core/sorting',
          'core/highlight',
          'core/spelling',
          'core/keywords',
          'core/nested',
          'core/backends',
          'core/threads',
          'core/batch',
          'core/fieldcaches',
          'core/recipes',
        ],
      },
      {
        type: 'category',
        label: 'Reference',
        items: ['core/glossary', 'security'],
      },
      {
        type: 'category',
        label: 'Migration & Project',
        items: ['core/migration', 'core/changelog', 'core/legacy-cleanup'],
      },
    ],
    Modern: [
      {type: 'doc', id: 'modern/index', label: 'Modern'},
      {
        type: 'category',
        label: 'Indexing',
        items: [
          'modern/auto-indexing',
          'modern/modern-indexing',
          'modern/data-sources-async',
          'modern/data-source-manager',
          'modern/app-datasets',
          'modern/app-templates',
          'modern/csv-source',
          'modern/provider-integration',
          'modern/configuration-engine',
        ],
      },
      {
        type: 'category',
        label: 'Searching',
        items: [
          'modern/search-application',
          'modern/multi-index-search',
          'modern/facets',
          'modern/aggregations',
        ],
      },
      {
        type: 'category',
        label: 'Language',
        items: [
          'modern/linguistics',
          'modern/structured-identifiers',
          'modern/custom-identifiers',
          'modern/stemming-providers',
          'modern/synonyms',
        ],
      },
      {
        type: 'category',
        label: 'AI',
        items: [
          'modern/embeddings',
          'modern/models',
          'modern/vector',
          'modern/sparse-retrieval',
          'modern/hybrid-search',
          'modern/enrichment',
          'modern/reranking',
          'modern/query-expansion',
          'modern/evaluation',
        ],
      },
      {
        type: 'category',
        label: 'Extending',
        items: [
          'modern/middleware',
          'modern/middleware-pipeline',
          'modern/plugins',
          'modern/plugins-advanced',
          'modern/autocomplete',
          'modern/autocomplete-providers',
        ],
      },
      {
        type: 'category',
        label: 'Operations',
        items: [
          'modern/storage-providers',
          'modern/cache',
          'modern/backup',
          'modern/monitoring',
          'modern/studio',
          'modern/studio-evaluation',
          'modern/introspection',
        ],
      },
      {
        type: 'category',
        label: 'Performance & Benchmarks',
        items: [
          'modern/performance',
          'modern/benchmarks-performance',
          'modern/benchmarks-relevance',
        ],
      },
    ],
  },
  // Dedicated sidebar for Changelog — shows ONLY the changelog entry
  // for quick version navigation, not the full Core site tree.
  changelogSidebar: {
    Changelog: [
      {
        type: 'doc',
        id: 'core/changelog',
        label: 'Changelog',
      },
    ],
  },
  // Dedicated sidebar for API section
  apiSidebar: {
    'API Reference': [
      'api/overview',
      'api/reference',
      {
        type: 'category',
        label: 'Core API',
        items: [
          'api/core',
          'api/fields',
          'api/analysis',
          'api/highlight',
          'api/spelling',
          'api/sorting',
          'api/collectors',
          'api/reading',
          'api/matching',
          'api/codecs',
          'api/formats',
          'api/columns',
          'api/sparse_vector_column',
          'api/idsets',
          'api/automata',
          'api/classify',
          'api/lang',
        ],
      },
      {
        type: 'category',
        label: 'Modern API',
        items: [
          'api/writing',
          'api/searching',
          'api/query',
          'api/events',
          'api/middleware',
          'api/plugins',
          'api/backends',
          'api/filedb_storage',
          'api/modern',
        ],
      },
    ],
  },
  // Dedicated sidebar for Examples section
  examplesSidebar: {
    Examples: [
      'examples/basic-indexing',
      'examples/search',
      'examples/search-models',
      'examples/fastapi-search',
      'examples/middleware',
      'examples/middleware-pipeline',
      'examples/movie-search',
      'examples/plugin-dev',
      'examples/data-sources',
      'examples/schema-discovery',
      'examples/facets',
      'examples/ecommerce-search',
      'examples/validation',
      'examples/search-view',
      'examples/autocomplete',
      'examples/vector-search',
      'examples/embeddings-fastembed',
      'examples/embeddings-onnx',
    ],
  },
};

export default sidebars;
