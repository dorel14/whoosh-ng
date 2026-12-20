---
title: "Performance Benchmarking"
sidebar_position: 60
---

# Performance Benchmarking

Whoosh-NG ships a profiling and benchmarking toolkit in `whoosh_modern.profiling`. This page gives tuning advice first, then shows how to measure your own workload, then lists the figures we re-measured.

:::note
Figures on this page are single runs on the maintainer's Windows machine (December 2026). They show orders of magnitude, not guarantees. Run the scripts on your own hardware and data before drawing conclusions.
:::

## Tuning checklist

1. **Use `StemmingAnalyzer`** from `whoosh_modern.analysis`: with `stemmer="auto"` (the default) it picks PyStemmer when installed, otherwise the internal stemmer. See [Stemmer Providers](./stemming-providers.md).
2. **Keep the stemmer cache on** for repetitive content. `StemmingAnalyzer` uses `cachesize=50000` by default, `PyStemmerProvider` uses 10000; `-1` means unlimited and `None` disables the cache.
3. **Use KEYWORD or ID fields** for low-cardinality values instead of TEXT fields.
4. **Do not store positions or characters** unless you need them: positions are required for phrase and proximity queries, characters for highlighting.
5. **Batch your writes** with `BatchIndexWriter` (`batch_size=5000`, `limitmb=512`, `commit_every`, `multisegment=True` by default) rather than committing document by document.
6. **Watch singleton terms** (terms that occur in one document). They usually come from identifiers, numbers and typos: normalise or filter them (for example `IntraWordFilter` with `minsize`), or index such values in ID or KEYWORD fields. A stopword list does not remove rare terms.

## Built-in optimizations

These mechanisms exist in the code. We do not publish a speedup for them because no reproducible measurement is versioned.

| Mechanism | Component |
|---|---|
| Compact inline postings for terms with 1 posting, and for terms with up to 8 postings | `whoosh.codec.whoosh3` (`W3TermInfo`, `W3PostingsWriter`) |
| Field cache in `add_postings` | `whoosh.codec.base` |
| Varint decoding of positions | `whoosh.formats` |
| Stemmer LRU cache | `whoosh.analysis.morph` |
| Analyzer cache (`AnalyzerCache`, `FieldAnalyzerCache`) | `whoosh_modern.profiling.field.analyzer_cache` |

`whoosh.analysis.acore.Token` already uses `__slots__`.

To measure the commit path on your data, use `benchmark/segment_commit_benchmark.py` or `benchmark/customers_csv.py` (see `benchmark/README.md`).

## Profiling your indexing

Use the profilers on a sample of your own documents.

### IndexingPipelineProfiler

Times each stage (analysis, field conversion, postings) over a list of documents:

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh_modern.analysis import StemmingAnalyzer
from whoosh_modern.profiling.pipeline import IndexingPipelineProfiler

schema = Schema(id=ID(stored=True), body=TEXT(analyzer=StemmingAnalyzer()))
documents = [{"id": "1", "body": "Running dogs jump over lazy foxes"}]

profiler = IndexingPipelineProfiler(schema)
for doc in documents:
    profiler.profile_document(doc)
print(profiler.report())
```

### CommitProfilerV2

`profile_commit` runs `writer.commit()` and returns the timing breakdown:

```python
import tempfile

from whoosh import index
from whoosh_modern.profiling.commit import profile_commit

ix = index.create_in(tempfile.mkdtemp(), schema)
writer = ix.writer()
for doc in documents:
    writer.add_document(**doc)

commit_profiler = profile_commit(writer)  # commits the writer
print(commit_profiler.report())
```

### FieldIndexProfiler

Breaks down the cost of `field.index()` per analyzer step:

```python
from whoosh_modern.profiling.field import FieldIndexProfiler

field_profiler = FieldIndexProfiler(schema["body"])
field_profiler.profile_index("Running dogs jump over lazy foxes")
print(field_profiler.report())
```

### IndexQualityAnalyzer

Reads an existing index directory and reports term-frequency metrics (`singletons`, `total_terms`, percentiles of postings per term, size):

```python
from whoosh_modern.profiling.index import IndexQualityAnalyzer

analyzer = IndexQualityAnalyzer(ix.storage.folder)  # path of the index directory
metrics = analyzer.analyze()
print(metrics["singletons"], "singleton terms out of", metrics["total_terms"])
print(analyzer.report())
```

## Benchmarks

### Synthetic datasets

`SyntheticDatasetGenerator` produces deterministic texts of four sizes: dataset A has about 2 tokens per text, B about 50, C about 500 and D about 1200.

```python
from whoosh_modern.profiling.synthetic_datasets import SyntheticDatasetGenerator

gen = SyntheticDatasetGenerator(seed=42)
datasets = gen.generate_all(count=5000)  # keys "A", "B", "C", "D"
for name, texts in datasets.items():
    print(f"{name}: {len(texts)} documents")
```

### Tokenizer, Token and stemmer benchmarks

```python
from whoosh_modern.profiling.benchmarks.regex_tokenizer import run_p5_1
from whoosh_modern.profiling.benchmarks.token_optimization import run_p5_2
from whoosh_modern.profiling.stemmer_benchmark import StemmerBenchmark

run_p5_1(datasets)                  # tokenizer implementations, per dataset
run_p5_2(token_count=100_000)       # Token object implementations

bench = StemmerBenchmark()
bench.run(datasets["B"], warmup=True)
print(bench.report())               # columns: Stemmer, Tokens/s, Time (s), Tokens
```

### Measured figures

Single runs, Windows, current Python of the project environment, `PYTHONPATH=src`. Sources: `profiling/benchmarks/regex_tokenizer.py` (`run_p5_1`, dataset B), `profiling/benchmarks/token_optimization.py` (`run_p5_2`, 100 000 tokens) and `profiling/stemmer_benchmark.py` (dataset B). Expect noise of a few percent between runs.

| Benchmark | Variant | Tokens/s | Relative |
|---|---|---|---|
| Regex tokenizer (dataset B) | Current regex (`RegexTokenizer`) | 402 842 | 1.0x |
| | Compiled global regex (benchmark helper) | 546 925 | 1.36x |
| | Manual Python loop (benchmark helper) | 608 883 | 1.51x |
| Token object (100 000 tokens) | Current `Token` | 562 579 | 1.0x |
| | `__slots__` | 585 151 | 1.04x |
| | `dataclass(slots=True)` | 589 347 | 1.05x |
| | `namedtuple` | 421 834 | 0.75x |
| Stemmer (dataset B) | internal `StemFilter` | 307 753 | 1.0x |
| | PyStemmer | 418 475 | 1.36x |

The Token gain is small and within noise, since `Token` already uses `__slots__`. The compiled and manual tokenizers are benchmark helpers, not public classes.

## Stemmer providers

Whoosh-NG has a pluggable stemmer system, documented in [Stemmer Providers](./stemming-providers.md). In short:

```python
from whoosh_modern.analysis import StemmingAnalyzer, list_available_backends
from whoosh_modern.analysis.stemmer_providers import StemmerProvider

# Backends installed here, for example
# {'internal': 'available', 'pystemmer': 'available', 'snowballstemmer': 'available'}
print(list_available_backends())

analyzer = StemmingAnalyzer(stemmer="auto")          # default
analyzer = StemmingAnalyzer(stemmer="internal")
analyzer = StemmingAnalyzer(stemmer="pystemmer")     # pip install whoosh-ng[fast-stemming]
analyzer = StemmingAnalyzer(stemmer="snowballstemmer")  # pip install whoosh-ng[snowball]


class MyStemmer(StemmerProvider):
    def __init__(self, language="english"):
        self._lang = language

    def stem(self, word):
        return word.lower()

    @property
    def name(self):
        return "my_stemmer"

    @property
    def language(self):
        return self._lang


analyzer = StemmingAnalyzer(stemmer=MyStemmer())
```

## Running the tests

The unit tests covering these optimizations are regression tests, not benchmarks:

```bash
uv run python -m pytest tests/test_regex_tokenizer_unicode.py tests/test_token_slots.py tests/test_stemmer_compatibility.py -v

# Full test suite
uv run python -m pytest -q
```

For search quality figures, see [Relevance Benchmarks](./benchmarks-relevance.md).
