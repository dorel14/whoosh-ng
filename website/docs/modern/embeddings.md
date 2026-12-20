---
title: "Embeddings"
sidebar_position: 70
---

# Embeddings

Whoosh-NG can embed documents into dense vectors and use them for semantic
search. This page covers the full embeddings stack: **LibEmbeddingProvider**
(default CPU backend), **FastEmbedProvider**, **ONNXEmbeddingProvider** (advanced
CPU backend), **EmbeddingModelRegistry**, **EmbeddingModelManager**, the
`whoosh-ng-models` CLI, and `EmbeddingEngine` for `ConfigEngine` integration.

> **Module:** `whoosh_modern.embeddings`
> **Version:** 4.0.0

## Install

```bash
# Default CPU backend (libembedding-ng)
pip install whoosh-ng[libembedding]

# Default CPU backend (FastEmbed)
pip install whoosh-ng[embeddings]

# Advanced CPU backend (ONNX Runtime)
pip install whoosh-ng[embeddings-onnx]

# Sentence-transformers backend
pip install whoosh-ng[embeddings-sentence-transformers]

# Full stack with vector search
pip install whoosh-ng[embeddings,vector]
```

## Quickstart

```python
from whoosh_modern.embeddings import LibEmbeddingProvider

provider = LibEmbeddingProvider()
vector = provider.embed("hello world")
print(len(vector))  # 384

batch = provider.embed_batch(["hello", "world"])
print(len(batch))   # 2
```

## Providers

### FastEmbedProvider (default)

`FastEmbedProvider` is the default CPU-friendly backend. It wraps
`fastembed.TextEmbedding`, which downloads and caches models automatically.

```python
from whoosh_modern.embeddings import FastEmbedProvider

provider = FastEmbedProvider()
# Or with a custom model:
provider = FastEmbedProvider(model_name="BAAI/bge-base-en-v1.5")
```

- Zero PyTorch dependency.
- CPU-only.
- Automatic model download and caching.
- Conforms to `EmbeddingProvider`.

### FastEmbed automatic model selection

Use `model_name="fast"` to automatically select the fastest available model
based on CPU throughput benchmarks:

```python
from whoosh_modern.embeddings import FastEmbedProvider

provider = FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5")
print(provider)  # FastEmbedProvider(model_name='BAAI/bge-small-en-v1.5', dimension=384, threads=None)
```

Selection priority:
1. 384-dim models preferred (smaller vectors, faster inference)
2. Smaller model size
3. Higher speed score

Available presets: `bge-small`, `bge-base`, `minilm`, `minilm-multilingual`,
`e5-small`, `e5-base`, `multilingual`, `nomic`.

### LibEmbeddingProvider (default)

`LibEmbeddingProvider` is the new default CPU-friendly backend. It wraps
`libembedding.TextEmbedding`, which downloads and caches models automatically.
It is CPU-only, requires zero PyTorch, and is faster than FastEmbed.

:::note Embeddings are opt-in in the configuration
A `WhooshNGConfig` without an `embedding` section builds no provider, so
`ConfigEngine().build()` never downloads a model. Add the section to enable
embeddings; `provider` then defaults to `libembedding`:

```yaml
embedding:
  model: balanced        # preset or model name
  source_field: content
```
:::

```python
from whoosh_modern.embeddings import LibEmbeddingProvider

provider = LibEmbeddingProvider()
# Or with a preset:
provider = LibEmbeddingProvider(model_name="fast")
# Or with explicit quantization:
provider = LibEmbeddingProvider(model_name="balanced", quantization="auto")
```

Supported presets:
- `"fast"` → auto-selected fastest model (dimension 384 preferred, minimal size, highest CPU speed score)
- `"balanced"` → balanced speed/quality (default)
- `"quality"` → highest quality model

Or use a direct model identifier (e.g. `"BAAI/bge-small-en-v1.5"`).

Constructor arguments:
- `model_name`: preset or HF model identifier (default: `"balanced"`)
- `pooling`: `"mean"` or `"cls"` (default: `"mean"`)
- `batch_size`: optional inference batch size
- `cache_size`: size of libembedding's native LRU embedding cache (`None` = disabled; per worker with `workers`)
- `quantization`: quantization mode (`"none"`, `"static"`, `"dynamic"`, `"fp16"`, `"auto"`). Default `"auto"`: on CPU it picks `"dynamic"` (int8 weights), about 2x faster, with vectors at a cosine similarity of 0.99 to full precision (MiniLM, Reuters texts: 94% of the top 10 unchanged). Pass `"none"` for full precision.

Keyword-only options (all optional):

| Option | Default | Description |
|---|---|---|
| `truncate_dim` | `None` | Matryoshka truncation: keep the first N components (e.g. `128`); `dimension` reflects it |
| `cache_dir` | `None` | Model cache directory |
| `offline` | `False` | Never access the network (model must already be cached) |
| `max_length` | `None` | Maximum token length (model default when unset) |
| `backend` | `None` | libembedding backend (`"auto"` when unset) |
| `show_download_progress` | `False` | Show the download progress bar (off by default: a library should not write to the host console) |
| `preferred_quantization` | `None` | Preferred quantization when `quantization` is automatic |
| `workers` | `None` | Number of worker sessions; uses `TextEmbeddingPool` (see below). `0` = autotune |
| `profile` | `"balanced"` | Use case for `model_name="auto"`: `"speed"`, `"balanced"` or `"quality"` |

The provider owns native resources: call `provider.close()` or use it as a
context manager (`with LibEmbeddingProvider(...) as p:`). `SearchApplication`
closes its embedding provider on `close()` / when used as a context manager.
The `embedding:` config block forwards the same options except `quantization`,
`threads`, `workers` and `profile`; it sets `cache_size=256` when `cache: true`.
`model: auto` in the config works and uses the `"balanced"` profile.

#### Bulk indexing with a worker pool

Set `workers` to spread `embed_batch` over several model sessions
(`libembedding.TextEmbeddingPool`). It speeds up large indexing jobs; for
single queries a plain provider is enough. `threads` becomes the thread
count of each worker. `backend` and `preferred_quantization` are forwarded
to the pool (libembedding-ng 2.1 or later).

```python
from whoosh_modern.embeddings import LibEmbeddingProvider

documents = ["first document", "second document", "third document"]

with LibEmbeddingProvider(model_name="fast", workers=4, threads=1) as provider:
    vectors = provider.embed_batch(documents)
    print(len(vectors), provider.dimension)
```

`workers=0` lets libembedding choose the worker count with its autotune
(a short benchmark at load time). The pool returns the same vectors as a
single model.

#### Native embedding cache

`cache_size` enables libembedding's native LRU cache: repeated texts (for
example popular queries) skip inference. Do not also put whoosh-NG's
`EmbeddingCache` (`whoosh_modern.embeddings.embedding_cache`) in front of the
provider: two caches only waste memory.

```python
provider = LibEmbeddingProvider(model_name="balanced", cache_size=4096)
provider.embed("vector search")  # computed
provider.embed("vector search")  # served from the cache
```

#### Hardware-based model selection (`model_name="auto"`)

`model_name="auto"` calls `libembedding.auto_select_model(profile)`, which
benchmarks candidate models on this machine and returns the best one for
the profile. The first call on a machine runs the benchmark (about two
minutes on a laptop CPU) and stores the decision in libembedding's autotune
cache; later constructions, in any process, read it back
(`provider.selection.from_cache` is then `True`). libembedding measures again
when the hardware, ONNX Runtime or library version changes, or after
`libembedding.clear_autotune_cache()`.

```python
provider = LibEmbeddingProvider(model_name="auto", profile="speed")
print(provider.model_name)           # e.g. "Xenova/all-MiniLM-L6-v2"
print(provider.selection.workers)    # worker count libembedding suggests
print(provider.selection.throughput_docs_sec)

# Later runs: pin the chosen model and skip the benchmark
provider = LibEmbeddingProvider(model_name="Xenova/all-MiniLM-L6-v2", workers=4)
```

The selected batch size is used unless you pass `batch_size`. The suggested
worker count is only reported in `provider.selection`: pass `workers` to
use a pool. `provider.selection` is `None` for any other `model_name`.

- Zero PyTorch dependency.
- CPU-only.
- Automatic model download and caching.
- Conforms to `EmbeddingProvider`.

### ONNXEmbeddingProvider (advanced)

`ONNXEmbeddingProvider` wraps an ONNX model and a HuggingFace `tokenizers`
tokenizer. It handles tokenization, inference, pooling, and optional L2
normalization.

ONNX models can be obtained in two ways:

**Option A — via EmbeddingModelManager (recommended for registered models):**

The `EmbeddingModelManager` downloads and caches ONNX models from the
HuggingFace Hub into `~/.whoosh-ng/models/`. Once a model is installed, you
pass the local directory path to the provider:

```python
from whoosh_modern.embeddings import EmbeddingModelManager, ONNXEmbeddingProvider

# Download the model (one-time; cached afterwards)
manager = EmbeddingModelManager()
model_dir = manager.download("multilingual-e5-small")

# Resolve the .onnx file path
onnx_path = str(next(model_dir.glob("*.onnx")))

provider = ONNXEmbeddingProvider(
    model_path=onnx_path,
    tokenizer_dir=str(model_dir),
    pooling="mean",
    normalize=True,
)
```

**Option B — via explicit local paths (already downloaded or custom models):**

```python
from whoosh_modern.embeddings import ONNXEmbeddingProvider

provider = ONNXEmbeddingProvider(
    model_path="models/multilingual-e5-small/model.onnx",
    tokenizer_dir="models/multilingual-e5-small",
    pooling="mean",
    normalize=True,
)
```

#### Constructor arguments

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `model_path` | `str` | required | Path to the `.onnx` model file |
| `tokenizer_dir` | `str \| None` | parent of `model_path` | Directory containing `tokenizer.json` |
| `pooling` | `str` | `"mean"` | One of `"mean"`, `"cls"`, `"max"` |
| `normalize` | `bool` | `True` | L2-normalize output vectors |
| `dimension` | `int \| None` | `None` | Expected embedding dimension (inferred from model if omitted) |
| `enable_prefix` | `bool` | `True` | Prepend E5-style `"passage: "` / `"query: "` prefix |

#### Pooling strategies

| Strategy | Description |
|----------|-------------|
| `mean` | Average of all real-token embeddings (mask-aware) |
| `cls` | First token embedding |
| `max` | Element-wise maximum over real tokens |

#### E5-style task prefixes

When `enable_prefix=True`, `embed()` prepends `"passage: "` and
`embed_batch(..., is_query=True)` prepends `"query: "`. Set
`enable_prefix=False` when the model does not expect a prefix.

## Provider Model Naming: FastEmbed vs ONNX

The two providers interpret model identifiers differently. Understanding
this distinction avoids confusion with names that exist in both registries:

| Aspect | LibEmbeddingProvider | FastEmbedProvider | ONNXEmbeddingProvider |
|--------|----------------------|-------------------|-----------------------|
| Identifier type | preset or HF model name (e.g. `BAAI/bge-small-en-v1.5`) | HuggingFace model name | Registered model name **or** local file path |
| Download mechanism | `libembedding` downloads automatically on first use | `fastembed` downloads automatically | `EmbeddingModelManager.download()` downloads from the Hub |
| Cache location | libembedding cache (`~/.cache/libembedding`) | FastEmbed cache (`~/.cache/fastembed`) | `~/.whoosh-ng/models/` |
| Registry | presets via `TextEmbedding.from_mode()` | None (FastEmbed manages its own list) | `EmbeddingModelRegistry` |
| Example | `LibEmbeddingProvider(model_name="fast")` | `FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5")` | `ONNXEmbeddingProvider(model_path=str(model_dir / "model.onnx"))` |

> **Ambiguity note:** The name `bge-small-en-v1.5` exists both as a
> FastEmbed model (a HuggingFace repo identifier without namespace) and as
> an ONNX registry entry. They produce similar embeddings but are **not
> interchangeable** — FastEmbed manages its own download, while the ONNX
> registry maps to `onnx-community/bge-small-en-v1.5-ONNX` via
> `EmbeddingModelManager`.

## ProviderPool (parallel embedding)

`ProviderPool` distributes `embed_batch()` calls across multiple provider
instances to maximize CPU throughput and avoid GIL contention.

```python
from whoosh_modern.embeddings.provider_pool import ProviderPool
from whoosh_modern.embeddings.fastembed_provider import FastEmbedProvider

pool = ProviderPool(
    provider_factory=lambda: FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5"),
    pool_size=4,
)

vectors = pool.embed_batch(["text 1", "text 2", "text 3", "text 4"])
print(len(vectors))  # 4
```

Expected improvement: parallel throughput vs single provider (benchmark on your hardware).

## ONNX runtime tuning

`ONNXEmbeddingProvider` exposes ONNX Runtime session options for CPU/GPU tuning:

```python
from whoosh_modern.embeddings.onnx_provider import ONNXEmbeddingProvider

provider = ONNXEmbeddingProvider(
    model_path="models/bge-small-en-v1.5.onnx",
    tokenizer_dir="models/tokenizer",
    use_cuda=True,                    # auto-detect CUDA, fallback CPU
    intra_op_num_threads=2,           # intra-op parallelism
    inter_op_num_threads=2,           # inter-op parallelism
    graph_optimization_level="all",   # enable all graph optimizations
)
```

## EmbeddingBatchWriter v4.0

`EmbeddingBatchWriter` now supports provider pooling, strict error handling,
thread-safe LRU caching, and performance metrics:

```python
from whoosh_modern.indexing import EmbeddingBatchWriter
from whoosh_modern.embeddings.provider_pool import ProviderPool
from whoosh_modern.embeddings.fastembed_provider import FastEmbedProvider

pool = ProviderPool(
    provider_factory=lambda: FastEmbedProvider(model_name="BAAI/bge-small-en-v1.5"),
    pool_size=4,
)

writer = EmbeddingBatchWriter(
    index,
    embedding_provider=pool,
    text_field="body",
    vector_field="body_vector",
    batch_size=500,
    embedding_batch_size=32,
    cache_size=8192,
    strict_errors=True,
)

for batch in source.stream_batches(batch_size=500):
    writer.add_batch(batch)

writer.close()

stats = writer.get_stats()
print(f"Cache hit rate: {stats['cache']['hit_rate_percent']}%")
print(f"Throughput: {stats['docs_per_second']} docs/sec")
```

## EmbeddingMiddleware v4.0

`EmbeddingMiddleware` now accumulates documents and calls `embed_batch()` for
+33% throughput. Set `batch_size=1` for per-document mode (legacy behavior).

```python
from whoosh_modern.middleware.embedding import EmbeddingMiddleware

middleware = EmbeddingMiddleware(
    embedding_provider=provider,
    source_field="content",
    target_field="embedding",
    batch_size=32,          # accumulate 32 docs, then embed_batch()
    strict=True,            # raise on embedding failures
)
```

## Model preloading

Preload models asynchronously at startup to avoid first-request latency:

```python
import asyncio
from whoosh_modern.embeddings.model_preload import preload_embedding_model_async

async def startup():
    await preload_embedding_model_async(
        model_name="BAAI/bge-small-en-v1.5",
        provider_type="fastembed",
    )

asyncio.run(startup())
```

## Model manager and registry

### EmbeddingModelRegistry

`EmbeddingModelRegistry` stores `ModelInfo` metadata for known ONNX models.

```python
from whoosh_modern.embeddings import get_default_registry

registry = get_default_registry()
info = registry.resolve("multilingual-e5-small")
print(info.dimension)   # 384
print(info.pooling)     # mean
print(info.normalize)   # True
```

Pre-registered models:

| Name | Dimension | Pooling | Description |
|------|-----------|---------|-------------|
| `bge-small-en-v1.5` | 384 | mean | English BGE-small (ONNX) |
| `multilingual-e5-small` | 384 | mean | Multilingual E5-small |
| `mini-lm-en-ONNX` | 384 | cls | MiniLM English |
| `bge-small-en-v1.5-int8` | 384 | mean | BGE-small INT8 quantized |

### EmbeddingModelManager

`EmbeddingModelManager` downloads and caches ONNX models locally under
`~/.whoosh-ng/models/` (override with `WHOOSH_NG_MODELS_DIR`).

```python
from whoosh_modern.embeddings import EmbeddingModelManager

manager = EmbeddingModelManager()

# Download a model from HuggingFace
model_dir = manager.download("multilingual-e5-small")

# Check if installed
print(manager.is_installed("multilingual-e5-small"))  # True

# List installed models
print(manager.list_installed())

# Verify checksum
print(manager.verify_checksum("multilingual-e5-small", "sha256hex..."))

# Remove
manager.remove("multilingual-e5-small")
```

## CLI

A console script `whoosh-ng-models` is installed with the `embeddings-onnx`
extra:

```bash
whoosh-ng-models list
whoosh-ng-models list --all
whoosh-ng-models info multilingual-e5-small
whoosh-ng-models install multilingual-e5-small
whoosh-ng-models verify multilingual-e5-small --expected-sha256 <hex>
whoosh-ng-models remove multilingual-e5-small
whoosh-ng-models update multilingual-e5-small
```

Use `--models-dir` to override the default models directory.

Use `--hf-token` to authenticate with the HuggingFace Hub. It falls back to
`HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` environment variables. Public models
work without a token, but authenticated requests get higher rate limits and
faster downloads.

## ConfigEngine integration

`EmbeddingEngine` (`whoosh_modern.config.engines.embedding.EmbeddingEngine`) reads the
`embedding` block from `WhooshNGConfig` and instantiates the matching provider.

```yaml
# whoosh-ng.yml
embedding:
  provider: libembedding
  model: fast
  pooling: mean
  batch_size: 32
  cache: true
```

```yaml
# whoosh-ng.yml with FastEmbed
embedding:
  provider: fastembed
  model: BAAI/bge-small-en-v1.5
```

```yaml
# ONNX with a registered model name
# EmbeddingModelManager downloads and caches the model automatically,
# deriving model_path and tokenizer_dir from the local cache.
embedding:
  provider: onnx
  model: multilingual-e5-small
  pooling: mean
  normalize: true
```

```yaml
# ONNX with explicit local paths (custom or pre-downloaded models)
embedding:
  provider: onnx
  model_path: models/multilingual-e5-small/model.onnx
  tokenizer_dir: models/multilingual-e5-small
  pooling: mean
  normalize: true
```

```yaml
# sentence-transformers
embedding:
  provider: sentence-transformers
  model: all-MiniLM-L6-v2
```

```yaml
# Multi-field vectorization
# When embedding_fields is used, omit source_field/target_field at the
# root level — they are ignored when embedding_fields is present.
embedding:
  provider: libembedding
  model: balanced
  embedding_fields:
    - source_field: title
      target_field: title_vector
    - source_field: body
      target_field: body_vector
```

Supported providers: `libembedding`, `fastembed`, `onnx`, `sentence-transformers`.

> **Multi-field precedence:** When `embedding_fields` is provided, the
> root-level `source_field` / `target_field` defaults are **ignored** — each
> entry in `embedding_fields` is processed independently. The
> `SearchView` automatically injects the target fields as `VECTOR` fields
> into the generated Whoosh schema if they are not already declared. To
> avoid confusion, omit `source_field` and `target_field` from the root
> level when using `embedding_fields`.

### ONNX configuration

When using `provider: onnx`, you can specify a registered model via `model`
or provide explicit file paths via `model_path` and `tokenizer_dir`.

- If `model` is specified, `EmbeddingModelManager` will download and manage
  the model, automatically deriving `model_path` and `tokenizer_dir` from the
  local cache.
- If `model_path` and/or `tokenizer_dir` are explicitly provided, they take
  precedence over paths derived from the `model` name.

It is recommended to use either `model` for manager-managed models, or
`model_path` / `tokenizer_dir` for custom local paths, to avoid ambiguity.

## Protocol

Any object that implements `embed(text: str) -> Sequence[float]` satisfies
the `EmbeddingProvider` protocol (`whoosh_modern.embeddings.protocol`).

```python
from whoosh_modern.embeddings.protocol import EmbeddingProvider

class MyProvider:
    def embed(self, text: str) -> list[float]: ...
```

### Async providers

`AsyncEmbeddingProvider` (runtime-checkable) is the awaitable counterpart: `async def aembed(text)` and `async def aembed_batch(texts)`. `AsyncEmbeddingAdapter(provider, executor=None)` wraps any synchronous provider and runs each call in a worker thread (`asyncio.to_thread`, or your `executor`), so a model never blocks the event loop. `aembed_batch` uses the provider's `embed_batch` when it has one. Concurrent calls run in parallel threads: if your provider is not thread-safe, pass a single-worker executor (`ThreadPoolExecutor(max_workers=1)`).

```python
from whoosh_modern.embeddings import AsyncEmbeddingAdapter, LibEmbeddingProvider

provider = AsyncEmbeddingAdapter(LibEmbeddingProvider())
vector = await provider.aembed("hello")
vectors = await provider.aembed_batch(["a", "b"])
```

## Error Handling

> **Design decision:** Provider errors are **swallowed** (logged as warnings)
> to avoid breaking the indexing pipeline. This applies to all embedding
> providers (FastEmbed, ONNX, Sentence Transformers).

When an embedding provider raises an exception during `embed()` or
`embed_batch()`, the `EmbeddingMiddleware` catches the exception, logs a
warning, and continues indexing. The affected document will be indexed
**without** its vector field, meaning it will not be searchable via semantic
(similarity) search but remains searchable via keyword (BM25) matching.

The relevant Python `logging` logger names are:

| Logger | Source module |
|--------|---------------|
| `whoosh_modern.middleware.embedding` | `EmbeddingMiddleware.before_index()` |
| `whoosh_modern.config.engines.embedding` | `EmbeddingEngine.build()` |

Configure logging to control verbosity and destination:

```python
import logging

# Log embedding warnings to a dedicated file
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    filename="embedding_warnings.log",
)

# Or raise warnings to ERROR so they surface during development
logging.getLogger("whoosh_modern.middleware.embedding").setLevel(logging.ERROR)
```

### Benchmark error handling

The benchmark script `benchmark/stock_parquet_embedding.py` follows the same
pattern: provider exceptions are caught, a warning is printed to `stderr`,
and the document is skipped. Tracked failures are reported in the benchmark
output under the `failures` key.

## Examples

- [Embeddings with LibEmbedding](/examples/embeddings_libembedding) — Runnable LibEmbedding example
- [Embeddings with FastEmbed](/examples/embeddings-fastembed) — Runnable FastEmbed example
- [Embeddings with ONNX](/examples/embeddings_onnx) — Runnable ONNX example

## See Also

- [Vector Search](/modern/vector) — Using embeddings for semantic search
- [Storage Providers](/modern/storage-providers) — Persisting vector indexes
- [Configuration Engine](/modern/configuration-engine) — Typed configuration surface
