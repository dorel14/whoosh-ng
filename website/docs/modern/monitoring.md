---
title: "Monitoring"
sidebar_position: 65
---

# Monitoring

Whoosh-NG ships with hooks for observability and a Prometheus plugin for production use.

## Built-in Metrics

```python
from whoosh.middleware import MetricsMiddleware, MiddlewareChain
from whoosh.middleware.integration import apply_middleware_to_writer, apply_middleware_to_searcher

chain = MiddlewareChain([MetricsMiddleware()])
writer = apply_middleware_to_writer(ix.writer(), chain.middlewares)
searcher = apply_middleware_to_searcher(ix.searcher(), chain.middlewares)

metrics = chain.get_metrics()
print(metrics)
```

## Prometheus

```bash
pip install whoosh-ng[metrics]
```

| Metric | Type | Description |
|--------|------|-------------|
| `whoosh_documents_indexed_total` | Counter | Total documents indexed |
| `whoosh_searches_executed_total` | Counter | Total searches executed |
| `whoosh_indexing_duration_seconds` | Histogram | Indexing latency |
| `whoosh_search_duration_seconds` | Histogram | Search latency |
| `whoosh_index_size_bytes` | Gauge | Current index size |

### `/metrics` route of the REST API

`create_app(index, metrics=True)` mounts `GET /metrics` (Prometheus text format, at the root of the app, not under the API prefix) and counts each successful `POST /search` in `whoosh_searches_total` and `whoosh_search_duration_seconds`. The route is off by default and follows the `auth` dependency. Without `prometheus-client`, `create_app(..., metrics=True)` raises an `ImportError` that names the `metrics` extra. Pass `metrics_registry=` to use your own registry.

```python
from whoosh_fastapi import create_app

app = create_app(ix, metrics=True, auth=require_token)
```

## Best practices

1. Add `MetricsMiddleware` early in your base chain.
2. Expose `/metrics` in production.
3. Use `/health` for load balancer health checks.
4. Emit `DocumentIndexed` and `SearchExecuted` events.
